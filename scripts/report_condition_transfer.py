"""Curate small, independently reproducible tables for a completed pilot."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
from statistics import mean


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_rows(path, rows):
    with path.open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def build(root,out):
    meta=read(root/"manifest.json")
    if meta["status"]!="complete" or not meta["replayed_feasible_plans"] and not meta["independent_unique_poses"]:
        raise ValueError("Incomplete physical verification")
    with (root/"results.csv").open() as f:
        rows=list(csv.DictReader(f))
    cases=sorted(meta["cases"])
    keys={(r["case"],int(r["closed"]),int(r["double"]),int(r["q"]),r["arm"]):r for r in rows}
    if len(keys)!=len(rows) or len(rows)!=52*len(cases):
        raise ValueError("Wrong row count")
    out.mkdir(parents=True,exist_ok=False)
    summary=[]; contrasts=[]; rationales=[]
    for c in (0,1):
        for d in (0,1):
            for q in (32,64,128):
                for control in ("fixed","union_rank","geometry"):
                    counts=dict(both=0,matched_only=0,control_only=0,neither=0)
                    count_full=0; diffs=[]
                    for case in cases:
                        path=root/case/f"proposals_{c}{d}.json"
                        if digest(path)!=meta["proposal_pins"][str(path.relative_to(root))]:
                            raise ValueError("Changed proposal receipt")
                        mr=keys[case,c,d,q,"matched"]; cr=keys[case,c,d,q,control]
                        a,b=mr["feasible"]=="True",cr["feasible"]=="True"
                        full=mr["full_feasible"]=="True"
                        label="both" if a and b else "matched_only" if a else "control_only" if b else "neither"
                        counts[label]+=1; count_full+=int(full)
                        if a and b:
                            diffs.append(float(mr["cost"])-float(cr["cost"]))
                        contrasts.append(dict(case=case,closed=c,double=d,q=q,control=control,
                           outcome=label,full_feasible=full,matched_cost=mr["cost"],control_cost=cr["cost"]))
                        if (c,d,q,control)==(1,1,32,"fixed"):
                            reasons=read(path)["arms"]["matched"]["reasons"][:q]
                            selected=set(map(int,mr["selected"].split(","))) if a else set()
                            for r in reasons:
                                rationales.append(dict(case=case,selected=int(r["pose"] in selected),**r))
                    summary.append(dict(closed=c,double=d,q=q,control=control,cases=len(cases),
                        full_feasible=count_full,**counts,
                        mean_cost_diff_joint=mean(diffs) if diffs else None))
    write_rows(out/"summary.csv",summary)
    write_rows(out/"paired.csv",contrasts)
    (out/"primary_provenance.json").write_text(json.dumps(rationales,indent=2)+"\n")
    for p in ("manifest.json","results.csv","freeze.json"):
        shutil.copyfile(root/p,out/p)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("out",type=Path)
    args=ap.parse_args()
    build(args.root,args.out)
