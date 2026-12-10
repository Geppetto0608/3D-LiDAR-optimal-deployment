"""Development-only K=2 continuity audit. Plan by geometry before reading detections."""
import argparse
from collections import defaultdict
import hashlib
import itertools
import json
import math
from pathlib import Path
import sys

import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from carla_g1_select import compatible, execute, read

COLLECTOR="d29d9eadf689f73949b13532eb6a465114e7e9b3e541b1f06c7163fa32e4c8ef"
FEATURES=("route_union","route_double","boundary_double","pole_gap_m")
RULES=dict(hz=10,score=.30,iou=.50,long_gap_ticks=3,half_window_ticks=5,boundary_m=10,
           target_height_m=1.5,layout_seed=20261208,max_proposals=256)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path,obj):
    with path.open("x") as f:
        json.dump(obj,f,indent=2,allow_nan=False)
        f.write("\n")


def route(geo):
    rect=np.array(geo["polygons"][0],float)
    segs={}
    for q in np.asarray(geo["polygons"][1:],float):
        a,b=q[:2].mean(axis=0),q[2:].mean(axis=0)
        key=tuple(sorted((tuple(a.round(2)),tuple(b.round(2)))))
        length=float(np.linalg.norm(b-a))
        if length>1e-6:
            segs.setdefault(key,((a+b)/2,length))
    mid=np.array([p for p,_ in segs.values()])
    length=np.array([w for _,w in segs.values()])
    if not len(segs):
        raise ValueError("No approach centerlines")
    dist=np.full(len(mid),np.inf)
    for a,b in zip(rect,np.roll(rect,-1,axis=0)):
        v=b-a
        t=np.clip((mid-a)@v/(v@v),0,1)
        dist=np.minimum(dist,np.linalg.norm(mid-a-t[:,None]*v,axis=1))
    edge=dist<=RULES["boundary_m"]
    if not edge.any():
        raise ValueError("No boundary approach samples")
    origin=np.array(geo["origin"])
    world=np.column_stack((origin[0]+mid[:,0],origin[1]-mid[:,1],
                           np.full(len(mid),origin[2]+RULES["target_height_m"])))
    return world,length,edge


def optical(p,world):
    # Dot with the local up axis of a pitched CARLA sensor (yaw about +Z).
    d=world-np.asarray(p[:3])
    r=np.linalg.norm(d,axis=1)
    y,t=np.radians(p[3:])
    up=np.array([-np.sin(t)*np.cos(y),-np.sin(t)*np.sin(y),np.cos(t)])
    elevation=np.degrees(np.arcsin(np.clip(d@up/np.maximum(r,1e-12),-1,1)))
    return (r>0)&(r<=100)&(elevation>=-24.9)&(elevation<=2.)


def plan(geo):
    poses=geo["poses"]
    world,w,edge=route(geo)
    rng=np.random.default_rng(RULES["layout_seed"])
    sampled=set()
    for _ in range(RULES["max_proposals"]*30):
        if len(poses)<2:
            break
        i,j=sorted(map(int,rng.choice(len(poses),2,replace=False)))
        if compatible(poses[i],poses[j]):
            sampled.add((i,j))
        if len(sampled)>=RULES["max_proposals"]:
            break
    if len(sampled)<3:
        raise ValueError("Need at least three admissible pairs")
    masks={}
    rows=[]
    for i,j in sorted(sampled):
        for k in (i,j):
            if k not in masks:
                masks[k]=optical(poses[k]["pose"],world)
        a,b=masks[i],masks[j]
        frac=lambda mask,weight: float(np.average(mask,weights=weight))
        rows.append(dict(ids=[i,j],route_union=frac(a|b,w),route_double=frac(a&b,w),
                         boundary_double=frac((a&b)[edge],w[edge]),
                         pole_gap_m=math.dist(poses[i]["pose"][:2],poses[j]["pose"][:2])))
    rows.sort(key=lambda r:(r["boundary_double"],r["ids"]))
    # Systematic sample over sorted overlap, including endpoints. Ties are disclosed.
    take=np.linspace(0,len(rows)-1,min(12,len(rows)),dtype=int)
    return dict(rules=RULES,sampled_pairs=len(rows),site_count=len(geo["sites"]),
                junction=geo["junction"],town=geo["town"],pairs=[rows[i] for i in take])


