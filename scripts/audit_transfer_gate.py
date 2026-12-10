"""Audit frozen equal-budget prefixes and export the paired decision table."""
import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import shutil


def read(p):
    return json.loads(p.read_bytes())


def demand(test, message):
    if not test:
        raise ValueError(message)


def pinned(root, filename, sha):
    p = root/filename
    demand(hashlib.sha256(p.read_bytes()).hexdigest()==sha, "Digest mismatch: "+filename)
    return read(p)


def audit(root, dest):
    state = read(root/"manifest.json")
    frozen = read(root/"freeze.json")
    demand(state["status"]=="complete" and frozen["status"]=="frozen_before_nonprobe_test_queries",
           "Not a completed frozen run")
    for field in ("model_hash","training_hash","shortlist_pins","test_inputs","test_counts","code"):
        demand(state[field]==frozen[field],"Freeze mismatch: "+field)
    rows = pinned(root,"results.json",state["results_hash"])
    fit = pinned(root,"model.json",state["model_hash"])
    data = pinned(root,"train.json",state["training_hash"])
    index = {(r["node"],r["closed"],r["arm"],r["q"]):r for r in rows if r["arm"]!="full"}
    full = {(r["node"],r["closed"]):r for r in rows if r["arm"]=="full"}
    demand(len(index)+len(full)==len(rows)==sum(state["test_counts"].values())*2*16 and
           len(full)==len(state["shortlist_pins"]),"Incomplete or duplicate rows")
    demand({s["node"] for s in data}.isdisjoint(r["node"] for r in rows),"Node leakage")
    pairs=[]
    for file,h in state["shortlist_pins"].items():
        win,node,cl = file[:-5].split("-")
        closed=int(cl)
        ref=full[node,closed]
        pack=pinned(root,file,h)
        orders=pack["orders"]
        for arm,arm_data in orders.items():
            ids=arm_data["ids"]
            demand(len(set(ids))==len(ids)==64 and ids[:8]==pack["probes"],"Invalid charged queries")
            demand([p for a in arm_data["actions"] for p in a["added"]]==ids[8:],"Invalid route receipt")
            for q in (16,32,64):
                r=index[node,closed,arm,q]
                demand(r["full_ok"]==ref["feasible"] and set(r["selected"])<=set(ids[:q])
                       and r["feasible"]==bool(r["selected"]),"Inconsistent selection")
                if arm=="learned":
                    continue
                ours=index[node,closed,"learned",q]
                pairs.append(dict(window=win,node=node,closed=closed,q=q,control=arm,
                    full=ref["feasible"],learned=ours["feasible"],other=r["feasible"],
                    replaced=len(set(orders["learned"]["ids"][:q])-set(ids[:q])),
                    changed_installation=(ours["selected"]!=r["selected"]) if ours["feasible"] and r["feasible"] else None,
                    delta_cost=ours["cost"]-r["cost"] if ours["feasible"] and r["feasible"] else None))
    primary=[r for r in pairs if r["q"]==32 and r["closed"]]
    summary = {}
    for arm in ("source","local","alternating","rule"):
        rr=[r for r in primary if r["control"]==arm]
        summary[arm]=dict(n=len(rr),both=sum(r["learned"] and r["other"] for r in rr),
            learned_only=sum(r["learned"] and not r["other"] for r in rr),
            control_only=sum(not r["learned"] and r["other"] for r in rr),
            neither=sum(not r["learned"] and not r["other"] for r in rr),
            full_ok=sum(r["full"] for r in rr), changed_pool=sum(bool(r["replaced"]) for r in rr),
            replaced_per_case=[r["replaced"] for r in rr],
            delta_cost_joint=[r["delta_cost"] for r in rr if r["delta_cost"] is not None])
    labels=Counter("source" if s["label"]>0 else "local" if s["label"]<0 else "tie" for s in data)
    report=dict(primary=summary,training_directions=labels,training_nodes=len(fit["training_nodes"]),
                supported_training_nodes=len({r["node"] for r in data}),windows=state["test_counts"])
    dest.mkdir(parents=True,exist_ok=False)
    for f in ("manifest.json","freeze.json","model.json","train.json","results.json",*state["shortlist_pins"]):
        shutil.copyfile(root/f,dest/f)
    (dest/"summary.json").write_text(json.dumps(report,indent=2)+"\n")
    if pairs:
        with (dest/"pairs.csv").open("w",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=list(pairs[0]))
            writer.writeheader()
            writer.writerows(pairs)
    print(json.dumps(report))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("run",type=Path)
    p.add_argument("destination",type=Path)
    args=p.parse_args()
    audit(args.run,args.destination)
