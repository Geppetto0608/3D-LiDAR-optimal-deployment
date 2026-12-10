"""Freeze direct library proposals for 1..10 roadside LiDARs, then audit by GT vehicle."""
import argparse
from collections import defaultdict
import math
from pathlib import Path
import sys

import numpy as np

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from carla_g1_select import compatible, execute, read
from carla_handoff import COLLECTOR, Observer, metrics, optical, risk, route, sha, write

CAP=10
PINS=HERE.parent/"TR-C/revision_01/transfer_gate_evidence/manifest.json"
LIBRARY=Path("/mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1")
CARD=dict(east=(1,0),north=(0,1),west=(-1,0),south=(0,-1))


def target_lines(geo):
    """Four near-cardinal arms, using outward lane tangents in right-handed local XY."""
    if geo["town"]!="Carla/Maps/Town10HD_Opt" or geo["junction"]!=189:
        raise ValueError("Only the four-arm development junction is supported")
    tangents=defaultdict(list)
    for q in np.asarray(geo["polygons"][1:]):
        a,b=q[:2].mean(axis=0),q[2:].mean(axis=0)
        v=b-a
        if np.linalg.norm(v)<1e-5:
            continue
        mid=(a+b)/2
        v=v/np.linalg.norm(v)
        if mid@v<0:
            v=-v
        arm=max(CARD,key=lambda k:mid@CARD[k])
        if v@CARD[arm]>.7:
            tangents[arm].append(v)
    if set(tangents)!=set(CARD):
        raise ValueError("Incomplete branch correspondence")
    axes={k:np.mean(v,axis=0) for k,v in tangents.items()}
    axes={k:v/np.linalg.norm(v) for k,v in axes.items()}
    ox,oy,_=geo["origin"]
    lines=defaultdict(list)
    for i,site in enumerate(geo["sites"]):
        xy=np.array([site["x"]-ox,oy-site["y"]])
        k=max(axes,key=lambda name:xy@axes[name])
        v=axes[k]
        side="left" if v[0]*xy[1]-v[1]*xy[0]>=0 else "right"
        lines[k,side].append((float(xy@v),i))
    for key,points in lines.items():
        lo,hi=min(points)[0],max(points)[0]
        lines[key]=[(0.5 if hi==lo else (s-lo)/(hi-lo),i) for s,i in sorted(points)]
    return axes,lines


def wrap(angle):
    return abs((angle+180)%360-180)


def project_layout(geo,axes,lines,by_site,ids,canonical):
    options=[]
    for i in ids:
        src=canonical[i]
        branch=src["branch_id"]
        direction=math.degrees(math.atan2(axes[branch][1],axes[branch][0]))
        # Source angles use mathematical XY; CARLA yaw grows towards Unreal +Y.
        yaw=-(direction+src["relative_yaw_deg"])
        row=[]
        for u,site in lines.get((branch,src["installation_line_id"]),[]):
            pool=by_site[site]
            ground=min(geo["poses"][j]["pose"][2] for j in pool)-3
            orient=[j for j in pool if abs(geo["poses"][j]["pose"][2]-ground-src["z_m"])<.001
                    and abs(geo["poses"][j]["pose"][4]-src["pitch_deg"])<.001]
            if orient:
                j=min(orient,key=lambda j:(wrap(geo["poses"][j]["pose"][3]-yaw),j))
                row.append((abs(u-src["u"]),wrap(geo["poses"][j]["pose"][3]-yaw),j,i))
        options.append(sorted(row))
    # Most constrained source member first; never silently transfer to the other side.
    chosen=[]
    for row in sorted(options,key=len):
        seat=next((r for r in row if all(compatible(geo["poses"][r[2]],geo["poses"][s[2]]) for s in chosen)),None)
        if seat is None:
            return None
        chosen.append(seat)
    return [dict(id=j,source_pose=i,u_error=u,yaw_error_deg=y) for u,y,j,i in chosen]