def metrics(eligible,junction,hit,a,b,*others):
    """Each row is one ROI visit of a single GT vehicle. Columns A/B are single-detector hits."""
    arrays=[np.asarray(x) for x in (eligible,junction,hit,a,b,*others)]
    if any(x.dtype!=bool or x.shape!=arrays[0].shape for x in arrays) or arrays[0].ndim!=2:
        raise ValueError("Expected aligned boolean [tick, vehicle] arrays")
    eligible,junction,hit=arrays[:3]
    single=np.stack(arrays[3:])
    support=single.sum(axis=0)
    owner=single.argmax(axis=0)
    visits=[]
    events=[]
    switches=[]
    width=RULES["half_window_ticks"]
    censored=0
    for v in range(eligible.shape[1]):
        ticks=np.flatnonzero(eligible[:,v])
        for seq in np.split(ticks,np.where(np.diff(ticks)!=1)[0]+1):
            if not len(seq):
                continue
            h=hit[seq,v]
            longest=max((sum(1 for _ in run) for present,run in itertools.groupby(h) if not present),default=0)
            visits.append(dict(vehicle=v,first=int(seq[0]),last=int(seq[-1]),ticks=len(seq),
                               hits=int(h.sum()),longest_miss_ticks=longest))
            # Secondary, layout-dependent opportunities. Both-hit and neither-hit ticks
            # between the two exclusive observations stay in the handoff interval.
            exclusive=seq[support[seq,v]==1]
            for left,right in zip(exclusive[:-1],exclusive[1:]):
                if owner[left,v]==owner[right,v] or right-left>RULES["hz"]:
                    continue
                ix=slice(left,right+1)
                dual=support[ix,v]>=2
                switches.append(dict(vehicle=v,first=int(left),last=int(right),
                    from_a=bool(owner[left,v]==0),from_index=int(owner[left,v]),to_index=int(owner[right,v]),
                    unbroken=bool(hit[ix,v].all()),dual_ticks=int(dual.sum()),neither_ticks=int((support[ix,v]==0).sum())))
            # Crossings set only by the fixed junction rectangle, never by a detection.
            for c in np.flatnonzero(np.diff(junction[seq,v]))+1:
                if c-width<0 or c+width>=len(seq):
                    censored+=1
                    continue
                window=seq[c-width:c+width+1]
                hz=hit[window,v]
                events.append(dict(vehicle=v,tick=int(seq[c]),entering=bool(junction[seq[c],v]),
                                   unbroken=bool(hz.all()),hits=int(hz.sum()),
                                   dual_single_hits=int((support[window,v]>=2).sum()),
                                   fused_only_hits=int((hz&(support[window,v]==0)).sum())))
    gaps=[r["longest_miss_ticks"] for r in visits]
    return dict(visits=visits,events=events,sensor_switches=switches,censored_events=censored,
                gt_vehicle_frames=int(eligible.sum()),fused_hits=int((hit&eligible).sum()),
                boundary_events=len(events),
                unbroken_fraction=float(np.mean([r["unbroken"] for r in events])) if events else None,
                long_gap_visit_fraction=float(np.mean(np.array(gaps)>=RULES["long_gap_ticks"])) if gaps else None,
                p95_longest_gap_seconds=float(np.quantile(gaps,.95)/RULES["hz"]) if gaps else None)


def features(pair):
    return [float(pair[k]) for k in FEATURES]+[float(pair["boundary_double"])**2]


def risk(row):
    g,c=row["long_gap_visit_fraction"],row["unbroken_fraction"]
    if g is None or c is None:
        return None
    return .5*(g+1-c)


def local_learning(records):
    """Layout ranker development diagnostic, not transfer evidence. No tuning on test."""
    # Split by overlap rank before using labels; also hold out an entire drive.
    train=[r for n,r in enumerate(records) if n%3!=1]
    held=[r for n,r in enumerate(records) if n%3==1]
    X,y=[],[]
    for r in train:
        rr=[risk(r["drives"][str(d)]) for d in (0,1)]
        if None not in rr:
            X.append(features(r["pair"]))
            y.append(float(np.mean(rr)))
    meta=dict(train_drives=[0,1],test_drives=[2],train_pairs=[r["pair"]["ids"] for r in train],
              test_pairs=[r["pair"]["ids"] for r in held],defined_train_labels=len(y),
              features=[*FEATURES,"boundary_double_squared"],ridge_alpha=1.)
    if len(y)<6 or not held:
        return dict(**meta,status="insufficient_support")
    x=np.array(X)
    mu=x.mean(0)
    std=x.std(0)
    std[std<1e-8]=1.
    z=(x-mu)/std
    intercept=float(np.mean(y))
    coef=np.linalg.solve(z.T@z+np.eye(z.shape[1]),z.T@(np.array(y)-intercept))
    predictions=[float(intercept+((features(r["pair"])-mu)/std)@coef) for r in held]
    picks=dict(learned=int(np.argmin(predictions)),
               max_union=max(range(len(held)),key=lambda i:held[i]["pair"]["route_union"]),
               max_overlap=max(range(len(held)),key=lambda i:held[i]["pair"]["boundary_double"]))
    # Read test outcomes only after the three choices have been made. Never
    # replace a chosen layout when its held-out drive contains no crossings.
    return dict(**meta,status="fit",mean=mu.tolist(),scale=std.tolist(),intercept=intercept,
                coefficients=coef.tolist(),predictions=predictions,
                choices={k:dict(ids=held[i]["pair"]["ids"],test_risk=risk(held[i]["drives"]["2"]))
                         for k,i in picks.items()})


