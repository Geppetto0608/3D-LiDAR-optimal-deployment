"""Verify development frame receipts and count oriented-box hits, without fitting anything."""
import argparse
from collections import Counter
import json
from pathlib import Path
import numpy as np

from carla_pointpillars_train import index, sha


def audit(root):
    groups=index(root)
    meta=json.loads((root/"manifest.json").read_bytes())
    summary={}
    for split,paths in groups.items():
        counts=Counter()
        for p in paths:
            with np.load(p,allow_pickle=False) as f:
                xyz=f["points"]
                boxes=f["boxes"]
            if (xyz.ndim!=2 or xyz.shape[1]!=4 or not len(xyz) or boxes.ndim!=2 or boxes.shape[1]!=7
                or not np.isfinite(xyz).all() or not np.isfinite(boxes).all()
                or not (boxes[:,3:6]>0).all() or (abs(xyz[:,:2])>=48.).any()
                or (xyz[:,2]<-4.).any() or (xyz[:,2]>=8.).any()):
                raise ValueError(f"Invalid coordinates in {p}")
            counts.update(frames=1,points=len(xyz),labels=len(boxes))
        for d in meta["drives"]:
            if d["split"]!=split:
                continue
            frames=set()
            for lay in d["layouts"]:
                ids={s["frame"] for s in lay["samples"]}
                if len(ids)!=12 or frames&ids or len(lay["poses"])!=lay["k"]:
                    raise ValueError("Duplicate frames or wrong layout")
                frames.update(ids)
                counts[f"k{lay['k']}_frames"]+=len(ids)
                s=lay["samples"][0]
                with np.load(root/"samples"/(s["id"]+".npz"),allow_pickle=False) as f:
                    xyz=f["points"][:,:3]
                    for x,y,z,l,w,h,yaw in f["boxes"]:
                        dx,dy=xyz[:,0]-x,xyz[:,1]-y
                        co,si=np.cos(yaw),np.sin(yaw)
                        hit=(abs(co*dx+si*dy)<=l/2+.1)&(abs(-si*dx+co*dy)<=w/2+.1)&(abs(xyz[:,2]-z)<=h/2+.1)
                        counts["audited_box_frames"]+=1
                        counts["audited_with_hits"]+=int(hit.any())
        summary[split]=dict(counts)
    return dict(status="complete",manifest_sha256=sha(root/"manifest.json"),
                hit_scope="first saved frame per layout; zero-hit GT remains in dataset",splits=summary)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset",type=Path)
    p.add_argument("report",type=Path)
    a=p.parse_args()
    r=audit(a.dataset)
    with a.report.open("x") as f:
        json.dump(r,f,indent=2)
    print(json.dumps(r))
