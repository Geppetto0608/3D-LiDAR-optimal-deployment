"""Time frozen PointPillars and K=2 forward selection on saved Town10 selection drives."""
import hashlib
import json
import math
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from carla_pointpillars_train import ROI, SIZE, ap_allpoints, collate, save, sha


def read(path):
    return json.loads(path.read_bytes())


def compatible(a,b):
    return a["site"]!=b["site"] and math.dist(a["pose"][:2],b["pose"][:2])>=4.


def forward(poses,score,report):
    chosen=[]
    for k in (1,2):
        best_id,best_ap=None,-1.
        for i,p in enumerate(poses):
            if any(not compatible(p,poses[j]) for j in chosen):
                continue
            result=score(chosen+[i])
            ap=result["ap"]
            if not math.isfinite(ap) or not 0<=ap<=100:
                raise ValueError("Invalid AP")
            report(k,i,result)
            if ap>best_ap:  # canonical pose ID breaks exact ties
                best_ap,best_id=ap,i
        if best_id is None:
            raise ValueError("No admissible extension")
        chosen.append(best_id)
    return chosen,best_ap


class Reader:
    def __init__(self,folder,i,receipt):
        n=receipt["counts"][str(i)]
        self.offset=np.cumsum([0]+n)
        path=folder/f"p{i}.bin"
        if len(n)!=200 or min(n)<0 or path.stat().st_size!=self.offset[-1]*16:
            raise ValueError(f"Invalid point stream {path}")
        self.data=np.memmap(path,dtype="<f4",mode="r").reshape(-1,4)

    def __getitem__(self,i):
        return self.data[self.offset[i]:self.offset[i+1]]


