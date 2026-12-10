"""Illustrate the midpoint of check drive 2 with the original K<=10 study detector."""
import argparse
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.path import Path as Polygon
from matplotlib.patches import Rectangle
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"scripts"))
from carla_g1_select import Reader, read
from carla_pointpillars_train import ROI, SIZE, collate, sha


def predictions(g1, library, ticks):
    """Yield original-order fused points and thresholded boxes in batches of four."""
    import torch
    import cumm.tensorview as tv
    from easydict import EasyDict
    from pcdet.models import build_network
    from pcdet.ops.iou3d_nms import iou3d_nms_utils
    from spconv.utils import Point2VoxelCPU3d

    spec = read(g1/"spec.json")
    modeldir = Path(spec["model"])
    if (sha(modeldir/"latest.pt") != spec["weights_sha256"] or
            sha(modeldir/"model_config.json") != spec["model_config_sha256"]):
        raise ValueError("G1 model mismatch")
    base = library/"results"
    k = read(base/"frozen_choices.json")["10"]
    ids = read(base/"check"/f"k{k}.json")["ids"]
    drive = 2
    if not ticks or any(t < 0 or t >= 200 for t in ticks):
        raise ValueError("Expected scored tick indices 0..199")
    recdir = g1/"jobs"/f"record{drive}"
    rec = read(recdir/"receipt.json")
    assert sha(recdir/"labels.json") == rec["labels_sha256"]
    path = base/"check"/f"k{k}-d{drive}.npz"
    with np.load(path, allow_pickle=False) as z:
        assert z["pose_ids"].tolist() == ids
        saved_hit, saved_roi = z["fused"], z["roi"]
    readers = {}
    for folder in (g1/"jobs").glob(f"d{drive}b*"):
        r = read(folder/"receipt.json")
        for i in set(ids).intersection(r["ids"]):
            assert i not in readers and r["log_sha256"] == rec["log_sha256"] and r["verified_ticks"] == 200
            readers[i] = Reader(folder,i,r)
    rings = [(Polygon(r["outer"]), [Polygon(h) for h in r["holes"]]) for r in read(g1/"roi.json")]

    def inside(xy):
        mask = np.zeros(len(xy),bool)
        for outer,holes in rings:
            valid = outer.contains_points(xy)
            for h in holes:
                valid &= ~h.contains_points(xy)
            mask |= valid
        return mask

    labels = read(recdir/"labels.json")
    archive_sha = sha(path)
    torch.manual_seed(487)
    desc = SimpleNamespace(class_names=["Vehicle"],point_feature_encoder=SimpleNamespace(num_point_features=4),
                           grid_size=np.array([256,256,1]),voxel_size=np.array(SIZE),
                           point_cloud_range=np.array(ROI),depth_downsample_factor=1)
    model = build_network(EasyDict(read(modeldir/"model_config.json")["config"]),1,desc).cuda()
    model.load_state_dict(torch.load(modeldir/"latest.pt",weights_only=True,map_location="cpu")["model_state"])
    model.eval()
    vox = Point2VoxelCPU3d(vsize_xyz=SIZE,coors_range_xyz=ROI,num_point_features=4,
                           max_num_points_per_voxel=24,max_num_voxels=24000)
    with torch.inference_mode():
        for start in sorted({t//4*4 for t in ticks}):
            batch, clouds = [], []
            for t in range(start,start+4):
                points = np.concatenate([readers[i][t] for i in ids])
                clouds.append(points)
                v,c,n = vox.point_to_voxel(tv.from_numpy(points))
                batch.append((v.numpy().copy(),c.numpy().copy(),n.numpy().copy(),np.empty((0,7),np.float32)))
            inp = collate(batch)
            result,_ = model({key:v.cuda() if torch.is_tensor(v) else v for key,v in inp.items()})
            for offset,pred in enumerate(result):
                tick = start+offset
                if tick not in ticks:
                    continue
                gt = np.asarray(labels[tick],np.float32)
                mask = inside(gt[:,:2])
                assert np.array_equal(mask,saved_roi[tick])
                slots = np.flatnonzero(mask)
                gt = gt[mask]
                b = pred["pred_boxes"].contiguous()
                s = pred["pred_scores"].cpu().numpy()
                keep = inside(b[:,:2].cpu().numpy()) & (s>=.30)
                boxes = b[torch.from_numpy(keep).cuda()].contiguous()
                scores = s[keep]
                ious = (iou3d_nms_utils.boxes_iou3d_gpu(boxes,torch.from_numpy(gt).cuda()).cpu().numpy()
                        if len(boxes) and len(gt) else np.empty((len(boxes),len(gt))))
                report = describe(spec,rec,archive_sha,k,ids,drive,tick,clouds[offset],gt,slots,
                                  boxes.cpu().numpy(),scores,ious,saved_hit[tick])
                yield report,clouds[offset],rings


def describe(spec,rec,archive_sha,k,ids,drive,tick,cloud,gt,slots,boxes,scores,ious,saved_hit):
    pairs,matched = {},set()
    for i in np.argsort(-scores,kind="stable"):
        candidates = [j for j in range(len(gt)) if j not in matched and ious[i,j]>=.5]
        if candidates:
            j = max(candidates,key=lambda j:ious[i,j]); pairs[int(i)] = j; matched.add(j)
    assert sorted(int(slots[j]) for j in matched) == np.flatnonzero(saved_hit).tolist(), "Does not reproduce archived GT hits"
    counts = dict(tp=len(pairs),fp=len(boxes)-len(pairs),fn=len(gt)-len(pairs))
    outside_xy = (gt[:,0]<ROI[0]) | (gt[:,0]>=ROI[3]) | (gt[:,1]<ROI[1]) | (gt[:,1]>=ROI[4])
    report = dict(town=spec["town"],junction=spec["junction"],drive=drive,tick=tick,k=k,poses=ids,
                  points=len(cloud),gt=len(gt),predictions=len(boxes),**counts,
                  detector_input_roi=ROI, missed_gt_outside_input_xy=sum(bool(b) and j not in matched for j,b in enumerate(outside_xy)),
                  score_threshold=.3,iou3d_threshold=.5,record_sha256=rec["log_sha256"],
                  checkpoint_sha256=spec["weights_sha256"],saved_hits_sha256=archive_sha,matched_archived_vehicle_slots=True,
                  predicted=[dict(box=b.tolist(),score=float(scores[i]),matched_gt_slot=int(slots[pairs[i]]) if i in pairs else None)
                             for i,b in enumerate(boxes)],
                  truth=[dict(box=b.tolist(),gt_slot=int(slots[j]),matched=j in matched) for j,b in enumerate(gt)])
    return report


def run(g1, library, dest):
    (report,cloud,rings), = predictions(g1,library,[100])
    report["frame_rule"]="Fixed midpoint (zero-based tick 100 of 200), not selected by outcome"
    dest.mkdir(parents=True,exist_ok=False)
    (dest/"frame.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
    fig,axes=plt.subplots(1,2,figsize=(12,4.8),layout="constrained")
    bg,truth,hit,miss,fp = "#172326","#5CCAF1","#81EF93","#FFBC57","#FF649A"
    def outline(ax,b,color,ls="-",width=1.4):
        x,y,_,l,w,_,a=b
        xy=np.asarray([(l,w),(-l,w),(-l,-w),(l,-w),(l,w)])/2
        rot=np.array([[math.cos(a),-math.sin(a)],[math.sin(a),math.cos(a)]])
        xy=xy@rot.T+[x,y]
        ax.plot(*xy.T,color=color,ls=ls,lw=width)
    for idx,ax in enumerate(axes):
        ax.set_facecolor(bg)
        ax.add_patch(Rectangle((ROI[0],ROI[1]),ROI[3]-ROI[0],ROI[4]-ROI[1],fill=False,
                               linestyle=":",linewidth=1.2,edgecolor="#BDA1DA"))
        for ring,holes in rings:
            for polygon in [ring,*holes]:
                xy=polygon.vertices
                ax.plot(*np.vstack([xy,xy[0]]).T,color="#688886",lw=.7)
        ax.scatter(cloud[:,0],cloud[:,1],s=.32,c=cloud[:,2],cmap="bone",vmin=-1,vmax=4,alpha=.85,linewidths=0)
        ax.set(xlim=(-61,61),ylim=(-61,61),aspect="equal",xlabel="Detector X (m)",ylabel="Detector Y (m)")
        if idx:
            for r in report["truth"]:outline(ax,r["box"],truth if r["matched"] else miss,"--",1.5)
            for r in report["predicted"]:outline(ax,r["box"],hit if r["matched_gt_slot"] is not None else fp)
    axes[0].set_title(f"Fused LiDAR returns  |  {len(cloud):,} points",fontweight="bold")
    axes[1].set_title(f"Vehicle boxes  |  TP {report['tp']}   FP {report['fp']}   FN {report['fn']}",fontweight="bold")
    fig.legend(handles=[Line2D([],[],color=c,lw=2,ls=ls,label=s) for c,ls,s in
                        [(hit,"-","Matched prediction"),(truth,"--","Matched GT"),(fp,"-","Unmatched prediction"),(miss,"--","Missed GT"),
                         ("#9575AB",":","Detector input")]],loc="outside lower center",ncol=5,frameon=False,fontsize=9)
    fig.savefig(dest/"pointpillars.png",dpi=180)
    plt.close(fig)
    print({key:report[key] for key in ("tp","fp","fn")}, "archived vehicle slots agree")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("g1","library","out"): p.add_argument(name,type=Path)
    args=p.parse_args()
    run(args.g1,args.library,args.out)
