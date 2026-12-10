"""Run the frozen adaptive query comparison. No work without an explicit mode."""

import argparse
import csv
import gzip
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import numpy as np
from scipy.sparse import vstack

import trc_spatial_transfer as spatial
from src.methods import adaptive_pose_query as policy

cold, net = spatial.cold, spatial.net
save, check = cold.save, net.check
BASE = net.BASE
DOC = BASE / "TR-C/revision_01/ADAPTIVE_PROTOCOL.md"
DATA = BASE / "data/public/trc_adaptive_20261206"
NEW = {"guwol": "126.6970,37.4440,126.7115,37.4566",
       "yeonsu": "126.6720,37.4090,126.6865,37.4216",
       "wanjeong": "126.6655,37.5850,126.6800,37.5976"}
THRESHOLDS = (15, 20, 25)
ARMS = ("library", "geometry")
STEP, SEED, LIMIT = 32, 64, 512


def bbox(xml_bounds):
    return tuple(float(xml_bounds[k]) for k in ("minlon", "minlat", "maxlon", "maxlat"))


def as_box(s):
    return tuple(map(float, s.split(",")))


def acquire(out):
    out.mkdir(parents=True, exist_ok=False)
    with gzip.open(net.old.DATA / "map.osm.gz") as f:
        prior = [bbox(ET.parse(f).getroot().find("bounds").attrib), cold.BBOX]
    prior.extend(as_box(s) for s in spatial.WINDOWS.values())
    records = {}
    for name, s in NEW.items():
        a,b,c,d = as_box(s)
        check(all(c <= x or xx <= a or d <= y or yy <= b for x,y,xx,yy in prior),
              "Overlapping old/new window")
        prior.append((a,b,c,d))
        url = "https://api.openstreetmap.org/api/0.6/map?bbox=" + s
        with urlopen(Request(url, headers={"User-Agent": "RSU-placement-research/1.0"}), timeout=90) as f:
            data = f.read()
        check(bbox(ET.fromstring(data).find("bounds").attrib) == (a,b,c,d), "Wrong OSM bounds")
        path = out / (name + ".osm.gz")
        path.write_bytes(gzip.compress(data, mtime=0))
        records[name] = dict(url=url, bbox=s, sha256=net.old.digest(path))
    save(out / "sources.json", records)


def load_g(fold, rec, tmp):
    return spatial.loader(rec)(fold / "input.osm.gz", Path(tmp))


def jobfile(root, name, arm, floor, rep):
    return root / name / f"{arm}-{floor}-{rep}.json"


def work(root, name, arm, floor, rep):
    record = net.read(root / "manifest.json")
    check(record["status"] == "running" and [name, arm, floor, rep] in record["jobs"],
          "Unscheduled worker")
    fold = root / name
    out = jobfile(root, name, arm, floor, rep)
    check(not out.exists(), "Duplicate job")
    with tempfile.TemporaryDirectory() as tmp:
        start = perf_counter()
        g = load_g(fold, record["inputs"][name], tmp)
        session = net.VisibilitySession(g)
        prep = perf_counter() - start
        t = perf_counter()
        # Avoid charging the library for an unused fallback geometry order.
        src = (net.transfer(g, np.arange(len(g.xy)), net.read(root/"library.json"))
               if arm == "library" else [])
        fallback = policy.geometry_seed(g.xy, net.GRID, SEED) if len(src) < SEED else []
        seed, transferred = policy.initial_prefix(src, fallback, SEED)
        propose = perf_counter() - t
        order, trace = [], []
        matrix = incumbent = seen = None
        select = visibility = 0.
        segments = 0
        req = (floor*g.nc + 99)//100
        for q in range(STEP, LIMIT+1, STEP):
            t = perf_counter()
            batch = (seed[q-STEP:q] if q <= SEED else
                     policy.feedback_batch(g.xy, g.cost, net.GRID, g.targets, g.nr,
                                           seen, order, req, STEP))
            order.extend(batch)
            check(len(set(order)) == q and min(batch) >= 0 and max(batch) < len(g.poses),
                  "Non-unique or invalid query")
            ready = perf_counter()
            propose += ready-t
            block, stats = session.query(batch)
            matrix = block if matrix is None else vstack((matrix, block), format="csr")
            queried = perf_counter()
            visibility += queried-ready
            segments += stats["segments_checked"]
            ids, metrics = net.select(g, order, matrix, cold.K, True, floor/100)
            incumbent = cold.best(incumbent, dict(ids=ids, metrics=metrics))
            index = {p:i for i,p in enumerate(order)}
            rows = [index[p] for p in incumbent["ids"]]
            seen = np.asarray(matrix[rows].sum(axis=0)).ravel() > 0
            end = perf_counter()
            select += end-queried
            trace.append(dict(q=q, online_sec=end-start, prepare_sec=prep, propose_sec=propose,
                              visibility_sec=visibility, select_sec=select, xyz=len(session.los),
                              segments=segments, plan=incumbent))
    save(out, dict(window=name, arm=arm, crossing_floor=floor, repeat=rep,
                   transferred=transferred, seed_n=SEED, order=order, trace=trace))


