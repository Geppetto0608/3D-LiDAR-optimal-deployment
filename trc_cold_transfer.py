"""Cold-start transfer and same-map service revision on a fixed disjoint window."""
import argparse
import csv
import gzip
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from time import perf_counter

import numpy as np
from scipy.sparse import vstack

from trc_cheongna_reopt import filtered_map
import trc_district_study as district

net = district.net
save = district.save
DOC = net.BASE / "docs/research/TRC_COLD_TRANSFER_PROTOCOL.md"
BBOX = (126.5690, 37.4875, 126.5835, 37.5001)
MAP_SHA = "0261d918c5eca857d78944af3fba12d5a79da01d11a5b2e064c3003c7e5dd9ed"
ARMS = ("lib_union", "lib_redundancy", "geometry", "random_0", "random_1",
        "random_2", "full_progressive", "full_batch")
K = 32


def load_scene(raw, directory, *, expected_sha=MAP_SHA, bbox=BBOX):
    net.check(net.old.digest(raw) == expected_sha, "Changed map snapshot")
    with gzip.open(raw) as stream:
        bounds = ET.parse(stream).getroot().find("bounds").attrib
    net.check(tuple(float(bounds[k]) for k in ("minlon","minlat","maxlon","maxlat")) == bbox,
              "Different target window")
    derived = directory / "surface.gz"
    filtered_map(raw, derived, "at_grade")
    g = net.geometry(derived, net.old.digest(derived))
    net.check(len(g.poses) >= 256 and len(g.junctions) and len(g.buildings), "Unsupported window")
    return g


def best(a, b):
    def rank(plan):
        m = plan["metrics"]
        return (m["feasible"], min(m["critical_seen"],m["critical_required"]), m["road_seen"],
                -round(m["relative_cost"],9), -m["sensors"])
    return b if a is None or rank(b) > rank(a) else a


def permute_poses_at_sites(order, seed):
    rng = np.random.default_rng(seed)
    labels = {}
    result = []
    for i in order:
        site, pose = divmod(int(i), district.GRID)
        if site not in labels:
            labels[site] = rng.permutation(district.GRID)
        result.append(site * district.GRID + int(labels[site][pose]))
    return result


