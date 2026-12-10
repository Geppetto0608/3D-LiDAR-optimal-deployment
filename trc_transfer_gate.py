"""Learn source/local query routing on past windows and audit on disjoint roads."""
import argparse
from copy import copy
import gzip
from itertools import combinations
import json
from pathlib import Path
import tempfile
import xml.etree.ElementTree as ET

import numpy as np
from scipy.spatial import cKDTree

import trc_pair_roles as prev
from scripts.acquire_gate_windows import WINDOWS
from src.methods import transfer_gate as gate

old, net, cs, save, check = prev.old, prev.net, prev.cs, prev.save, prev.check
BASE, GRID = prev.BASE, prev.GRID
DOC = BASE / "TR-C/revision_01/TRUST_GATE_PROTOCOL.md"
PAIR = BASE / "TR-C/revision_01/pair_role_evidence"
DATA = BASE / "data/public/trc_gate_20261207"
ARMS = ("learned", "rule", "source", "local", "alternating")
QS = (16, 32, 64)


def domain(g, c, closed):
    legal = sorted(i for i, f in c["sites"].items() if not closed or f[:2] != c["blocked"])
    radial, angles = cs.opportunity(g.xy, legal, c["targets"], c["critical"])
    pairs = [p for p in combinations(legal, 2) if cs.permitted(g.xy, g.cost, *p)]
    def rank(p):
        i,j = p
        return (-(radial[i]&radial[j]&angles[p]).bit_count(), -(radial[i]|radial[j]).bit_count(),
                g.cost[i]+g.cost[j], p)
    pairs.sort(key=rank)
    sites = list(dict.fromkeys([s for pair in pairs for s in pair]+legal))
    orient = old.pose_priority(net.GRID)
    fill = [s*GRID+orient[(r+j)%GRID] for j in range(GRID) for r,s in enumerate(sites)]
    return legal, radial, angles, pairs, fill