def first(trace, target):
    return next((r for r in trace if r["plan"]["metrics"]["feasible"] and
                 r["plan"]["metrics"]["road_pct"] >= target), None)


def write_rows(path, rows):
    with path.open("x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def validate_report(root, state):
    curves, hits, pairs = [], [], []
    for name, rec in state["inputs"].items():
        if not state["maps"][name]["eligible"]:
            continue
        with tempfile.TemporaryDirectory() as tmp:
            g = load_g(root/name, rec, tmp)
        independent = net.independent(g)
        masks = {}
        for floor in (30, 60):
            by_arm = {}
            for arm in ARMS:
                signature = None
                for rep in range(2):
                    job = net.read(jobfile(root,name,arm,floor,rep))
                    trace, order = job["trace"], job["order"]
                    check(len(set(order)) == len(order) == LIMIT and
                          [r["q"] for r in trace] == list(range(STEP,LIMIT+1,STEP)),
                          "Broken query trace")
                    sig = (order, [r["plan"] for r in trace],
                           [(r["xyz"],r["segments"]) for r in trace])
                    check(signature is None or signature == sig, "Repeat mismatch")
                    signature = sig
                    key = dict(role="development" if name=="songdo" else "evaluation",
                               window=name, crossing_floor=floor, arm=arm, repeat=rep)
                    prev = None
                    for r in trace:
                        p = r["plan"]
                        check(set(p["ids"]) <= set(order[:r["q"]]), "Plan uses unqueried pose")
                        check(cold.best(prev,p) == p, "Incumbent fell")
                        prev = p
                        den = np.zeros(len(g.targets), dtype=int)
                        for i in p["ids"]:
                            if i not in masks:
                                masks[i] = independent.mask(g.poses[i])
                            den += masks[i]
                        met = net.evaluate(g,p["ids"],den,cold.K,1.35*cold.K,(floor*g.nc+99)//100)
                        check(met == p["metrics"], "Independent coverage/constraint mismatch")
                        stages = sum(r[t+"_sec"] for t in ("prepare","propose","visibility","select"))
                        check(0 <= stages <= r["online_sec"]+1e-6, "Invalid time ledger")
                        curves.append({**key, **{k:v for k,v in r.items() if k!="plan"}, **met})
                    for target in (0,*THRESHOLDS):
                        row = first(trace,target)
                        hits.append({**key,"road_threshold":target,"hit":row is not None,
                                     "first_q":row["q"] if row else None,
                                     "first_sec":row["online_sec"] if row else None})
                by_arm[arm] = trace
            for target in (0,*THRESHOLDS):
                left,right = [first(by_arm[arm],target) for arm in ARMS]
                l,r = (left["q"] if left else None),(right["q"] if right else None)
                status = ("neither" if l is None and r is None else "geometry_only" if l is None
                          else "library_only" if r is None else "tie" if l==r else
                          "library_first" if l<r else "geometry_first")
                pairs.append(dict(role=key["role"], window=name, crossing_floor=floor,
                                  road_threshold=target,library_q=l,geometry_q=r,outcome=status))
        state["maps"][name]["replayed_distinct_poses"] = len(masks)
    write_rows(root/"curves.csv",curves)
    write_rows(root/"first_hits.csv",hits)
    write_rows(root/"pairs.csv",pairs)
    state["validation"] = dict(status="passed", plans=len(curves), pairs=len(pairs))


def run(root, data):
    src = [Path(__file__).resolve(), Path(policy.__file__), DOC, *spatial.SRC]
    src = sorted(set(src))
    pins = {str(p.relative_to(BASE)):net.old.digest(p) for p in src}
    recs = net.read(data/"sources.json")
    check(set(recs)==set(NEW) and all(recs[k]["bbox"]==s for k,s in NEW.items()), "Window drift")
    recs = {"songdo":net.read(spatial.DATA/"sources.json")["songdo"], **recs}
    root.mkdir(parents=True,exist_ok=False)
    state = dict(status="preparing",started=net.now(),inputs=recs,code=pins,jobs=[],maps={})
    try:
        for p in src:
            dest = root/"source"/p.relative_to(BASE)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,dest)
        library, state["layouts"] = net.sources("union")
        save(root/"library.json",library)
        state["library_sha256"] = net.old.digest(root/"library.json")
        facilities = set()
        for name,rec in recs.items():
            fold = root/name
            fold.mkdir()
            shutil.copyfile((spatial.DATA if name=="songdo" else data)/(name+".osm.gz"),fold/"input.osm.gz")
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    g = load_g(fold,rec,tmp)
                if len(g.poses)<LIMIT:
                    raise ValueError("Unsupported window")
            except ValueError as e:
                if str(e) not in ("Empty service data","Unsupported window"):
                    raise
                state["maps"][name] = dict(eligible=False,reason=str(e))
                continue
            ids = {m[0] for m in g.mounts}
            check(ids.isdisjoint(facilities), "Repeated facility across windows")
            facilities.update(ids)
            state["maps"][name] = dict(eligible=True, sites=len(g.xy), poses=len(g.poses),
                                       road=g.nr,crossings=g.nc)
        check(state["maps"]["songdo"]["eligible"] and any(state["maps"][n]["eligible"] for n in NEW),
              "No usable development or evaluation map")
        # Development first, then balance arm order within each evaluation pair.
        rng = random.Random(61037)
        for group in (["songdo"], list(NEW)):
            combos = [(n,f) for n in group if state["maps"][n]["eligible"] for f in (30,60)]
            rng.shuffle(combos)
            for name,floor in combos:
                arms = list(ARMS)
                rng.shuffle(arms)
                for rep,seq in enumerate((arms,arms[::-1])):
                    state["jobs"].extend([name,arm,floor,rep] for arm in seq)
        state.update(status="running",completed=0,loads=[])
        save(root/"manifest.json",state)
        for name,arm,floor,rep in state["jobs"]:
            before = os.getloadavg()
            subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),str(root),
                            "--worker",name,arm,str(floor),str(rep)],check=True,
                           env={**os.environ,**{k:"1" for k in
                               ("OMP_NUM_THREADS","OPENBLAS_NUM_THREADS","MKL_NUM_THREADS")}})
            state["completed"] += 1
            state["loads"].append([before,os.getloadavg()])
            save(root/"manifest.json",state)
        check(pins == {str(p.relative_to(BASE)):net.old.digest(p) for p in src}
              and net.old.digest(root/"library.json")==state["library_sha256"], "Input or source drift")
        state["status"]="validating"
        save(root/"manifest.json",state)
        validate_report(root,state)
        state["status"]="complete"
    except BaseException as exc:
        state.update(status="failed",error=repr(exc))
        raise
    finally:
        state["finished"]=net.now()
        save(root/"manifest.json",state)


if __name__ == "__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path, nargs="?", default=BASE/"results/trc_adaptive_query_20261206")
    ap.add_argument("--data",type=Path,default=DATA)
    mode=ap.add_mutually_exclusive_group()
    mode.add_argument("--acquire",action="store_true")
    mode.add_argument("--execute",action="store_true")
    mode.add_argument("--worker",nargs=4,metavar=("MAP","ARM","FLOOR","REP"))
    a=ap.parse_args()
    if a.acquire:
        acquire(a.data)
    elif a.worker:
        name,arm,floor,rep=a.worker
        work(a.root,name,arm,int(floor),int(rep))
    elif a.execute:
        run(a.root.resolve(),a.data)
    else:
        print(f"Dry run: development Songdo; evaluation {', '.join(NEW)}; 2 arms x 2 floors "
              "x 2 repeats, 32 to 512 distinct queries in steps of 32. No files or queries.")
