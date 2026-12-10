"""Post-hoc: can any two sensors on the whole modeled pair meet every floor?"""
import argparse
from itertools import combinations
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trc_pole_survey as study


def run(root,out):
    lock=study.net.read(root/"lock.json")
    study.net.check(lock["code"]==study.code_hashes(),"Changed study")
    g,labels,groups,steps,routes=study.load()
    study.net.check(g.hashes==lock["geometry"],"Changed scene")
    ids=[s*study.d.GRID+j for s in sorted(routes) for j in range(study.d.GRID)]
    scene=study.net.independent(g)
    mat,_=study.net.visibility(g,ids)
    flags=[]
    for j,i in enumerate(ids):
        ii=np.flatnonzero(scene.mask(g.poses[i]))
        study.net.check(np.array_equal(ii,mat.indices[mat.indptr[j]:mat.indptr[j+1]]),"Mask mismatch")
        flags.append(study.bits(ii))
    floors=[(study.bits(gr),(3*len(gr)+4)//5) for gr in groups]
    def ok(b):
        return all((b & gb).bit_count()>=n for gb,n in floors)
    count=[1,len(ids),0]
    hits=[int(ok(0)),sum(ok(b) for b in flags),0]
    witness=next(([ids[j]] for j,b in enumerate(flags) if ok(b)),None)
    sites=sorted(routes)
    offsets={s:j*study.d.GRID for j,s in enumerate(sites)}
    for s,t in combinations(sites,2):
        if np.linalg.norm(g.xy[s]-g.xy[t]) < 4-1e-8:
            continue
        for j in range(offsets[s],offsets[s]+study.d.GRID):
            for k in range(offsets[t],offsets[t]+study.d.GRID):
                count[2]+=1
                if ok(flags[j]|flags[k]):
                    hits[2]+=1
                    if witness is None:
                        witness=[ids[j],ids[k]]
    out.mkdir(parents=True,exist_ok=False)
    study.d.save(out/"k2_domain.json",dict(post_hoc=True,domain_sites=len(sites),verified_pose_masks=len(ids),
        plans_by_count=count,all_floors_met_by_count=hits,first_witness=witness,
        lock_sha256=study.net.old.digest(root/"lock.json"),script_sha256=study.net.old.digest(Path(__file__))))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path);ap.add_argument("out",type=Path)
    a=ap.parse_args();run(a.root,a.out)
