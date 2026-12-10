"""Read completed G1 receipts; never launch CARLA or infer a gate from partial times."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import median


def read(p):
    return json.loads(p.read_bytes())


def report(root):
    state=read(root/"manifest.json")
    out={k:state.get(k) for k in ("status","stage","error","domain_size","completed_full_pose_drives",
                                   "full_pose_drives","decision","full_total_seconds")}
    groups=defaultdict(list)
    ts=state["timing"]
    for k,t in ts.items():
        if not (k.startswith("cal") or k.startswith("d")):
            continue
        r=read(root/"jobs"/k/"receipt.json")
        n=len(r["ids"])
        if r["status"]!="complete" or r["verified_ticks"]!=200:
            raise ValueError(f"Bad timing receipt: {k}")
        groups[n].append(t/n)
    out["capture_200_frames_including_restart"]=[
        dict(batch=n,passes=len(vals),median_sec_per_pose=median(vals)) for n,vals in sorted(groups.items())]
    pilot=root/"detector_pilot.json"
    if pilot.exists():
        p=read(pilot)["results"]
        out["detector_200_frames"]={k:dict(seconds=v["seconds"],selection_drive_ap50=v["ap"]) for k,v in p.items()}
        out["exact_prediction_frames_vs_single"]={
            k:sum(a==b for a,b in zip(p["one"]["pred_hashes"],p[k]["pred_hashes"],strict=True))
            for k in ("same_input","batched_anchor")}
    if state["status"]=="complete":
        stages=dict(record=sum(v for k,v in ts.items() if k.startswith("record")),prepare=ts["prepare"],
                    capture=sum(v for k,v in ts.items() if k.startswith("d")),selection=ts["full"])
        if (state["completed_full_pose_drives"]!=state["full_pose_drives"]
                or abs(sum(stages.values())-state["full_total_seconds"])>1e-5):
            raise ValueError("Incomplete full-domain accounting")
        out.update(full_seconds_by_stage=stages,selected=read(root/"selected.json"))
    elif state["decision"] is not None:
        raise ValueError("Premature G1 decision")
    return out


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    print(json.dumps(report(p.parse_args().root),indent=2,allow_nan=False))