def make_bins(g, c, layouts, book, domain_data, bins, probes):
    legal, radial, angles, pairs, fill = domain_data
    check(list(probes) == fill[:8], "Only the eight paid probe masks are allowed")
    transferred = []
    for l in layouts[c["topology"], "redundancy"]:
        for a,b in combinations(old.project(g, c, l, legal), 2):
            ids = tuple(sorted((a["pose"], b["pose"])))
            poles = tuple(p//GRID for p in ids)
            if not cs.permitted(g.xy,g.cost,*poles):
                continue
            src = book[l["source"]]
            lo,hi = sorted((a["source_pose"],b["source_pose"]))
            offset = 5*src["branches"].index("south")
            entry = src["pairs"][f"{lo}:{hi}"]["directional"]
            transferred.append((ids,l["source"],[lo,hi],.5*(a["station_error"]+b["station_error"]),
                                entry[offset:offset+5],src["denominator"][offset:offset+5]))
    poses = {s:[] for s in legal}
    for p in fill:
        poses[p//GRID].append(p)
    paid = {p//GRID:m for p,m in probes.items()}
    out = []
    for k, group in enumerate(bins):
        n = group.bit_count()
        def opportunity(s,t):
            return (radial[s]&radial[t]&angles[s,t]&group).bit_count()
        def exposure(s):
            return ((1+(paid[s]&group).bit_count())/(2+(radial[s]&group).bit_count())
                    if s in paid else .5)
        def common(ids):
            s,t = [p//GRID for p in ids]
            return dict(ids=list(ids), opportunity=opportunity(s,t)/n,
                        exposure=(exposure(s)+exposure(t))/2,
                        probed=((s in paid)+(t in paid))/2)
        source, local = [], []
        for ids,name,srcids,error,hits,totals in transferred:
            s,t = (p//GRID for p in ids)
            count = opportunity(s,t)
            if not count or not totals[k] or all(p in probes for p in ids):
                continue
            freq = hits[k]/totals[k]
            key = (-freq*count,-count,error,ids,name,srcids)
            source.append((key,dict(**common(ids),origin=name,srcids=srcids,error=error,freq=freq)))
        ranked = sorted(((s,t) for s,t in pairs if opportunity(s,t)), key=lambda pair: (
            -opportunity(*pair)*(exposure(pair[0])+exposure(pair[1]))/2,
            -opportunity(*pair),g.cost[pair[0]]+g.cost[pair[1]],pair))
        # Different headings remain legal offers even when the first one was a probe.
        for j in range(3):
            for s,t in ranked:
                ids = (poses[s][(j+k+1)%GRID],poses[t][(j+k+1)%GRID])
                if not all(p in probes for p in ids):
                    local.append(common(ids))
        uniq = {}
        for _,row in sorted(source,key=lambda item:item[0]):
            uniq.setdefault(tuple(row["ids"]),row)
        source = list(uniq.values())
        x = None
        if source and local:
            a,b = source[0],local[0]
            x = [a["error"],a["freq"],a["opportunity"],b["opportunity"],a["exposure"],b["exposure"],
                 a["probed"],b["probed"],abs(a["freq"]-a["exposure"])]
        out.append(dict(features=x,source=source,local=local))
    return out


def prepare(g,c,closed,layouts,book):
    d = domain(g,c,closed)
    local = copy(g)
    local.targets = c["targets"]
    local.near = cKDTree(local.targets[:,:2])
    groups = prev.target_bins(g,c)
    session = net.VisibilitySession(local)
    probes,work = old.mask_query(session,d[-1][:8])
    bins = make_bins(g,c,layouts,book,d,groups,probes)
    return local, session, d, groups, probes, work, bins


def get_cases(records, directory):
    for w,rec in sorted(records.items()):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                g = old.prior.spatial.loader(rec)(directory/(w+".osm.gz"),Path(tmp))
            except ValueError as exc:
                if str(exc) not in ("Empty service data","Unsupported window"):
                    raise
                yield w, None, []
                continue
        yield w,g,old.cases(g)


def train(layouts,book,inventory):
    samples = []
    nodes, facilities = set(), set()
    for directory, records in inventory:
        for w,g,cases in get_cases(records,directory):
            for c in cases:
                nodes.add(c["node"])
                facilities.update(g.mounts[i][0] for i in c["sites"])
                for closed in (False,True):
                    _,session,d,groups,probes,_,bins = prepare(g,c,closed,layouts,book)
                    ids = sorted({p for b in bins if b["features"] is not None
                                  for route in ("source","local") for p in b[route][0]["ids"]}-probes.keys())
                    masks = probes.copy()
                    if ids:
                        masks.update(old.mask_query(session,ids)[0])
                    for k,b in enumerate(bins):
                        if b["features"] is None:
                            continue
                        def fraction(route):
                            a,z = b[route][0]["ids"]
                            return (masks[a]&masks[z]&d[2][a//GRID,z//GRID]&groups[k]).bit_count()/groups[k].bit_count()
                        samples.append(dict(window=w,node=c["node"],closed=closed,bin=k,features=b["features"],
                            source_pair=b["source"][0]["ids"],local_pair=b["local"][0]["ids"],
                            label=fraction("source")-fraction("local")))
    return samples,nodes,facilities


def disjoint(test,inventory):
    rectangles = [old.prior.as_box(r["bbox"]) for _,records in inventory for r in records.values()]
    rectangles += [old.prior.as_box(s) for s in old.prior.spatial.WINDOWS.values()]
    rectangles.append(old.prior.cold.BBOX)
    with gzip.open(net.old.DATA/"map.osm.gz") as f:
        rectangles.append(old.prior.bbox(ET.parse(f).getroot().find("bounds").attrib))
    check({w:r["bbox"] for w,r in test.items()} == WINDOWS, "Unplanned test windows")
    for rec in test.values():
        a,b,c,d = rect = old.prior.as_box(rec["bbox"])
        check(all(c<=x or xx<=a or d<=y or yy<=b for x,y,xx,yy in rectangles),"Overlapping windows")
        rectangles.append(rect)


def execute(out):
    out.mkdir(parents=True,exist_ok=False)
    digest = net.old.digest
    files = [Path(__file__).resolve(), Path(gate.__file__), Path(prev.__file__), Path(old.__file__),
             Path(cs.__file__), Path(old.prior.__file__), BASE/"scripts/acquire_gate_windows.py",
             BASE/"src/methods/adaptive_pose_query.py", DOC, *old.prior.spatial.SRC]
    code = {str(p.relative_to(BASE)):digest(p) for p in files}
    state = dict(started=net.now(),code=code,status="training",test_counts={},shortlist_pins={})
    try:
        layouts,state["layout_pins"] = old.source_library()
        book_file = PAIR/"source_pair_roles.json.gz"
        state["book_hash"] = digest(book_file)
        check(state["book_hash"]==net.read(PAIR/"manifest.json")["pair_book_hash"],"Wrong pair book")
        with gzip.open(book_file) as f:
            book = json.load(f)["maps"]
        inventory = [(old.prior.DATA,net.read(prev.DEV)["inputs"]), (prev.DATA,net.read(PAIR/"manifest.json")["inputs"])]
        state["training_inputs"] = {w:v for _,r in inventory for w,v in r.items()}
        samples,nodes,facilities = train(layouts,book,inventory)
        model = gate.fit(samples)
        cv = []
        for w in sorted(model["window_counts"]):
            fold = gate.fit([s for s in samples if s["window"]!=w])
            rows = [s for s in samples if s["window"]==w]
            cv.append(dict(window=w,n=len(rows),
                mae=float(np.mean([abs(gate.predict(fold,s["features"])-s["label"]) for s in rows])),
                constant_mae=float(np.mean([abs(fold["intercept"]-s["label"]) for s in rows]))))
        save(out/"train.json",samples)
        save(out/"model.json",dict(model=model,held_window_diagnostic=cv,training_nodes=sorted(nodes)))
        state.update(model_hash=digest(out/"model.json"),training_hash=digest(out/"train.json"))
        test = net.read(DATA/"sources.json")
        disjoint(test,inventory)
        state["test_inputs"] = test
        jobs = []
        for w,g,cases in get_cases(test,DATA):
            state["test_counts"][w] = len(cases)
            for c in cases:
                check(c["node"] not in nodes,"Overlapping junction")
                nodes.add(c["node"])
                sites = {g.mounts[i][0] for i in c["sites"]}
                check(sites.isdisjoint(facilities),"Overlapping facility")
                facilities.update(sites)
                for closed in (False,True):
                    local,_,d,_,probes,work,bins = prepare(g,c,closed,layouts,book)
                    orders = {}
                    for arm in ARMS:
                        ids,hist = gate.shortlist(bins,list(probes),d[-1],model,arm,max(QS))
                        check(set(ids)<=set(d[-1]) and ids[:8]==list(probes),"Invalid online query order")
                        orders[arm] = dict(ids=ids,actions=hist)
                    name = f"{w}-{c['node']}-{int(closed)}.json"
                    save(out/name,dict(orders=orders,probes=list(probes),probe_masks={p:hex(v) for p,v in probes.items()},
                        probe_segments=work["segments_checked"],bins=[dict(features=b["features"],
                        prediction=None if b["features"] is None else gate.predict(model,b["features"]),
                        first_source=b["source"][:1],first_local=b["local"][:1]) for b in bins]))
                    state["shortlist_pins"][name] = digest(out/name)
                    jobs.append((w,local,c,closed,d,name))
        state["status"]="frozen_before_nonprobe_test_queries"
        save(out/"freeze.json",state)
        results = []
        mask_count = 0
        for w,g,c,closed,d,name in jobs:
            check(digest(out/name)==state["shortlist_pins"][name],"Changed shortlist")
            frozen = net.read(out/name)
            ids = d[-1]
            masks,_ = old.mask_query(net.VisibilitySession(g),ids)
            scene = net.independent(g)
            direct = {p:scene.mask(g.poses[p]) for p in ids}
            check(all(cs.bits(direct[p])==masks[p] for p in ids) and
                  all(masks[int(p)]==int(v,16) for p,v in frozen["probe_masks"].items()),"Mask replay failed")
            mask_count += len(ids)
            for arm in ("full",*ARMS):
                order = ids if arm=="full" else frozen["orders"][arm]["ids"]
                for q in ([len(ids)] if arm=="full" else QS):
                    prefix = order[:q]
                    sol = cs.solve(prefix,{p:masks[p] for p in prefix},g.cost,g.xy,GRID,cs.bits(c["critical"]),
                                   d[2],len(g.targets),True)
                    plan = sol["plan"]
                    if arm=="full":
                        full=plan
                    if plan:
                        check(full and plan["cost"]>=full["cost"]-1e-8,"Invalid full-domain comparison")
                        old.verify_plan(g,c,d[0],prefix,plan,True,scene,direct)
                    results.append(dict(window=w,node=c["node"],closed=int(closed),arm=arm,q=q,full_ok=bool(full),
                        feasible=bool(plan),cost=None if not plan else plan["cost"],
                        selected=[] if not plan else plan["ids"],road_samples=len(g.targets),
                        priority_samples=int(c["critical"].sum()),max_priority_at_road_floor=sol["max_priority_with_road_floor"],
                        feasible_plans=sol["feasible_plans"]))
        save(out/"results.json",results)
        check(all(digest(BASE/p)==h for p,h in code.items()) and digest(out/"model.json")==state["model_hash"],
              "Source or model changed")
        state.update(status="complete",rows=len(results),audited_pose_masks=mask_count,
                     verified_plans=sum(r["feasible"] for r in results),results_hash=digest(out/"results.json"))
    except BaseException as e:
        state.update(status="failed",error=repr(e))
        raise
    finally:
        state["finished"]=net.now()
        save(out/"manifest.json",state)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=BASE/"results/trc_transfer_gate_20261207")
    parser.add_argument("--execute",action="store_true")
    args=parser.parse_args()
    if args.execute:
        execute(args.output)
    else:
        print("Dry run: train on seven past windows; eight paid probes; five arms; four fixed new windows.")
