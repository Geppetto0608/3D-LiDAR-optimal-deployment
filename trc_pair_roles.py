"""Freeze pair-role proposals, then compare them to matched controls on separate junctions."""
import argparse
from collections import defaultdict
from copy import copy
import csv
import gzip
from itertools import combinations
import json
from pathlib import Path
import shutil
import tempfile
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import Point

import trc_condition_transfer as old
from scripts.acquire_pair_windows import WINDOWS
from src.methods import pair_roles as roles

net,cs,check,save=old.net,old.cs,old.check,old.save
BASE,GRID=old.BASE,old.GRID
DOC=BASE/"TR-C/revision_01/PAIR_ROLE_PROTOCOL.md"
DATA=BASE/"data/public/trc_pair_20261207"
SOURCE=BASE/"results/library_rsu_stress_20261123"
DEV=BASE/"TR-C/revision_01/condition_evidence/manifest.json"
ARMS=("role","matched","geometry","fixed")


def build_book(layouts):
    pins=net.read(net.R1/"manifest.json")["library_hashes"]
    by_src=defaultdict(list)
    for group in layouts.values():
        for l in group:
            by_src[l["source"]].append(l)
    book={}
    for name,entries in sorted(by_src.items()):
        folder=Path("library")/name
        path=SOURCE/folder/"candidates.npz"
        hashes={f:pins[str(folder/f)] for f in ("result.json","candidates.npz","layouts.json")}
        check(net.old.digest(path)==hashes["candidates.npz"] and
              net.old.digest(net.R1/folder/"result.json")==hashes["result.json"],"Archive pin mismatch")
        record=net.read(net.R1/folder/"result.json")
        check(record["artifact_hashes"]=={k:v for k,v in hashes.items() if k!="result.json"} and
              record["validated_direct"],"Source provenance mismatch")
        entry=roles.extract(path,record["descriptor"],entries)
        book[name]={**entry,"hashes":hashes}
    check(len(book)==12,"Missing source map")
    return book


def target_bins(g,c):
    center,arms=next(j for n,j in zip(g.junction_ids,g.junctions) if str(n)==c["node"])
    directions=[np.array(a.interpolate(min(12.,a.length)).coords[0])-center for a in arms]
    mapping=net.old.branch_map([float(np.degrees(np.arctan2(v[1],v[0]))%360) for v in directions])
    line=arms[mapping["south"]]
    bins=np.full(len(c["targets"]),-1,int)
    bins[c["critical"]]=roles.station_bin([line.project(Point(t[:2])) for t in c["targets"][c["critical"]]])
    check(np.array_equal(bins>=0,c["critical"]),"Station bins do not partition priority group")
    return [cs.bits(bins==k) for k in range(5)]


