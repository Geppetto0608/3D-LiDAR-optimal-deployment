"""Profile-conditioned RSU siting on frozen inputs; score only with --execute."""

import argparse
from collections import defaultdict
from copy import copy
from itertools import combinations, zip_longest
from pathlib import Path
import shutil
import tempfile
from time import perf_counter

import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import Point

import trc_adaptive_query as prior
from src.methods import condition_siting as cs
from src.methods.adaptive_pose_query import pose_priority

net, save, check = prior.net, prior.save, prior.check
BASE = net.BASE
DOC = BASE/"TR-C/revision_01/CONDITION_TRANSFER_PROTOCOL.md"
EVIDENCE = BASE/"TR-C/revision_01/adaptive_evidence/provenance.json"
GRID = len(net.GRID)
ARMS = ("geometry","fixed","matched","union_rank")
QS = (32,64,128)


def source_library():
    pins = net.read(EVIDENCE)["layouts"]
    layouts = defaultdict(list)
    for name, sha in sorted(pins.items()):
        path = net.R1/name
        check(net.old.digest(path)==sha, "Frozen library hash mismatch")
        data = net.read(path)
        per = {}
        for profile in ("union","redundancy"):
            record, = [e for e in data["profiles"][profile]["frontier"] if e["budget_k"]==4]
            unique = {}
            for row in [dict(selected_ids=record["selected_ids"],**record["metrics"]),*record["alternatives"]]:
                ids = row["selected_ids"]
                if not row["feasible"] or not ids or len(set(ids))!=4:
                    continue
                unique.setdefault(tuple(sorted(ids)),dict(source=data["descriptor"]["name"],profile=profile,
                    ids=ids,poses=[data["canonical"][i] for i in ids],overlap=row["critical_overlap_pct"],
                    coverage=row["coverage_pct"]))
            per[profile]=list(unique.values())
        count=min(8,*(len(group) for group in per.values()))
        check(count>0, f"No comparable source layouts: {name}")
        for profile,group in per.items():
            layouts[data["descriptor"]["topology"],profile].append(group[:count])
    return {k:[v for group in zip_longest(*sources) for v in group if v is not None]
            for k,sources in layouts.items()},pins


def frame(arms, mapping, xy):
    point=Point(xy)
    a=min(range(len(arms)),key=lambda i:arms[i].distance(point))
    arm=arms[a]
    s=arm.project(point)
    v=np.array(arm.interpolate(min(arm.length,s+.5)).coords[0])-arm.interpolate(max(0.,s-.5)).coords[0]
    off=xy-np.array(arm.interpolate(s).coords[0])
    return (mapping[a],"left" if v[0]*off[1]-v[1]*off[0]>=0 else "right",
            s/arm.length,s,arm.distance(point))


def cases(g):
    accepted=[]
    for node,(center,arms) in sorted(zip(g.junction_ids,g.junctions),
            key=lambda row:(np.linalg.norm(row[1][0]),int(row[0]))):
        if g.window.boundary.distance(Point(center))<55 or any(
                np.linalg.norm(center-x["center"])<120 for x in accepted):
            continue
        directions=[np.array(a.interpolate(min(12.,a.length)).coords[0])-center for a in arms]
        bearings=[float(np.degrees(np.arctan2(v[1],v[0]))%360) for v in directions]
        mapping=net.old.branch_map(bearings)
        reverse={i:b for b,i in mapping.items()}
        sites={}
        for s in np.flatnonzero(np.linalg.norm(g.xy-center,axis=1)<=55):
            f=frame(arms,reverse,g.xy[s])
            if f[-1]<=25:
                sites[int(s)]=f
        if not 8<=len(sites)<=36:
            continue
        lines=defaultdict(list)
        for s,f in sites.items():
            lines[f[:2]].append(s)
        blocked=min(lines,key=lambda k:(-len(lines[k]),k))
        if len(sites)-len(lines[blocked])<8:
            continue
        ii=np.flatnonzero(np.linalg.norm(g.targets[:g.nr,:2]-center,axis=1)<=55)
        targets=g.targets[ii]
        critical=np.array([f[0]=="south" and 5<=f[3]<=30 and f[4]<=5
                           for f in (frame(arms,reverse,t[:2]) for t in targets)], dtype=bool)
        if critical.sum()<6:
            continue
        accepted.append(dict(node=str(node),center=center,sites=sites,blocked=blocked,indices=ii,
            targets=targets,critical=critical,bearings={b:bearings[i] for b,i in mapping.items()},
            topology="CROSS" if len(arms)==4 else "T_JUNCTION"))
        if len(accepted)==2:
            break
    return accepted