class Observer:
    threshold=RULES["score"]

    def __init__(self,geo,design,out):
        from matplotlib.path import Path as Ring
        self.rect=Ring(np.asarray(geo["polygons"][0]))
        self.design,self.out=design,out
        self.roi,self.inside,self.slots={},{},{}
        self.cache={}

    def labels(self,d,t,boxes,mask,count):
        if len(boxes)!=count or not np.isfinite(boxes).all():
            raise ValueError("Invalid persistent fleet")
        if d not in self.roi:
            self.roi[d]=np.zeros((200,count),bool)
            self.inside[d]=np.zeros_like(self.roi[d])
        self.roi[d][t]=mask
        self.inside[d][t]=self.rect.contains_points(boxes[:,:2])
        self.slots[d,t]=np.flatnonzero(mask)

    def frame(self,d,t,detected,predictions):
        self.hits[d][t,self.slots[d,t][detected]]=True
        self.fp[d]+=predictions-len(detected)
        self.frames[d]+=1

    def observe(self,score,ids):
        self.hits={d:np.zeros_like(mask) for d,mask in self.roi.items()}
        self.fp=defaultdict(int)
        self.frames=defaultdict(int)
        result=score(ids)
        if any(self.frames[d]!=200 for d in self.roi):
            raise ValueError("Incomplete observations")
        return self.hits,dict(self.fp),result["ap"]

    def evaluate(self,score):
        for pair in self.design["pairs"]:
            i,j=pair["ids"]
            for k in (i,j):
                if k not in self.cache:
                    self.cache[k]=self.observe(score,[k])[0]
            fused,fp,ap=self.observe(score,[i,j])
            drives={}
            rows=[]
            boundary=[]
            for d in self.roi:
                r=metrics(self.roi[d],self.inside[d],fused[d],self.cache[i][d],self.cache[j][d])
                # Keep sufficient per-frame evidence to audit all three detection streams.
                np.savez_compressed(self.out/f"{i}-{j}-d{d}.npz",roi=self.roi[d],junction=self.inside[d],
                                    fused=fused[d],single_a=self.cache[i][d],single_b=self.cache[j][d])
                r["false_positives_at_threshold"]=fp[d]
                drives[d]=r
                rows.append(r["long_gap_visit_fraction"])
                boundary.append(None if r["unbroken_fraction"] is None else 1.-r["unbroken_fraction"])
            label=None if any(v is None for v in rows) else float(np.mean(rows))
            boundary_risk=None if any(v is None for v in boundary) else float(np.mean(boundary))
            write(self.out/f"pair-{i}-{j}.json",dict(pair=pair,drives=drives,ap50=ap,
                  drive_balanced_long_gap_risk=label,drive_balanced_boundary_break_risk=boundary_risk))


def main(root,out,run):
    geo=read(root/"domain.json")
    design=plan(geo)
    if not run:
        print(json.dumps(design,indent=2))
        return
    state=read(root/"manifest.json")
    spec=read(root/"spec.json")
    if (state["status"]!="complete" or state.get("decision")!="budget_condition_met_G2_not_run"
            or read(root/"selected.json")["status"]!="complete"):
        raise ValueError("Never run inference during G1 timing")
    if (geo["town"]!="Carla/Maps/Town10HD_Opt" or spec["frames"]!=200 or len(spec["drives"])!=3 or
            sha(root/"source/carla_g1_capture.py")!=COLLECTOR or
            spec["script_sha256"]["carla_g1_capture.py"]!=COLLECTOR):
        raise ValueError("Unverified fleet-slot identity or non-development input")
    if out==root or root in out.parents:
        raise ValueError("Output must be outside original study")
    out.mkdir(exist_ok=False)
    write(out/"plan.json",design)
    meta=dict(status="running",dataset=str(root),spec_sha256=sha(root/"spec.json"),
              domain_sha256=sha(root/"domain.json"),roi_sha256=sha(root/"roi.json"),
              code_sha256=sha(Path(__file__)),selector_sha256=sha(HERE/"carla_g1_select.py"),
              plan_sha256=sha(out/"plan.json"),weights_sha256=spec["weights_sha256"])
    try:
        execute(root,"continuity",Observer(geo,design,out))
        records=[read(out/f"pair-{i}-{j}.json") for i,j in (p["ids"] for p in design["pairs"])]
        write(out/"layout_learning.json",local_learning(records))
        meta["status"]="complete"
    except BaseException as exc:
        meta.update(status="failed",error=repr(exc))
        raise
    finally:
        write(out/"manifest.json",meta)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("g1",type=Path)
    p.add_argument("new_output",type=Path)
    p.add_argument("--execute",action="store_true")
    args=p.parse_args()
    main(args.g1.resolve(),args.new_output.resolve(),args.execute)
