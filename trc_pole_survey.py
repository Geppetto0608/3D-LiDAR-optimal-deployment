"""Lock two equal pole-visit lists, then adjudicate their union. No installation claims."""
import argparse
import csv
import json
from datetime import date
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy.spatial.distance import cdist

import trc_district_study as d
from scripts.freeze_trc_field_packet import position

net = d.net
BASE = net.BASE
DOC = BASE/"docs/research/TRC_POLE_SURVEY_PROTOCOL.md"
IMAGE = BASE/"docs/research/TRC_FIELD_IMAGERY_20261205.csv"
PAIR = ("4391189231","4650337783")
BUDGET = 8
CHECKS = ("presence","mount_and_permission","power_and_backhaul")


def csv_out(p, rows):
    with p.open("x",newline="") as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def load():
    g,pair,length,labels,groups,steps,routes=d.pair_domain(net.geometry())
    net.check(pair==PAIR and len(routes)>=BUDGET,"Unexpected pair/domain")
    net.check(sorted(i for gr in groups for i in gr)==list(range(len(g.targets))),"Target partition")
    return g,labels,groups,steps,routes


def proximity_order(g, sites, labels, groups, initial=()):
    proximity=np.maximum(0,1-cdist(g.xy[sites],g.targets[:,:2])/30)
    w=np.zeros(len(g.targets))
    for kind in ("arm","crosswalk"):
        members=[gr for tag,gr in zip(labels,groups) if tag[1]==kind]
        for gr in members:
            w[gr]=.5/(len(members)*len(gr))
    by_site={s:j for j,s in enumerate(sites)}
    chosen=list(initial)
    best=(np.max(proximity[[by_site[s] for s in chosen]],axis=0) if chosen else np.zeros(len(w)))
    while len(chosen)<BUDGET:
        gains=np.maximum(0,proximity-best)@w
        s=min((s for s in sites if s not in chosen),
              key=lambda i:(-gains[by_site[i]],g.cost[i],g.mounts[i][0]))
        chosen.append(s)
        best=np.maximum(best,proximity[by_site[s]])
    return chosen


def code_hashes():
    files=[Path(__file__),DOC,Path(d.__file__),Path(net.__file__),Path(net.old.__file__),
           BASE/"src/core/visibility.py",BASE/"src/environment.py",BASE/"scripts/freeze_trc_field_packet.py"]
    return {str(p.relative_to(BASE)):net.old.digest(p) for p in files}


