"""Train upstream OpenPCDet PointPillars on a completed, checksummed Town10 development set."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
from types import SimpleNamespace

import numpy as np

ROI=[-48.,-48.,-4.,48.,48.,8.]
SIZE=[.375,.375,12.]
PIN="233f849829b6ac19afb8af8837a0246890908755"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path,obj):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)+"\n")
    tmp.replace(path)


def index(data):
    m=json.loads((data/"manifest.json").read_bytes())
    if m["status"]!="complete" or m["town"]!="Town10HD_Opt" or m["roi"]!=ROI:
        raise ValueError("Wrong or incomplete dataset")
    groups={"train":[],"val":[]}
    drives=set()
    junctions={k:set() for k in groups}
    seen=set()
    for d in m["drives"]:
        split=d["split"]
        junctions[split].add(d["junction"])
        if d["seed"] in drives:
            raise ValueError("Repeated drive")
        drives.add(d["seed"])
        for layout in d["layouts"]:
            for s in layout["samples"]:
                p=data/"samples"/(s["id"]+".npz")
                if p in seen or sha(p)!=s["sha256"]:
                    raise ValueError(f"Changed or repeated sample: {p}")
                seen.add(p)
                groups[split].append(p)
    if (junctions["train"]!={23,468,719} or junctions["val"]!={895} or
        tuple(map(len,groups.values()))!=(576,96) or len(drives)!=14):
        raise ValueError("Unexpected development split")
    return groups


class Clouds:
    def __init__(self, paths, augment=False):
        self.paths=paths
        self.augment=augment
        self.vox=None

    def __len__(self):
        return len(self.paths)

    def __getitem__(self,i):
        import cumm.tensorview as tv
        from spconv.utils import Point2VoxelCPU3d
        if self.vox is None:
            self.vox=Point2VoxelCPU3d(vsize_xyz=SIZE,coors_range_xyz=ROI,num_point_features=4,
                                      max_num_points_per_voxel=24,max_num_voxels=24000)
        with np.load(self.paths[i],allow_pickle=False) as f:
            pts,box=f["points"],f["boxes"]
        if self.augment:
            angle=random.randrange(4)*math.pi/2
            co,si=round(math.cos(angle)),round(math.sin(angle))
            rot=np.array([[co,si],[-si,co]],dtype=np.float32)
            pts[:,:2]=pts[:,:2]@rot
            box[:,:2]=box[:,:2]@rot
            box[:,6]=(box[:,6]+angle+np.pi)%(2*np.pi)-np.pi
            np.random.shuffle(pts)
        v,c,n=self.vox.point_to_voxel(tv.from_numpy(pts))
        return v.numpy(),c.numpy(),n.numpy(),box


def collate(rows):
    import torch
    v,c,n,gt=zip(*rows)
    boxes=np.zeros((len(gt),max(1,max(map(len,gt))),8),dtype=np.float32)
    for i,b in enumerate(gt):
        boxes[i,:len(b),:7]=b
        boxes[i,:len(b),7]=1
    return dict(voxels=torch.from_numpy(np.concatenate(v)), voxel_num_points=torch.from_numpy(np.concatenate(n)),
                voxel_coords=torch.from_numpy(np.concatenate([np.pad(a,((0,0),(1,0)),constant_values=i)
                                                              for i,a in enumerate(c)])),
                gt_boxes=torch.from_numpy(boxes),batch_size=len(gt))


def ap_allpoints(detections,total):
    if not total:
        raise ValueError("No validation GT")
    tp=np.array([ok for _,ok in sorted(detections,key=lambda z:-z[0])],dtype=float)
    if not len(tp):
        return 0.
    precision=np.cumsum(tp)/np.arange(1,len(tp)+1)
    return float(100*np.sum(tp*np.maximum.accumulate(precision[::-1])[::-1])/total)


def train(data,out,upstream,epochs):
    out.mkdir(parents=True,exist_ok=False)
    state=dict(status="initializing",epochs_requested=epochs,steps=0,history=[],seed=487,
               dataset_manifest=sha(data/"manifest.json"),trainer=sha(Path(__file__)))
    save(out/"manifest.json",state)
    try:
        import torch
        import yaml
        from easydict import EasyDict
        from pcdet.models import build_network
        from pcdet.ops.iou3d_nms import iou3d_nms_utils
        import pcdet
        state.update(pcdet=pcdet.__version__,torch=torch.__version__,cuda=torch.version.cuda)
        audit=json.loads((data/"audit.json").read_bytes())
        if audit["status"]!="complete" or audit["manifest_sha256"]!=state["dataset_manifest"]:
            raise ValueError("Dataset audit missing or stale")
        (out/"packages.txt").write_bytes(subprocess.check_output([sys.executable,"-I","-m","pip","freeze"]))
        if not torch.cuda.is_available() or torch.cuda.device_count()!=1:
            raise ValueError("Choose exactly one free CUDA GPU using CUDA_VISIBLE_DEVICES")
        commit=subprocess.check_output(["git","-C",str(upstream),"rev-parse","HEAD"],text=True).strip()
        if commit!=PIN or PIN[:7] not in pcdet.__version__:
            raise ValueError("Unpinned OpenPCDet model")
        random.seed(487)
        np.random.seed(487)
        torch.manual_seed(487)
        groups=index(data)
        cfg=EasyDict(yaml.safe_load((upstream/"tools/cfgs/kitti_models/pointpillar.yaml").read_text())["MODEL"])
        head=cfg.DENSE_HEAD
        anchor=head.ANCHOR_GENERATOR_CONFIG[0]
        anchor.update(class_name="Vehicle",anchor_sizes=[[4.2,1.9,1.65]],anchor_bottom_heights=[0.])
        head.ANCHOR_GENERATOR_CONFIG=[anchor]
        cfg.POST_PROCESSING.SCORE_THRESH=.02
        cfg.POST_PROCESSING.NMS_CONFIG.NMS_THRESH=.1
        save(out/"model_config.json",dict(config=cfg,roi=ROI,voxel_size=SIZE,
             optimizer="AdamW",lr=.001,weight_decay=.01,batch_size=4,epochs=epochs,augmentation="quarter turns"))
        descriptor=SimpleNamespace(class_names=["Vehicle"],point_feature_encoder=SimpleNamespace(num_point_features=4),
            grid_size=np.array([256,256,1]),voxel_size=np.array(SIZE),point_cloud_range=np.array(ROI),
            depth_downsample_factor=1)
        model=build_network(cfg,1,descriptor).cuda()
        opt=torch.optim.AdamW(model.parameters(),lr=.001)
        def loader(split):
            return torch.utils.data.DataLoader(Clouds(groups[split],split=="train"),batch_size=4,shuffle=split=="train",
                  num_workers=2,collate_fn=collate,pin_memory=True,persistent_workers=True)
        train_loader=loader("train")
        val_loader=loader("val")
        state.update(status="training",train_frames=len(groups["train"]),val_frames=len(groups["val"]),
                     gpu=torch.cuda.get_device_name(),gpu_visible=os.environ.get("CUDA_VISIBLE_DEVICES"),
                     commit=commit,model_config_sha256=sha(out/"model_config.json"))
        save(out/"manifest.json",state)
        param=next(model.parameters())
        original=param.detach().clone()
        def to_gpu(batch):
            return {k:v.cuda(non_blocking=True) if torch.is_tensor(v) else v for k,v in batch.items()}
        for epoch in range(1,epochs+1):
            model.train()
            losses=[]
            for batch in train_loader:
                opt.zero_grad(set_to_none=True)
                ret,_,_=model(to_gpu(batch))
                loss=ret["loss"].mean()
                if not torch.isfinite(loss):
                    raise ValueError("Nonfinite loss")
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(),10,error_if_nonfinite=True)
                opt.step()
                model.update_global_step()
                losses.append(loss.item())
                state["steps"]+=1
                if state["steps"]==1:
                    state["verified_gpu_update"]=not torch.equal(original,param.detach())
                    if not state["verified_gpu_update"]:
                        raise ValueError("First GPU step did not change weights")
                    save(out/"manifest.json",state)
                    print(json.dumps(dict(event="first_gpu_update",gpu=state["gpu"],loss=losses[-1])),flush=True)
                if state["steps"]%32==0:
                    save(out/"manifest.json",state)
            state["history"].append(dict(epoch=epoch,mean_train_loss=float(np.mean(losses))))
            path=out/"latest.pt"
            tmp=out/"checkpoint.tmp"
            torch.save(dict(model_state=model.state_dict(),optimizer_state=opt.state_dict(),epoch=epoch,
                            steps=state["steps"],model_config_sha256=state["model_config_sha256"]),tmp)
            tmp.replace(path)
            save(out/"manifest.json",state)
            print(json.dumps(dict(steps=state["steps"],**state["history"][-1])),flush=True)
        model.eval()
        dets=[]
        total=0
        with torch.no_grad():
            for batch in val_loader:
                batch=to_gpu(batch)
                predicted,_=model(batch)
                for p,g in zip(predicted,batch["gt_boxes"]):
                    gt=g[g[:,7]>0,:7].contiguous()
                    total+=len(gt)
                    scores=p["pred_scores"].cpu().tolist()
                    iou=iou3d_nms_utils.boxes_iou3d_gpu(p["pred_boxes"].contiguous(),gt).cpu().numpy() if len(gt) and scores else None
                    used=set()
                    for i in sorted(range(len(scores)),key=lambda z:-scores[z]):
                        candidates=[j for j in range(len(gt)) if j not in used and iou[i,j]>=.5]
                        if candidates:
                            used.add(max(candidates,key=lambda j:iou[i,j]))
                        dets.append((scores[i],bool(candidates)))
        state.update(status="complete",dev_vehicle_ap50_allpoints=ap_allpoints(dets,total),dev_gt=total,
                     final_checkpoint_sha256=sha(path))
    except BaseException as exc:
        state.update(status="failed",error=repr(exc))
        raise
    finally:
        save(out/"manifest.json",state)
        print(json.dumps({k:v for k,v in state.items() if k in ("status","steps","dev_vehicle_ap50_allpoints","error")}),flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset",type=Path)
    p.add_argument("out",type=Path)
    p.add_argument("--upstream",type=Path,required=True)
    p.add_argument("--epochs",type=int,default=6)
    p.add_argument("--execute",action="store_true")
    a=p.parse_args()
    if not a.execute:
        print("Town10: fixed 6-epoch default, one GPU, separate validation drives. No training.")
    elif a.epochs<1:
        p.error("Positive epochs required")
    else:
        train(a.dataset,a.out,a.upstream,a.epochs)
