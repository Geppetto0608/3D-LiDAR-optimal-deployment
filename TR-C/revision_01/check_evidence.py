"""Independently read final selected IDs, counts and the receipt; no new search."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

REV = Path(__file__).resolve().parent
REPO = REV.parents[1]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()


def check(ok, message):
    if not ok:
        raise ValueError(message)


def audit(source, evidence):
    out = json.loads((evidence/"summary.json").read_text())
    freeze = json.loads((evidence/"freeze.json").read_text())
    check(digest(evidence/"rows.csv")==out["rows_sha256"] and
          digest(evidence/"freeze.json")==out["freeze_sha256"], "changed outputs")
    for rel,hash_ in freeze["inputs"].items():
        check(digest(source/rel)==hash_,rel)
    for rel,hash_ in freeze["code_sha256"].items():
        check(digest(REPO/rel)==hash_,rel)
    check(digest(REV/"FILL_PROTOCOL.md")==freeze["protocol_sha256"],"protocol")
    with (evidence/"rows.csv").open(newline="") as f:
        records=list(csv.DictReader(f))
    spec=json.loads((source/"spec.json").read_text())
    observed=set()
    effects=defaultdict(list)
    states=Counter(both=0,transfer_only=0,replacement_only=0,neither=0)
    expected=set()
    for scene,case in freeze["scenes"].items():
        d=source/"cases"/scene
        with np.load(d/"candidates.npz") as z:
            mask,crit,xy=z["packed_masks"],z["critical"],z["poses"][:,:2]
        costs=np.load(d/"installation_costs.npy")
        for profile,config in case["profiles"].items():
            params=spec["profiles"][profile]
            for k in case["ks"]:
                cell=[]
                values={}
                for arm,pool in config["arms"].items():
                    tag=(scene,profile,k,arm)
                    expected.add(tag)
                    rows=[r for r in records if (r["scene"],r["profile"],int(r["k"]),r["arm"])==tag]
                    check(len(rows)==1, str(tag))
                    r=rows[0]
                    observed.add(tag)
                    check(r["road"]==case["road"] and len(pool)==len(set(pool))==256 and
                          set(config["fill"])<=set(pool), "pool or map mismatch")
                    if arm!="transfer":
                        check(set(pool)&set(config["arms"]["transfer"])==set(config["fill"]), "changed common slots")
                    if not r["selected"]:
                        check(r["status"]=="no_feasible_found" and not r["coverage_pct"], "unexpected missing plan")
                        values[arm]=None
                        continue
                    ids=json.loads(r["selected"])
                    check(r["status"]=="feasible" and len(ids)==len(set(ids))<=k and set(ids)<=set(pool), "invalid plan")
                    for i,a in enumerate(ids):
                        for b in ids[:i]:
                            check(np.linalg.norm(xy[a]-xy[b])>=4-1e-7, "invalid spacing")
                    cost=params["cost_per_k"]
                    check(cost is None or costs[ids].sum()<=cost*k+1e-7, "cost")
                    road=np.unpackbits(mask[ids], axis=1, count=len(crit)).sum(axis=0)>0
                    check((road&crit).sum()>=np.ceil(crit.sum()*params["critical_coverage_ratio"]-1e-9), "critical")
                    values[arm]=100*road.mean()
                    check(abs(float(r["coverage_pct"])-values[arm])<1e-9, "objective")
                a=values["transfer"]
                for b in (values["replace_"+str(s)] for s in range(3)):
                    state=("both" if b is not None else "transfer_only") if a is not None else (
                           "replacement_only" if b is not None else "neither")
                    states[state]+=1
                    if state=="both":
                        cell.append(a-b)
                if cell:
                    effects[case["road"]].append(mean(cell))
    check(len(expected)==len(observed)==len(records)==out["rows"]==384, "incomplete records")
    check(states==out["feasibility"], "feasibility")
    check(sum(r["termination"]=="soft_deadline" for r in records)==out["selector_deadlines"],"timeout count")
    for road, vals in effects.items():
        check(abs(mean(vals)-out["roads"][road]["effect_pp"])<1e-9, "map mean")
    check(abs(mean(mean(v) for v in effects.values())-out["map_macro_pp"])<1e-9,"macro")
    return dict(status="passed",checked_returns=len(records),paired_seeds=sum(states.values()),
                source_masks="archived; no independent physical raycast",summary_sha256=digest(evidence/"summary.json"))


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",type=Path,default=Path("/mnt/hdd/hj_ws_results/library_mechanism_development_20261127"))
    parser.add_argument("--evidence",type=Path,default=REV/"fill_evidence")
    args=parser.parse_args()
    print(json.dumps(audit(args.source,args.evidence),indent=2))