def library_layouts(geo,pins,library):
    axes,lines=target_lines(geo)
    by_site=defaultdict(list)
    for i,p in enumerate(geo["poses"]):
        by_site[p["site"]].append(i)
    bank=[]
    for filename,digest in sorted(pins.items()):
        path=library/filename
        if sha(path)!=digest:
            raise ValueError(f"Unpinned library: {filename}")
        data=read(path)
        if data["descriptor"]["topology"]!="CROSS":
            continue
        for profile,group in data["profiles"].items():
            for f in group["frontier"]:
                seen=set()
                for s in [dict(selected_ids=f["selected_ids"],**f["metrics"]),*f["alternatives"]]:
                    ids=tuple(sorted(s["selected_ids"]))
                    if not s["feasible"] or not ids or ids in seen:
                        continue
                    seen.add(ids)
                    pp=project_layout(geo,axes,lines,by_site,ids,data["canonical"])
                    if pp is not None:
                        bank.append(dict(source=filename,profile=profile,source_k=f["budget_k"],
                                         source_ids=ids,coverage=s["coverage_pct"],poses=pp))
    def rank(r):
        return (np.mean([p["u_error"] for p in r["poses"]]),
                np.mean([p["yaw_error_deg"] for p in r["poses"]]),-r["coverage"],r["source"],r["source_ids"])
    bank.sort(key=rank)
    sequence=[]
    for k in range(1,CAP+1):
        direct=next((r for r in bank if len(r["poses"])==k and r["source_k"]==k),None)
        if direct:
            members=[dict(**p,source=direct["source"],profile=direct["profile"],source_k=k,
                          source_layout=list(direct["source_ids"])) for p in direct["poses"]]
            mode="intact_source_layout"
        else:
            members=list(sequence[-1]["members"]) if sequence else []
            for row in bank:
                for p in row["poses"]:
                    if len(members)==k:
                        break
                    if all(compatible(geo["poses"][p["id"]],geo["poses"][m["id"]]) for m in members):
                        members.append(dict(**p,source=row["source"],profile=row["profile"],source_k=row["source_k"],
                                            source_layout=list(row["source_ids"])))
                if len(members)==k:
                    break
            if len(members)!=k:
                raise ValueError(f"Insufficient projected library sites for K={k}; no geometry fill")
            mode="composed_from_projected_library"
        sequence.append(dict(k=k,ids=sorted(m["id"] for m in members),mode=mode,members=members))
    return sequence


def controls(geo):
    poses=geo["poses"]
    world,weights,edge=route(geo)
    masks=np.array([optical(p["pose"],world) for p in poses])
    density=np.zeros(len(world),int)
    seq=[]
    for _ in range(CAP):
        allowed=[i for i,p in enumerate(poses) if all(compatible(p,poses[j]) for j in seq)]
        # Newly covered road length plus newly double-covered boundary length.
        w=weights*((density==0)+((density==1)&edge).astype(int))
        gain=masks[allowed]@w
        best=allowed[int(np.argmax(gain))]
        seq.append(best)
        density+=masks[best]
    seqs={"geometry":seq}
    for seed in (0,1,2):
        ids=[]
        for i in np.random.default_rng(seed).permutation(len(poses)).tolist():
            if all(compatible(poses[i],poses[j]) for j in ids):
                ids.append(i)
            if len(ids)==CAP:
                break
        seqs[f"random_seed_{seed}"]=ids
    return {arm:[dict(k=k,ids=sorted(v[:k])) for k in range(1,CAP+1)] for arm,v in seqs.items()}


def design(root,pinfile,library):
    geo=read(root/"domain.json")
    pins=read(pinfile)["layout_pins"]
    if len(pins)!=12:
        raise ValueError("Expected frozen 12-map library")
    arms=dict(library=library_layouts(geo,pins,library),**controls(geo))
    for rows in arms.values():
        for r in rows:
            ids=r["ids"]
            if (len(ids)!=r["k"] or not all(compatible(geo["poses"][i],geo["poses"][j])
                    for n,i in enumerate(ids) for j in ids[:n])):
                raise ValueError("Invalid layout")
    return dict(max_k=CAP,junction=geo["junction"],arms=arms,layout_pins=pins,domain_sha256=sha(root/"domain.json"),
                note="Direct pre-outcome proposals. K=9/10 are not optimized K=9/10 source solutions.")


def vehicle_ids(log_hash,count):
    return [f"{log_hash}:v{slot:03d}" for slot in range(count)]