def rank_pairs(g,c,legal,layouts,radial,angles,bins,geo,book):
    ranked=[]
    for idx,l in enumerate(layouts[c["topology"],"redundancy"]):
        poses=old.project(g,c,l,legal)
        if not poses:
            continue
        best=(0.,0,0); front=[]; evidence=None
        for a,b in combinations(poses,2):
            i,j=sorted((a["pose"]//GRID,b["pose"]//GRID))
            if not cs.permitted(g.xy,g.cost,i,j):
                continue
            potential=radial[i]&radial[j]&angles[i,j]
            counts=[(potential&group).bit_count() for group in bins]
            source=(a["source_pose"],b["source_pose"])
            weighted,detail=(sum(counts),{}) if book is None else roles.estimate(
                book[l["source"]],source,"south",counts)
            score=(weighted,sum(counts),(radial[i]|radial[j]).bit_count())
            if not front or score>best:
                best,front,evidence=score,[a,b],detail
        retained=len({p["pose"]//GRID for p in poses})
        err=sum(p["station_error"] for p in poses)/len(poses)
        rank=(-best[0],-best[1],-best[2],-retained,err,-l["overlap"],idx)
        info=dict(source=l["source"],layout=l["ids"],target_pair=[p["pose"] for p in front],
                  weighted_score=best[0],role=evidence)
        ranked.append((rank,front+[p for p in poses if p not in front],info))
    seen={}
    for _,poses,info in sorted(ranked,key=lambda x:x[0]):
        for p in poses:
            seen.setdefault(p["pose"],{**info,**p})
    for i in geo:
        seen.setdefault(i,dict(pose=i,source=None))
    details=list(seen.values())[:max(old.QS)]
    ids=[r["pose"] for r in details]
    check(len(ids)==max(old.QS) and all(p//GRID in legal for p in ids),"Wrong domain/budget")
    return ids,details


def check_extents(records,development):
    decode=old.prior.as_box
    previous=[decode(r["bbox"]) for r in development["inputs"].values()]
    previous.extend(decode(s) for s in old.prior.spatial.WINDOWS.values())
    previous.append(old.prior.cold.BBOX)
    with gzip.open(net.old.DATA/"map.osm.gz") as stream:
        previous.append(old.prior.bbox(ET.parse(stream).getroot().find("bounds").attrib))
    check(records.keys()==WINDOWS.keys(),"Missing map snapshot")
    for w in WINDOWS:
        check(records[w]["bbox"]==WINDOWS[w],"Changed evaluation boundary")
        a,b,c,d=decode(WINDOWS[w])
        check(all(c<=x or xx<=a or d<=y or yy<=b for x,y,xx,yy in previous),"Overlapping window")
        previous.append((a,b,c,d))


def freeze(out,layouts,book,state,development):
    inputs=net.read(DATA/"sources.json"); check_extents(inputs,development)
    state["inputs"]=inputs
    previous_ids={name.split("_")[-1] for name in development["cases"]}
    used_ids=set(); facilities=set(); jobs=[]
    for w,rec in inputs.items():
        with tempfile.TemporaryDirectory() as tmp:
            try:
                g=old.prior.spatial.loader(rec)(DATA/(w+".osm.gz"),Path(tmp))
            except ValueError as exc:
                if str(exc) not in {"Empty service data","Unsupported window"}:
                    raise
                state["windows"][w]=dict(eligible=0,reason=str(exc))
                continue
        local=old.cases(g)
        state["windows"][w]=dict(eligible=len(local),planned=2)
        for c in local:
            check(c["node"] not in previous_ids|used_ids,"Repeated OSM junction")
            used_ids.add(c["node"])
            site_ids={g.mounts[i][0] for i in c["sites"]}
            check(site_ids.isdisjoint(facilities),"Repeated inventory site")
            facilities.update(site_ids)
            key=w+"_"+c["node"]; bins=target_bins(g,c)
            state["cases"][key]=dict(topology=c["topology"],sites=len(c["sites"]),road=len(c["targets"]),
                priority=int(c["critical"].sum()),blocked=c["blocked"],facilities=sorted(site_ids))
            for closed in (False,True):
                legal=sorted(i for i,f in c["sites"].items() if not closed or f[:2]!=c["blocked"])
                radial,angles=cs.opportunity(g.xy,legal,c["targets"],c["critical"])
                ref=old.proposals(g,c,legal,layouts,radial,angles,closed,True)
                args=(g,c,legal,layouts,radial,angles,bins,ref["geometry"]["ids"])
                ids,reasons=rank_pairs(*args,book)
                neutral,_=rank_pairs(*args,None)
                check(neutral==ref["matched"]["ids"],"Ablation changes more than the source feature")
                orders={arm:ref[arm]["ids"] for arm in ARMS if arm!="role"}
                p=out/f"{key}-{int(closed)}.json"
                save(p,dict(orders={"role":ids,**orders},reasons=reasons,legal=legal,
                            target_bin_counts=[b.bit_count() for b in bins]))
                state["proposals"][p.name]=net.old.digest(p)
                jobs.append((w,key,g,c,closed,angles,p))
    check(bool(jobs),"No eligible sites")
    return jobs


def compute(out,jobs,state):
    results=[]; diagnostics=[]; audited={}
    for w,key,g,c,closed,angles,path in jobs:
        check(net.old.digest(path)==state["proposals"][path.name],"Modified shortlist")
        frozen=net.read(path); legal=frozen["legal"]; crit=cs.bits(c["critical"])
        ids=[s*GRID+j for s in legal for j in range(GRID)]
        if key not in audited:
            local=copy(g); local.targets=c["targets"]; local.near=cKDTree(local.targets[:,:2])
            full_masks,_=old.mask_query(net.VisibilitySession(local),ids)
            scene=net.independent(local)
            direct={p:scene.mask(g.poses[p]) for p in ids}
            check(all(cs.bits(direct[p])==v for p,v in full_masks.items()),"Full mask replay disagrees")
            audited[key]=(full_masks,scene,direct)
        masks,scene,direct=audited[key]
        sol_full=cs.solve(ids,masks,g.cost,g.xy,GRID,crit,angles,len(c["targets"]),True)
        full=sol_full["plan"]
        old.verify_plan(g,c,legal,ids,full,True,scene,direct)
        for arm in (*ARMS,"full"):
            order=ids if arm=="full" else frozen["orders"][arm]
            for q in ([len(ids)] if arm=="full" else old.QS):
                sol=sol_full if arm=="full" else cs.solve(order[:q],masks,g.cost,g.xy,GRID,crit,angles,len(c["targets"]),True)
                plan=sol["plan"]
                if plan:
                    check(full and plan["cost"]>=full["cost"]-1e-8,"Invalid lower bound")
                    old.verify_plan(g,c,legal,order[:q],plan,True,scene,direct)
                results.append(dict(window=w,case=key,closed=int(closed),q=q,arm=arm,
                    feasible=plan is not None,full_feasible=bool(full),cost=plan["cost"] if plan else None,
                    ids=",".join(map(str,plan["ids"])) if plan else "",priority=plan["priority_seen"] if plan else None,
                    road=plan["road_seen"] if plan else None,eligible_plans=sol["physical_plans"],
                    feasible_plans=sol["feasible_plans"]))
        for r in frozen["reasons"][:32]:
            if not r.get("target_pair"):
                continue
            a,b=r["target_pair"]
            i,j=sorted((a//GRID,b//GRID))
            diagnostics.append(dict(case=key,closed=int(closed),candidate=r["pose"],source=r["source"],
                source_ids=r["role"]["source_pair"],tested_target_pair=[a,b],
                target_pair_both_in_primary_prefix={a,b}<=set(frozen["orders"]["role"][:32]),
                raw_opportunity=sum(r["role"]["target_counts"]),weighted_score=r["weighted_score"],
                observed_directional=(masks[a]&masks[b]&angles[i,j]&crit).bit_count(),bins=r["role"]))
    old.prior.write_rows(out/"results.csv",results)
    save(out/"diagnostics.json",diagnostics)
    state.update(rows=len(results),validated_plans=sum(r["feasible"] for r in results),
                 validated_masks=sum(len(v[0]) for v in audited.values()))
    return results


def summarize(out,rows,meta):
    index={(r["case"],r["closed"],r["q"],r["arm"]):r for r in rows}
    pairs=[]
    for case in meta["cases"]:
        for closed in (0,1):
            orders=net.read(out/f"{case}-{closed}.json")["orders"]
            for q in old.QS:
                a=index[case,closed,q,"role"]
                for control in ("matched","geometry","fixed"):
                    b=index[case,closed,q,control]
                    pairs.append(dict(case=case,closed=closed,q=q,control=control,
                        role_ok=a["feasible"],control_ok=b["feasible"],full_ok=a["full_feasible"],
                        role_cost=a["cost"],control_cost=b["cost"],
                        changed_ids=len(set(orders["role"][:q])-set(orders[control][:q])),
                        same_plan=a["ids"]==b["ids"] if a["feasible"] and b["feasible"] else None))
    old.prior.write_rows(out/"pairs.csv",pairs)


def run(out):
    out.mkdir(parents=True,exist_ok=False)
    files={Path(__file__).resolve(),Path(old.__file__),Path(roles.__file__),Path(cs.__file__),
           Path(old.prior.__file__),BASE/"src/methods/adaptive_pose_query.py",BASE/"scripts/acquire_pair_windows.py",
           old.EVIDENCE,DOC,DEV,*old.prior.spatial.SRC}
    code={str(p.relative_to(BASE)):net.old.digest(p) for p in sorted(files)}
    state=dict(started=net.now(),status="building_source_roles",code=code,windows={},cases={},proposals={})
    try:
        for p in files:
            dst=out/"source"/p.relative_to(BASE);dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,dst)
        layouts,state["layout_hashes"]=old.source_library()
        book=build_book(layouts)
        pack=out/"source_pair_roles.json.gz"
        pack.write_bytes(gzip.compress(json.dumps(dict(schema=1,bin_edges_m=[5,10,15,20,25,30],
            height_m=1.5,angle_deg=60,maps=book),sort_keys=True,separators=(",",":")).encode(),mtime=0))
        state.update(pair_book_hash=net.old.digest(pack),unique_source_pairs=sum(len(b["pairs"]) for b in book.values()),
                     source_layouts=sum(len(b["layouts"]) for b in book.values()))
        jobs=freeze(out,layouts,book,state,net.read(DEV))
        state["status"]="frozen_before_target_visibility";save(out/"freeze.json",state)
        rows=compute(out,jobs,state)
        summarize(out,rows,state)
        check(all(net.old.digest(BASE/p)==h for p,h in code.items()) and net.old.digest(pack)==state["pair_book_hash"],
              "Changed input or code")
        state["status"]="complete"
    except BaseException as e:
        state.update(status="failed",error=repr(e))
        raise
    finally:
        state["finished"]=net.now()
        save(out/"manifest.json",state)


def curate(root,out):
    m=net.read(root/"manifest.json")
    check(m["status"]=="complete" and m["validated_masks"]>0,"Unvalidated run")
    out.mkdir(parents=True,exist_ok=False)
    for name in ("manifest.json","freeze.json","results.csv","pairs.csv","source_pair_roles.json.gz","diagnostics.json"):
        shutil.copyfile(root/name,out/name)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",type=Path,default=BASE/"results/trc_pair_roles_20261207")
    mode=ap.add_mutually_exclusive_group()
    mode.add_argument("--execute",action="store_true")
    mode.add_argument("--curate",type=Path)
    a=ap.parse_args()
    if a.execute:
        run(a.output)
    elif a.curate:
        curate(a.output,a.curate)
    else:
        print("Dry run: 12 frozen sources, up to 8 separate test junctions; open/closed double service; "
              "Q=32/64/128 plus exact full control. No output or target scoring.")