def execute(root,phase,observer=None,*,drive_ids=None):
    import torch
    from easydict import EasyDict
    from matplotlib.path import Path as PolygonPath
    import cumm.tensorview as tv
    from spconv.utils import Point2VoxelCPU3d
    from pcdet.models import build_network
    from pcdet.ops.iou3d_nms import iou3d_nms_utils
    import pcdet
    cfg=read(root/"spec.json")
    modeldir=Path(cfg["model"])
    m=read(modeldir/"manifest.json")
    if (m["status"]!="complete" or sha(modeldir/"latest.pt")!=cfg["weights_sha256"]
            or sha(modeldir/"model_config.json")!=cfg["model_config_sha256"]
            or pcdet.__version__!=m["pcdet"] or torch.__version__!=m["torch"]
            or torch.cuda.device_count()!=1):
        raise ValueError("Weights, config or inference environment mismatch")
    torch.manual_seed(487)
    conf=read(modeldir/"model_config.json")
    desc=SimpleNamespace(class_names=["Vehicle"],point_feature_encoder=SimpleNamespace(num_point_features=4),
             grid_size=np.array([256,256,1]),voxel_size=np.array(SIZE),point_cloud_range=np.array(ROI),depth_downsample_factor=1)
    model=build_network(EasyDict(conf["config"]),1,desc).cuda()
    weights=torch.load(modeldir/"latest.pt",weights_only=True,map_location="cpu")
    model.load_state_dict(weights["model_state"],strict=True)
    model.eval()
    vox=Point2VoxelCPU3d(vsize_xyz=SIZE,coors_range_xyz=ROI,num_point_features=4,max_num_points_per_voxel=24,max_num_voxels=24000)
    rings=[(PolygonPath(np.array(p["outer"])),[PolygonPath(np.array(h)) for h in p["holes"]])
           for p in read(root/"roi.json")]
    def inside(xy):
        mask=np.zeros(len(xy),bool)
        for exterior,holes in rings:
            inc=exterior.contains_points(xy)
            for h in holes:
                inc &= ~h.contains_points(xy)
            mask |= inc
        return mask
    def job(name):
        folder=root/"jobs"/name
        rec=read(folder/"receipt.json")
        if rec["verified_ticks"]!=200 or rec["status"]!="complete":
            raise ValueError("Incomplete capture")
        return folder,rec
    drives=[0] if phase=="pilot" else list(range(len(cfg["drives"])))
    if drive_ids is not None:
        if phase!="continuity" or observer is None or not drive_ids or not set(drive_ids)<=set(drives) or len(set(drive_ids))!=len(drive_ids):
            raise ValueError("Invalid continuity drive split")
        drives=list(drive_ids)
    poses=read(root/"domain.json")["poses"]
    jobs={}
    labels={}
    for d in drives:
        rdir=root/"jobs"/f"record{d}"
        source=read(rdir/"receipt.json")
        if sha(rdir/"labels.json")!=source["labels_sha256"]:
            raise ValueError("GT mismatch")
        frame_gt=[]
        for boxes in read(rdir/"labels.json"):
            boxes=np.array(boxes,np.float32).reshape(-1,7)
            mask=inside(boxes[:,:2])
            if observer is not None:
                observer.labels(d,len(frame_gt),boxes,mask,source["vehicles"])
            frame_gt.append(boxes[mask])
        if len(frame_gt)!=200:
            raise ValueError("Wrong GT frame count")
        labels[d]=frame_gt
        names=(["cal1","cal4"] if phase=="pilot" else [f"d{d}b{b}" for b in range(math.ceil(len(poses)/cfg["batch"]))])
        for name in names:
            folder,rec=job(name)
            if rec["log_sha256"]!=source["log_sha256"]:
                raise ValueError("Nonpaired source")
            for i in rec["ids"]:
                key=(d,i,name if phase=="pilot" else "")
                if key in jobs:
                    raise ValueError("Duplicate pose")
                jobs[key]=(folder,rec)
    if phase!="pilot" and len(jobs)!=len(poses)*len(drives):
        raise ValueError("Incomplete domain")
    @torch.inference_mode()
    def score(ids,name=""):
        torch.cuda.synchronize()
        t=time.monotonic()
        dets=[]
        total=0
        hashes=[]
        for d in drives:
            readers=[]
            for i in ids:
                folder,rec=jobs[(d,i,name)]
                readers.append(Reader(folder,i,rec))
            for start in range(0,200,4):
                batch=[]
                for tick in range(start,start+4):
                    pts=np.concatenate([r[tick] for r in readers])
                    v,c,n=vox.point_to_voxel(tv.from_numpy(pts))
                    # The spconv object reuses its output storage on the next call.
                    batch.append((v.numpy().copy(),c.numpy().copy(),n.numpy().copy(),labels[d][tick]))
                inputs=collate(batch)
                out,_=model({k:v.cuda() if torch.is_tensor(v) else v for k,v in inputs.items()})
                for tick,p in enumerate(out,start):
                    bx=p["pred_boxes"].contiguous()
                    sc=p["pred_scores"]
                    if not torch.isfinite(bx).all() or not torch.isfinite(sc).all():
                        raise ValueError("Nonfinite detector output")
                    if phase=="pilot":
                        raw=torch.cat((bx,sc[:,None]),1).cpu().numpy().astype("<f4")
                        hashes.append(hashlib.sha256(raw.tobytes()).hexdigest())
                    keep=torch.from_numpy(inside(bx[:,:2].cpu().numpy())).to(bx.device)
                    bx=bx[keep].contiguous()
                    scores=sc[keep].cpu().tolist()
                    gt=torch.from_numpy(labels[d][tick]).cuda()
                    total+=len(gt)
                    iou=iou3d_nms_utils.boxes_iou3d_gpu(bx,gt).cpu().numpy() if len(gt) and scores else None
                    used=set()
                    if observer is not None:
                        detected=[]
                    for a in sorted(range(len(scores)),key=lambda z:-scores[z]):
                        jj=[j for j in range(len(gt)) if j not in used and iou[a,j]>=.5]
                        if jj:
                            target=max(jj,key=lambda j:iou[a,j])
                            used.add(target)
                            if observer is not None and scores[a]>=observer.threshold:
                                detected.append(target)
                        dets.append((scores[a],bool(jj)))
                    if observer is not None:
                        observer.frame(d,tick,detected,sum(s>=observer.threshold for s in scores))
        torch.cuda.synchronize()
        ap=ap_allpoints(dets,total)
        return dict(ap=ap,seconds=time.monotonic()-t,gt=total,frames=200*len(drives),**({"pred_hashes":hashes} if hashes else {}))
    if observer is not None:
        if phase!="continuity":
            raise ValueError("Use the separate continuity endpoint")
        return observer.evaluate(score)
    if phase=="pilot":
        ids=read(root/"jobs/cal4/job.json")["ids"]
        results={key:score(poses_,job_) for key,poses_,job_ in
                 [("one",[ids[0]],"cal1"),("same_input",[ids[0]],"cal1"),("batched_anchor",[ids[0]],"cal4"),("fused",ids[:2],"cal4")]}
        save(root/"detector_pilot.json",dict(status="complete",gpu=torch.cuda.get_device_name(),results=results))
        return
    count=0
    with (root/"selection.jsonl").open("x",buffering=1) as f:
        def report(k,i,r):
            nonlocal count
            count+=1
            f.write(json.dumps(dict(k=k,candidate=i,**r),allow_nan=False)+"\n")
            if count%10==0:
                save(root/"selection_progress.json",dict(k=k,layouts_evaluated=count,last_id=i))
        selected,ap=forward(poses,score,report)
    save(root/"selected.json",dict(status="complete",ids=selected,selection_drive_ap50=ap,layouts=count,
                                  drives=drives,detector_gpu=torch.cuda.get_device_name()))


if __name__=="__main__":
    execute(Path(sys.argv[1]),sys.argv[2])
