"""Post-run diagnosis only: service already available to probes and held-out pair signs."""
import argparse
from collections import Counter
from copy import copy
from pathlib import Path

import trc_transfer_gate as exp


def diagnose(run,out):
    m=exp.net.read(run/"manifest.json")
    exp.check(m["status"]=="complete" and not out.exists(),"Need complete run and fresh destination")
    rows=[]
    for w,g,cases in exp.get_cases(m["test_inputs"],exp.DATA):
        for c in cases:
            name=f"{w}-{c['node']}-1.json"
            exp.check(exp.net.old.digest(run/name)==m["shortlist_pins"][name],"Receipt changed")
            pack=exp.net.read(run/name)
            d=exp.domain(g,c,True)
            bins=exp.prev.target_bins(g,c)
            ids=pack["probes"]
            masks={int(p):int(v,16) for p,v in pack["probe_masks"].items()}
            sol=exp.cs.solve(ids,masks,g.cost,g.xy,exp.GRID,exp.cs.bits(c["critical"]),d[2],len(c["targets"]),True)
            local=copy(g)
            local.targets=c["targets"]
            scene=exp.net.independent(local)
            labels=[]
            for k,b in enumerate(pack["bins"]):
                if b["prediction"] is None:
                    continue
                def hits(key):
                    a,z=b[key][0]["ids"]
                    va,vz=(exp.cs.bits(scene.mask(g.poses[p])) for p in (a,z))
                    return (va&vz&d[2][a//exp.GRID,z//exp.GRID]&bins[k]).bit_count()
                source,local_hits=hits("first_source"),hits("first_local")
                labels.append(dict(bin=k,prediction=b["prediction"],denominator=bins[k].bit_count(),
                                   source_hits=source,local_hits=local_hits))
            rows.append(dict(window=w,node=c["node"],probe_plan=sol["plan"],comparisons=labels))
    with out.open("x") as stream:
        import json
        json.dump(rows,stream,indent=2)
        stream.write("\n")
    print("eight-probe feasible:",sum(bool(r["probe_plan"]) for r in rows),"/",len(rows))
    print("held-out first pairs:",Counter("source" if b["source_hits"]>b["local_hits"] else
          "local" if b["source_hits"]<b["local_hits"] else "tie" for r in rows for b in r["comparisons"]))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    diagnose(args.run,args.out)