def project(g, case, layout, legal):
    out=[]; seen=set()
    for src,p in zip(layout["ids"], layout["poses"]):
        group=(p["branch_id"],p["installation_line_id"])
        seats=[s for s in legal if case["sites"][s][:2]==group]
        orient=[j for j,(z,_,pitch) in enumerate(net.GRID) if z==p["z_m"] and pitch==p["pitch_deg"]]
        if not seats or not orient:
            continue
        s=min(seats,key=lambda i:(abs(case["sites"][i][2]-p["u"]),i))
        desired=case["bearings"][group[0]]+p["relative_yaw_deg"]
        j=min(orient,key=lambda idx:(abs((g.poses[s*GRID+idx,3]-desired+180)%360-180),idx))
        pose=s*GRID+j
        if pose not in seen:
            out.append(dict(pose=pose,source_pose=src,branch=group[0],side=group[1],
                            station_error=abs(case["sites"][s][2]-p["u"])))
            seen.add(pose)
    return out


def pair_score(a,b,radial,angles,priority,double):
    key=tuple(sorted((a,b)))
    road=radial[a]|radial[b]
    service=radial[a]&radial[b]&angles[key] if double else road&priority
    return service.bit_count(), road.bit_count()


def proposals(g,case,legal,layouts,radial,angles,closed,double):
    crit=cs.bits(case["critical"])
    pairs=[(i,j) for i,j in combinations(legal,2) if cs.permitted(g.xy,g.cost,i,j)]
    pairs.sort(key=lambda p:(*[-v for v in pair_score(*p,radial,angles,crit,double)],
                             g.cost[p[0]]+g.cost[p[1]],p))
    sites=list(dict.fromkeys([s for pair in pairs for s in pair]+sorted(legal)))
    orient=pose_priority(net.GRID)
    geo=[s*GRID+orient[(r+j)%GRID] for j in range(GRID) for r,s in enumerate(sites)]
    records={}
    for arm in ARMS:
        start=perf_counter()
        seen={}
        if arm!="geometry":
            profile="redundancy" if double and arm=="matched" else "union"
            ranked=[]
            adapt=arm!="fixed" and (closed or double)
            for index,l in enumerate(layouts[case["topology"],profile]):
                pp=project(g,case,l,legal)
                if not pp:
                    continue
                opp=(0,0); front=[]
                if double and adapt:
                    for a,b in combinations(pp,2):
                        i,j=a["pose"]//GRID,b["pose"]//GRID
                        if not cs.permitted(g.xy,g.cost,i,j):
                            continue
                        score=pair_score(i,j,radial,angles,crit,True)
                        if not front or score>opp:
                            opp,front=score,[a,b]
                ordered=front+[p for p in pp if p not in front]
                retained=len({p["pose"]//GRID for p in pp})
                err=sum(p["station_error"] for p in pp)/len(pp)
                key=((-opp[0],-opp[1],-retained,err,-(l["overlap"] if double else l["coverage"]),index)
                     if adapt else (index,))
                ranked.append((key,ordered,dict(source=l["source"],profile=profile,
                    layout_ids=l["ids"],source_critical_double_pct=l["overlap"],
                    retained_sites=retained,mean_station_error=err,priority_pair_potential=opp[0],
                    priority_pair_ids=[v["pose"] for v in front])))
            generated=0
            for _,ordered,info in sorted(ranked,key=lambda r:r[0]):
                for p in ordered:
                    generated+=1
                    seen.setdefault(p["pose"],{**p,**info})
                if len(seen)>=max(QS):
                    break
        else:
            generated=0
        transferred=min(len(seen),max(QS))
        duplicates=generated-len(seen)
        for p in geo:
            if len(seen)>=max(QS):
                break
            seen.setdefault(p,dict(pose=p,profile="geometry"))
        reasons=list(seen.values())[:max(QS)]
        ids=[r["pose"] for r in reasons]
        check(len(ids)==len(set(ids))==max(QS) and all(i//GRID in legal for i in ids),"Bad shortlist")
        records[arm]=dict(ids=ids,reasons=reasons,transferred=transferred,duplicates=duplicates,
                          proposal_arm_sec=perf_counter()-start)
    if not (closed or double):
        check(records["fixed"]["ids"]==records["matched"]["ids"],"Failed negative control")
    if not double:
        check(records["union_rank"]["ids"]==records["matched"]["ids"],"Union identity failed")
    return records


def mask_query(scene, ids):
    matrix,stats=scene.query(ids)
    return {p:sum(1<<int(j) for j in matrix.indices[matrix.indptr[i]:matrix.indptr[i+1]])
            for i,p in enumerate(ids)},stats


def verify_plan(g,case,legal,ids,plan,double,scene,cache):
    if plan is None:
        return
    chosen=plan["ids"]
    sites=[p//GRID for p in chosen]
    check(0<len(sites)<=2 and set(chosen)<=set(ids) and set(sites)<=set(legal)
          and len(set(sites))==len(sites),"Invalid placement or out-of-pool")
    raw=[]
    for p in chosen:
        if p not in cache:
            cache[p]=scene.mask(g.poses[p])
        raw.append(cache[p])
    union=np.logical_or.reduce(raw)
    service=union & case["critical"]
    if len(sites)==2:
        check(np.linalg.norm(g.xy[sites[0]]-g.xy[sites[1]])>=4.-1e-8,"Separation")
    if double:
        if len(sites)<2:
            service=np.zeros_like(union)
        else:
            a,b=(g.xy[s]-case["targets"][:,:2] for s in sites)
            delta=np.abs((np.degrees(np.arctan2(a[:,1],a[:,0])-np.arctan2(b[:,1],b[:,0]))+180)%360-180)
            service=raw[0]&raw[1]&case["critical"]&(delta>=60.-1e-9)
            service &= (np.linalg.norm(a,axis=1)*np.linalg.norm(b,axis=1)>1e-10)
    cost=float(sum(g.cost[s] for s in sites))
    check(abs(cost-plan["cost"])<1e-8 and cost<=2.7+1e-9 and
          int(union.sum())==plan["road_seen"] and int(service.sum())==plan["priority_seen"] and
          5*union.sum()>=len(union) and 2*service.sum()>=case["critical"].sum(),"Direct replay mismatch")


def run(out):
    out.mkdir(parents=True,exist_ok=False)
    files={Path(__file__).resolve(),Path(cs.__file__),DOC,EVIDENCE,Path(prior.__file__),
           BASE/"src/methods/adaptive_pose_query.py",*prior.spatial.SRC}
    code={str(p.relative_to(BASE)):net.old.digest(p) for p in sorted(files)}
    state=dict(status="preflight",started=net.now(),code=code,cases={},windows={})
    try:
        inputs=net.read(EVIDENCE)["inputs"]
        layouts,state["layout_pins"]=source_library()
        state["source_layout_counts"]={str(k):len(v) for k,v in layouts.items()}
        state["inputs"]={k:inputs[k] for k in prior.NEW}
        for file in files:
            dest=out/"source"/file.relative_to(BASE)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(file,dest)
        jobs=[]; maps={}
        for w in prior.NEW:
            with tempfile.TemporaryDirectory() as tmp:
                g=prior.spatial.loader(inputs[w])(prior.DATA/(w+".osm.gz"),Path(tmp))
            local=cases(g); maps[w]=g
            state["windows"][w]=dict(planned=2,eligible=len(local))
            for c in local:
                case_id=w+"_"+c["node"]
                d=out/case_id
                d.mkdir()
                state["cases"][case_id]=dict(topology=c["topology"],road=len(c["targets"]),
                    priority=int(c["critical"].sum()),sites=len(c["sites"]),blocked=c["blocked"])
                save(d/"domain.json",dict(road_indices=c["indices"].tolist(),
                    priority_local_indices=np.flatnonzero(c["critical"]).tolist(),
                    mounts={s:dict(facility_id=g.mounts[s][0],branch=f[0],side=f[1],u=f[2])
                            for s,f in c["sites"].items()}))
                for closed in (False,True):
                    legal=sorted(s for s,f in c["sites"].items() if not closed or f[:2]!=c["blocked"])
                    for double in (False,True):
                        start=perf_counter()
                        radial,angles=cs.opportunity(g.xy,legal,c["targets"],c["critical"])
                        records=proposals(g,c,legal,layouts,radial,angles,closed,double)
                        proposal_wall=perf_counter()-start
                        path=d/f"proposals_{int(closed)}{int(double)}.json"
                        save(path,dict(legal=legal,arms=records,all_proposals_sec=proposal_wall))
                        jobs.append((w,case_id,c,angles,closed,double,path,net.old.digest(path)))
        check(bool(jobs),"No eligible cases")
        state["proposal_pins"]={str(p.relative_to(out)):sha for *_,p,sha in jobs}
        state["status"]="shortlists_frozen"
        save(out/"freeze.json",state)
        rows=[]; audits={}; validated=0; receipts=[]
        for w,case_id,c,angles,closed,double,path,sha in jobs:
            check(net.old.digest(path)==sha,"Unfrozen proposal")
            pack=net.read(path); legal=pack["legal"]; g=copy(maps[w])
            g.targets=c["targets"]; g.near=cKDTree(g.targets[:,:2])
            critical=cs.bits(c["critical"])
            if case_id not in audits:
                audits[case_id]=(net.independent(g),{})
            allids=[s*GRID+j for s in legal for j in range(GRID)]
            results=[]
            for arm in (*ARMS,"full"):
                session=net.VisibilitySession(g); masks={}; oldq=0
                ids=allids if arm=="full" else pack["arms"][arm]["ids"]
                elapsed=rays=0
                for q in ([len(ids)] if arm=="full" else QS):
                    t=perf_counter()
                    batch,stats=mask_query(session,ids[oldq:q])
                    masks.update(batch); oldq=q
                    elapsed+=perf_counter()-t; rays+=stats["segments_checked"]
                    if arm=="full":
                        direct,cache=audits[case_id]
                        for p in batch:
                            if p not in cache:
                                cache[p]=direct.mask(g.poses[p])
                            check(cs.bits(cache[p])==masks[p], f"Full-domain mask mismatch: {case_id}/{p}")
                    t=perf_counter()
                    sol=cs.solve(ids[:q],masks,g.cost,g.xy,GRID,critical,angles,len(g.targets),double)
                    selection=perf_counter()-t
                    p=sol["plan"]
                    verify_plan(g,c,legal,ids[:q],p,double,*audits[case_id])
                    validated+=int(p is not None)
                    results.append(dict(window=w,case=case_id,closed=int(closed),double=int(double),
                        arm=arm,q=q,feasible=p is not None,cost=None if p is None else p["cost"],
                        road_seen=None if p is None else p["road_seen"],
                        priority_seen=None if p is None else p["priority_seen"],
                        selected="" if p is None else ",".join(map(str,p["ids"])),
                        transferred=0 if arm=="full" else min(q,pack["arms"][arm]["transferred"]),
                        query_sec=elapsed,select_sec=selection,los_segments=rays,
                        **{k:v for k,v in sol.items() if k!="plan"}))
            full=results[-1]
            for r in results:
                r["full_feasible"]=full["feasible"]
                r["cost_minus_full"]=None
                if r["feasible"]:
                    check(full["feasible"] and r["cost"]>=full["cost"]-1e-8,"Invalid full-domain bound")
                    r["cost_minus_full"]=r["cost"]-full["cost"]
            rows.extend(results)
            receipts.append(dict(case=case_id,closed=int(closed),double=int(double),
                                 full_plans=full["physical_plans"],full_feasible=full["feasible"]))
        prior.write_rows(out/"results.csv",rows)
        check(all(net.old.digest(BASE/p)==h for p,h in code.items()),"Experiment code changed")
        state.update(status="complete",rows=len(rows),replayed_feasible_plans=validated,
                     finite_domain_controls=receipts,independent_unique_poses=sum(len(v[1]) for v in audits.values()))
    except BaseException as e:
        state.update(status="failed",error=repr(e))
        raise
    finally:
        state["finished"]=net.now()
        save(out/"manifest.json",state)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",type=Path,default=BASE/"results/trc_condition_transfer_20261206")
    ap.add_argument("--execute",action="store_true")
    args=ap.parse_args()
    if args.execute:
        run(args.output)
    else:
        print("Dry run: 3 reused windows, up to 6 junctions, 4 changed-service settings, "
              "4 equal-budget arms + exact full control. No files/visibility.")
