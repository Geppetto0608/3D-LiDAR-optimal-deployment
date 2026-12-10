"""Compare frozen pose ID sets separately from rank order, after evaluation."""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def audit(root,out):
    m=json.loads((root/"manifest.json").read_text())
    if m["status"]!="complete":
        raise ValueError("Incomplete run")
    rows=[]
    for filename,h in sorted(m["proposals"].items()):
        data=(root/filename).read_bytes()
        if hashlib.sha256(data).hexdigest()!=h:
            raise ValueError("Proposal file differs from the freeze")
        f=json.loads(data)
        case,closed=Path(filename).stem.rsplit("-",1)
        for q in (32,64,128):
            a,b=(f["orders"][arm][:q] for arm in ("role","matched"))
            rows.append(dict(case=case,closed=int(closed),q=q,source_poses_in_prefix=
                sum(r["source"] is not None for r in f["reasons"][:q]),different_members=len(set(a)-set(b)),
                different_rank_positions=sum(i!=j for i,j in zip(a,b,strict=True))))
    with out.open("x",newline="") as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]))
        w.writeheader();w.writerows(rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("out",type=Path)
    args=parser.parse_args()
    audit(args.root,args.out)