def worker(root, arm, repeat, *, scene_loader=load_scene):
    with tempfile.TemporaryDirectory() as temp:
        begin = perf_counter()
        g = scene_loader(root / "input.osm.gz", Path(temp))
        prepared = perf_counter()
        sites = np.arange(len(g.xy))
        n = len(g.poses)
        transferred = 0
        if arm.startswith(("lib_", "same_pole_")):
            pack = "lib_union" if arm.startswith("same_pole_") else arm
            library = net.read(root / (pack + ".json"))
            source = net.transfer(g, sites, library)
            transferred = min(256, len(source))
            order = (source[:256] if transferred == 256 else
                     list(dict.fromkeys([*source, *net.spread(sites)]))[:256])
            if arm.startswith("same_pole_"):
                order = permute_poses_at_sites(order, int(arm[-1]))
        elif arm.startswith("random_"):
            order = np.random.default_rng(int(arm[-1])).permutation(n)[:256]
        elif arm == "full_batch":
            order = range(n)
        else:
            order = net.spread(sites)[:256 if arm == "geometry" else n]
        order = list(map(int, order))
        assert len(set(order)) == len(order) == (n if arm.startswith("full_") else 256)
        proposed = perf_counter()
        limit = len(order)
        sizes = ([limit] if arm == "full_batch" else
                 [2**i for i in range(6, limit.bit_length()) if 2**i < limit] + [limit])
        session = net.VisibilitySession(g)
        previous, incumbent, first = 0, None, None
        blocks, trace = [], []
        query_sec = select_sec = 0.
        segments = 0
        for size in sizes:
            t = perf_counter()
            block, work = session.query(order[previous:size])
            blocks.append(block)
            matrix = block if len(blocks) == 1 else vstack(blocks,format="csr")
            ready = perf_counter()
            ids, metrics = net.select(g,order[:size],matrix,K,True,.30)
            incumbent = best(incumbent,dict(ids=ids,metrics=metrics))
            now = perf_counter()
            if first is None and incumbent["metrics"]["feasible"]:
                first = now - begin
            trace.append(dict(q=size,sec=now-begin,plan=incumbent))
            query_sec += ready-t
            select_sec += now-ready
            segments += work["segments_checked"]
            previous = size
        cold_sec = now-begin
        # No scene change: all arms retain their own masks and can reconsider the old plan.
        start = perf_counter()
        m = dict(incumbent["metrics"],critical_required=int(np.ceil(.60*g.nc-1e-9)))
        m["feasible"] = m["critical_seen"] >= m["critical_required"]
        retained = dict(ids=incumbent["ids"],metrics=m)
        ids, metrics = net.select(g,order,matrix,K,True,.60)
        revised = best(retained,dict(ids=ids,metrics=metrics))
        warm_sec = perf_counter()-start
    result = dict(arm=arm, repeat=repeat, q=limit, installed_domain=len(g.xy),
        road=g.nr, crossings=g.nc, facilities_queried=len({i//district.GRID for i in order}),
        xyz=len(session.los), segments=segments, transferred=transferred, order=order,
        preparation_sec=prepared-begin, proposal_sec=proposed-prepared, query_sec=query_sec,
        select_sec=select_sec, first_feasible_sec=first, cold_sec=cold_sec, trace=trace,
        cold=incumbent, warm=revised, warm_sec=warm_sec, old_plan_met_new_floor=m["feasible"],
        warm_extra_segments=0)
    save(root / f"{arm}-{repeat}.json",result)


def validate(root, jobs, *, scene_loader=load_scene):
    with tempfile.TemporaryDirectory() as tmp:
        g = scene_loader(root / "input.osm.gz", Path(tmp))
    scene = net.independent(g)
    masks, repeats, csv_rows = {}, {}, []
    for arm, repeat in jobs:
        row = net.read(root / f"{arm}-{repeat}.json")
        limit = row["q"]
        assert len(set(row["order"])) == limit
        for stage, ratio in (("cold", .30), ("warm", .60)):
            plan = row[stage]
            assert set(plan["ids"]) <= set(row["order"])
            density = np.zeros(len(g.targets), dtype=int)
            for i in plan["ids"]:
                if i not in masks:
                    masks[i] = scene.mask(g.poses[i])
                density += masks[i]
            verified = net.evaluate(g, plan["ids"], density, K, 1.35*K, int(np.ceil(ratio*g.nc-1e-9)))
            net.check(verified == plan["metrics"], "Independent selected-plan replay failed")
            key = (arm, stage)
            net.check(repeats.setdefault(key, plan) == plan, "Non-timing result changed across repeats")
            csv_rows.append(dict(arm=arm,repeat=repeat,stage=stage,q=limit,sites=row["facilities_queried"],
                segments=row["segments"] if stage=="cold" else row["warm_extra_segments"],
                sec=row["cold_sec"] if stage=="cold" else row["warm_sec"],
                first_feasible_sec=row["first_feasible_sec"] if stage=="cold" else None,**verified))
    with (root / "results.csv").open("x", newline="") as f:
        w = csv.DictWriter(f,fieldnames=csv_rows[0].keys()); w.writeheader(); w.writerows(csv_rows)
    return dict(jobs=len(jobs),final_plans=len(csv_rows),independent_pose_masks=len(masks))


def run(raw, root):
    net.check(net.old.digest(raw) == MAP_SHA, "Unexpected raw input")
    root.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(raw, root / "input.osm.gz")
    jobs = [(arm,rep) for arm in ARMS for rep in range(3)]
    random.Random(40731).shuffle(jobs)
    code = [Path(__file__), Path(net.__file__), net.BASE/"trc_cheongna_reopt.py", Path(district.__file__),
            Path(net.old.__file__), net.BASE/"src/core/visibility.py", net.BASE/"src/environment.py", DOC]
    snap = root/"source"; snap.mkdir()
    for f in code:
        shutil.copyfile(f,snap/f.name)
    state = dict(status="running",started=net.now(),jobs=jobs,map_sha256=MAP_SHA,
                 code={f.name:net.old.digest(f) for f in code})
    save(root/"manifest.json",state)
    try:
        # Materialize deployable source-only files offline. Workers do not read any result on the target.
        for profile in ("union","redundancy"):
            lib,pins = net.sources(profile)
            name = "lib_"+profile+".json"
            save(root/name,lib)
            state[name] = dict(sha256=net.old.digest(root/name),source_hashes=pins)
        save(root/"manifest.json",state)
        for arm,rep in jobs:
            subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),str(raw),str(root),
                            "--execute","--worker",arm,"--repeat",str(rep)],check=True,
                           env={**os.environ,"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
        state["validation"] = validate(root,jobs)
        state["outputs"] = {p.name:net.old.digest(p) for p in [root/f"{a}-{r}.json" for a,r in jobs]+[root/"results.csv"]}
        state["status"] = "complete"
    except Exception as e:
        state.update(status="failed",error=str(e))
        raise
    finally:
        state["finished"] = net.now()
        save(root/"manifest.json",state)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("raw",type=Path); ap.add_argument("root",type=Path)
    ap.add_argument("--execute",action="store_true")
    ap.add_argument("--worker",choices=ARMS); ap.add_argument("--repeat",type=int)
    a = ap.parse_args()
    if a.worker:
        if not a.execute or a.repeat not in range(3) or (a.root/f"{a.worker}-{a.repeat}.json").exists():
            ap.error("Worker needs --execute, a valid repeat and an unused job output")
        state = net.read(a.root/"manifest.json")
        net.check(state["status"]=="running" and [a.worker,a.repeat] in state["jobs"],"Inactive job")
        if a.worker.startswith("lib_"):
            name = a.worker+".json"
            net.check(net.old.digest(a.root/name)==state[name]["sha256"],"Changed source pack")
        worker(a.root,a.worker,a.repeat)
    elif a.execute:
        run(a.raw,a.root)
    else:
        print("Dry run:", BBOX, "8 arms x 3 repeats; cold 30%, revised 60%; no files or visibility.")