def freeze(out):
    g,labels,groups,steps,routes=load()
    lib,pins=net.sources()
    sites=sorted(routes)
    order=net.transfer(g,np.array(sites),lib)
    src=list(dict.fromkeys(int(i)//d.GRID for i in order))[:BUDGET]
    lists={"library":proximity_order(g,sites,labels,groups,src),
           "service_priority":proximity_order(g,sites,labels,groups)}
    union=sorted(set().union(*lists.values()),key=lambda s:g.mounts[s][0])
    net.check(all(len(set(v))==len(v)==BUDGET for v in lists.values()),"Unequal survey budgets")
    out.mkdir(parents=True,exist_ok=False)
    packet=out/"blind";packet.mkdir()
    site_rows=[];pose_rows=[];target_rows=[]
    for s in union:
        fid,kind,xy,_=g.mounts[s]
        coord=position(xy,g.origin)
        site_rows.append(dict(facility_id=fid,inventory_type=kind,**coord))
        for i in range(s*d.GRID,(s+1)*d.GRID):
            _,_,h,y,p=g.poses[i]
            pose_rows.append(dict(facility_id=fid,pose_id=i,height_m=h,yaw_deg_utm_east_ccw=y,pitch_deg=p))
    for gr,tag in zip(groups,labels):
        for j,i in enumerate(gr):
            target_rows.append(dict(target_id=i,junction=tag[0],group=tag[1],branch=tag[2],index=j,
                z_m=g.targets[i,2],**position(g.targets[i,:2],g.origin)))
    csv_out(packet/"sites.csv",site_rows);csv_out(packet/"poses.csv",pose_rows);csv_out(packet/"targets.csv",target_rows)
    key=dict(pair=PAIR,budget=BUDGET,library_fill=BUDGET-len(src),domain_sites=len(sites),
             lists={k:[g.mounts[s][0] for s in v] for k,v in lists.items()})
    d.save(out/"arm_key.json",key)
    packet_hashes={p.name:net.old.digest(p) for p in packet.iterdir()}
    template={"packet_sites_sha256":packet_hashes["sites.csv"],"packet_poses_sha256":packet_hashes["poses.csv"],
              "packet_targets_sha256":packet_hashes["targets.csv"],"sites":{}}
    for r in site_rows:
        template["sites"][r["facility_id"]]={"checks":{k:{"status":"unknown","date":"","ref":""} for k in CHECKS},
            "allowed_poses":None,"mask_evidence":None,"observed":None}
    d.save(packet/"intake.json",template)
    d.save(out/"lock.json",dict(status="locked_before_visibility",date=net.now(),source_pins=pins,
         code=code_hashes(),geometry=g.hashes,key=net.old.digest(out/"arm_key.json"),
         blind={p.name:net.old.digest(p) for p in packet.iterdir()}))


def bits(indices):
    return sum(1<<int(i) for i in indices)


def solve(g, labels, groups, steps, routes, masks, ids):
    """Exact service comparison on these inspected poles only, including 0/1 sensors."""
    gb=[bits(gr) for gr in groups]
    floors=[(3*len(gr)+4)//5 for gr in groups]
    c=[i for i,t in enumerate(labels) if t[1]=="crosswalk"]
    a=[i for i,t in enumerate(labels) if t[1]=="arm"]
    ids=sorted(ids)
    score=None; chosen=(); checked=0; costs={}
    for k in range(3):
        for pp in combinations(ids,k):
            ss=tuple(i//d.GRID for i in pp)
            if k==2 and (ss[0]==ss[1] or np.linalg.norm(g.xy[ss[0]]-g.xy[ss[1]])<4-1e-8):
                continue
            if ss not in costs:
                costs[ss]=d.expense(g,pp,routes)["cost"]
            union=0
            for i in pp:
                union |= masks[i]
            counts=[(b & union).bit_count() for b in gb]
            xc=sum(counts[i]>=floors[i] for i in c); xa=sum(counts[i]>=floors[i] for i in a)
            rank=(xc==len(c) and xa==len(a),xc,xa,sum(counts[i] for i in c),
                  sum(counts[i] for i in a),-round(costs[ss],9),-k,tuple(-i for i in pp))
            checked+=1
            if score is None or rank>score:
                score,chosen=rank,pp
    density=np.array([sum((masks[i]>>j)&1 for i in chosen) for j in range(len(g.targets))])
    met=d.evaluate(g,density,chosen,routes,groups,labels,steps,.60)
    net.check(met["feasible"]==score[0],"Independent ranking check")
    return dict(pose_ids=chosen,facility_ids=[g.mounts[i//d.GRID][0] for i in chosen],plans_checked=checked,
        crosswalk_groups_met=score[1],approaches_met=score[2],crossings_seen=score[3],
        approach_samples_seen=score[4],max_blind_m=max(x["blind_m"] for x in met["service"] if x["blind_m"] is not None),
        **met)


def cite(e):
    net.check(isinstance(e,dict) and isinstance(e.get("ref"),str) and bool(e["ref"].strip()),"Missing evidence reference")
    date.fromisoformat(e["date"])


def adjudicate(entry, domain, n):
    checks=entry["checks"]
    net.check(set(checks)==set(CHECKS),"Incomplete site checks")
    status=[]
    for v in checks.values():
        s=v["status"]
        net.check(s in ("yes","no","unknown"),"Invalid field status")
        if s!="unknown":
            cite(v)
        status.append(s)
    if "no" in status:
        return "excluded",{}
    if "unknown" in status or entry.get("allowed_poses") is None:
        return "unknown",{}
    pp=entry["allowed_poses"]
    net.check(isinstance(pp,list) and all(type(i) is int for i in pp) and len(pp)==len(set(pp)) and
              set(pp)<=set(domain),"Invalid approved poses")
    if not pp:
        return "excluded",{}
    if entry.get("observed") is None or entry.get("mask_evidence") is None:
        return "unknown",{}
    ev=entry["mask_evidence"];cite(ev)
    net.check(ev.get("basis") in ("surveyed_occlusion","calibrated_scan","direct_observation")
              and ev.get("all_targets_assessed") is True,"Non-field or partial observations")
    seen=entry["observed"]
    net.check(set(seen)=={str(i) for i in pp},"Incomplete pose observation")
    masks={}
    for i in pp:
        js=seen[str(i)]
        net.check(isinstance(js,list) and all(type(j) is int and 0<=j<n for j in js)
                  and len(js)==len(set(js)),"Invalid target IDs")
        masks[i]=bits(js)
    return "cleared",masks


def score(root,out,intake):
    lock=net.read(root/"lock.json");key=net.read(root/"arm_key.json")
    net.check(lock["key"]==net.old.digest(root/"arm_key.json") and lock["code"]==code_hashes()
              and all(net.old.digest(root/"blind"/name)==sha for name,sha in lock["blind"].items()),"Changed frozen input")
    evidence=net.read(intake)
    for k in ("sites","poses","targets"):
        net.check(evidence["packet_"+k+"_sha256"]==lock["blind"][k+".csv"],"Evidence packet mismatch")
    g,labels,groups,steps,routes=load()
    net.check(g.hashes==lock["geometry"],"Changed geometry")
    idx={g.mounts[s][0]:s for s in routes}
    arms={k:[idx[f] for f in v] for k,v in key["lists"].items()}
    union=sorted(set().union(*arms.values()))
    net.check(set(evidence["sites"])=={g.mounts[s][0] for s in union},"Adjudicate exactly the union")
    with IMAGE.open() as f:
        imagery={r["facility_id"]:r for r in csv.DictReader(f) if r["district"]=="yeongjong"}
    rows=[];physical={};allowed={};field={};ids=[]
    for s in union:
        fid=g.mounts[s][0]; domain=list(range(s*d.GRID,(s+1)*d.GRID));entry=evidence["sites"][fid]
        status,observed=adjudicate(entry,domain,len(g.targets))
        physical[s]=status
        # Conditional modeling must still honor any independently ruled-out site/pose.
        approved=entry["allowed_poses"]
        if approved is not None:
            net.check(isinstance(approved,list) and all(type(i) is int for i in approved) and
                      len(approved)==len(set(approved)) and set(approved)<=set(domain),"Invalid pose restriction")
            cite(entry["checks"]["mount_and_permission"])
        allowed[s]=[] if status=="excluded" else (domain if approved is None else approved)
        ids.extend(domain)
        field.update(observed)
        im=imagery.get(fid,{})
        rows.append(dict(facility_id=fid,adjudication=status,prior_presence=im.get("imagery_presence","not_reviewed"),
            image_month=im.get("image_month",""),source_link=im.get("panorama_link",""),
            **{k:v["status"] for k,v in entry["checks"].items()}))
    matrix,work=net.visibility(g,ids)
    scene=net.independent(g);masks={}
    for j,i in enumerate(ids):
        hits=np.flatnonzero(scene.mask(g.poses[i]))
        net.check(np.array_equal(hits,matrix.indices[matrix.indptr[j]:matrix.indptr[j+1]]),"Independent mask mismatch")
        masks[i]=bits(hits)
    inp=(g,labels,groups,steps,routes)
    modeled={arm:solve(*inp,masks,[i for s in ss for i in allowed[s]]) for arm,ss in arms.items()}
    unknown=[g.mounts[s][0] for s in union if physical[s]=="unknown"]
    strict=None if unknown else {arm:solve(*inp,field,[i for s in ss for i in allowed[s]]) for arm,ss in arms.items()}
    out.mkdir(parents=True,exist_ok=False)
    csv_out(out/"evidence_audit.csv",rows)
    d.save(out/"result.json",dict(status="complete",lock_sha256=net.old.digest(root/"lock.json"),
        intake_sha256=net.old.digest(intake),prior_image_file_sha256=net.old.digest(IMAGE),surveyed_in_person=0,
        unique_union=len(union),overlap=2*BUDGET-len(union),survey_slots_per_arm=BUDGET,
        n_targets=len(g.targets),union_pose_masks_verified=len(ids),work=work,modeled=modeled,
        field_status="not_assessable" if unknown else "adjudicated",unknown_facilities=unknown,field=strict))


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    commands=ap.add_subparsers(required=True,dest="command")
    f=commands.add_parser("freeze");f.add_argument("root",type=Path)
    s=commands.add_parser("score");s.add_argument("root",type=Path);s.add_argument("out",type=Path)
    s.add_argument("--evidence",type=Path)
    a=ap.parse_args()
    if a.command=="freeze":
        freeze(a.root)
    else:
        score(a.root,a.out,a.evidence or a.root/"blind/intake.json")