class FleetObserver(Observer):
    def __init__(self,geo,layouts,out,drive_info):
        super().__init__(geo,None,out)
        self.layouts=layouts
        self.drive_info=drive_info

    def evaluate(self,score):
        results={}
        roster={d:vehicle_ids(self.drive_info[d]["log_sha256"],v.shape[1]) for d,v in self.roi.items()}
        write(self.out/"vehicles.json",roster)
        for row in self.layouts:
            ids=row["ids"]
            for i in ids:
                if i not in self.cache:
                    self.cache[i]=self.observe(score,[i])[0]
            fused,fp,ap=self.observe(score,ids)
            rec={}
            for d in self.roi:
                single=[self.cache[i][d] for i in ids]
                inputs=single if len(ids)>1 else [single[0],np.zeros_like(single[0])]
                m=metrics(self.roi[d],self.inside[d],fused[d],*inputs)
                for field in ("visits","events","sensor_switches"):
                    for event in m[field]:
                        event["vehicle_id"]=roster[d][event["vehicle"]]
                m["false_positives"]=fp[d]
                m["risk"]=risk(m)
                rec[d]=m
                np.savez_compressed(self.out/f'k{row["k"]}-d{d}.npz',vehicle_ids=roster[d],
                                    pose_ids=ids,single=np.stack(single),fused=fused[d],
                                    roi=self.roi[d],junction=self.inside[d])
            risks=[m["risk"] for m in rec.values()]
            r=dict(k=row["k"],ids=ids,ap50=ap,risk=None if None in risks else float(np.mean(risks)))
            write(self.out/f'k{row["k"]}.json',dict(**r,drives=rec))
            results[row["k"]]=r
        return results


def at_most(results,cap):
    rows=[r for k,r in results.items() if k<=cap and r["risk"] is not None]
    if not rows:
        return None
    ap=max(r["ap50"] for r in rows)
    return min((r for r in rows if r["ap50"]>=ap-1.),key=lambda r:(r["risk"],r["k"],-r["ap50"]))["k"]


def audit(root,plan,out):
    state=read(root/"manifest.json")
    if (state["status"]!="complete" or state.get("decision")!="budget_condition_met_G2_not_run" or
        sha(root/"source/carla_g1_capture.py")!=COLLECTOR or sha(root/"domain.json")!=plan["domain_sha256"]):
        raise ValueError("Ineligible or changed development run")
    geo=read(root/"domain.json")
    info=[read(root/"jobs"/f"record{d}"/"receipt.json") for d in (0,1,2)]
    rows=plan["arms"]["library"]
    if (plan["max_k"]!=CAP or [r["k"] for r in rows]!=list(range(1,CAP+1)) or
            read(root/"spec.json")["script_sha256"]["carla_g1_capture.py"]!=COLLECTOR or
            any(r["status"]!="complete" for r in info) or len({r["log_sha256"] for r in info})!=3):
        raise ValueError("Invalid plan or drive identity")
    for row in rows:
        ids=row["ids"]
        if (len(ids)!=row["k"] or not all(0<=i<len(geo["poses"]) for i in ids)
                or not all(compatible(geo["poses"][i],geo["poses"][j]) for n,i in enumerate(ids) for j in ids[:n])):
            raise ValueError("Invalid budget or mount spacing")
    outcome={}
    out.mkdir(exist_ok=False)
    for phase,ds in (("selection",[0,1]),("check",[2])):
        folder=out/phase
        folder.mkdir()
        observer=FleetObserver(geo,rows,folder,info)
        res=execute(root,"continuity",observer,drive_ids=ds)
        outcome[phase]=res
        if phase=="selection":
            choices={k:at_most(res,k) for k in range(1,CAP+1)}
            write(out/"frozen_choices.json",choices)
    write(out/"summary.json",dict(status="complete",exact_k=outcome,
         at_most_check={b:outcome["check"].get(k) for b,k in choices.items()},
         note="Single development junction; GT detection continuity, not tracker-ID accuracy or optimality."))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("--library",type=Path,default=LIBRARY)
    p.add_argument("--pins",type=Path,default=PINS)
    p.add_argument("--freeze",type=Path)
    p.add_argument("--frozen-plan",type=Path)
    p.add_argument("--results",type=Path)
    args=p.parse_args()
    if args.frozen_plan or args.results:
        if not args.frozen_plan or not args.results or args.freeze:
            p.error("Use --frozen-plan together with a new --results")
        output=args.results.resolve()
        if args.root.resolve() in [output,*output.parents]:
            p.error("Output must be outside G1")
        audit(args.root,read(args.frozen_plan),output)
    else:
        d=design(args.root,args.pins,args.library)
        if args.freeze:
            write(args.freeze,d)
        print([(r["k"],r["mode"],r["ids"]) for r in d["arms"]["library"]])
