"""Spatial replication of the cold-transfer pilot; no target visibility in preflight."""
import argparse
from functools import partial
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile

import numpy as np

import trc_cold_transfer as cold
from scripts.acquire_spatial_windows import WINDOWS

net = cold.net
BASE = net.BASE
DATA = BASE / "data/public/trc_spatial_20261205"
DOC = BASE / "docs/research/TRC_SPATIAL_TRANSFER_PROTOCOL.md"
SRC = [Path(__file__), Path(cold.__file__), Path(net.__file__), Path(net.old.__file__),
       Path(cold.district.__file__), BASE/"trc_cheongna_reopt.py", BASE/"src/core/visibility.py",
       BASE/"src/environment.py", BASE/"scripts/acquire_spatial_windows.py", DOC]
ARMS = ("lib_union", "geometry", "random_0", "random_1", "random_2",
        "same_pole_0", "same_pole_1", "same_pole_2", "full_batch", "full_progressive")
REPS = 2


def loader(rec):
    return partial(cold.load_scene,expected_sha=rec["sha256"],bbox=tuple(map(float, rec["bbox"].split(","))))


def independent_traces(root, jobs, rec):
    with tempfile.TemporaryDirectory() as tmp:
        g = loader(rec)(root/"input.osm.gz", Path(tmp))
    scene = net.independent(g)
    masks = {}
    n = 0
    for arm,rep in jobs:
        r = net.read(root/f"{arm}-{rep}.json")
        order = r["order"]
        if arm.startswith("same_pole_"):
            ref = net.read(root/f"lib_union-{rep}.json")["order"]
            net.check(order == cold.permute_poses_at_sites(ref,int(arm[-1])), "Wrong matched control")
        if arm.startswith("full_"):
            net.check(set(order)==set(range(len(g.poses))), "Incomplete full control")
        first = None
        for t in r["trace"]:
            p = t["plan"]
            net.check(set(p["ids"]) <= set(order[:t["q"]]), "Out-of-prefix proposal")
            density = np.zeros(len(g.targets),dtype=np.int32)
            for i in p["ids"]:
                if i not in masks:
                    masks[i] = scene.mask(g.poses[i])
                density += masks[i]
            metrics = net.evaluate(g,p["ids"],density,cold.K,1.35*cold.K,int(np.ceil(.30*g.nc-1e-9)))
            net.check(metrics == p["metrics"],"Trace replay mismatch")
            if metrics["feasible"] and first is None:
                first = t["sec"]
            n += 1
        net.check(first == r["first_feasible_sec"] and r["trace"][-1]["plan"]==r["cold"],"Invalid final trace")
    return {"trace_plans":n, "unique_trace_poses":len(masks)}


def hashes():
    return {str(p.relative_to(BASE)):net.old.digest(p) for p in SRC}


def run(root):
    records = net.read(DATA/"sources.json")
    net.check(set(records)==set(WINDOWS),"Incomplete map archive")
    root.mkdir(parents=True, exist_ok=False)
    state = dict(status="preflight",started=net.now(),code=hashes(),inputs=records,maps={},jobs=[],
                 affinity=sorted(os.sched_getaffinity(0)),load_samples=[])
    try:
        for p in SRC:
            dest=root/"source"/p.relative_to(BASE)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,dest)
        lib,pins = net.sources("union")
        state["source_layouts"] = pins
        cold.save(root/"lib_union.json",lib)
        state["pack_sha256"] = net.old.digest(root/"lib_union.json")
        all_sites = set()
        for name,box in WINDOWS.items():
            rec = records[name]
            net.check(rec["bbox"] == box,"Changed boundary")
            fold=root/name
            fold.mkdir()
            raw=fold/"input.osm.gz"
            shutil.copyfile(DATA/(name+".osm.gz"),raw)
            shutil.copyfile(root/"lib_union.json",fold/"lib_union.json")
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    g=loader(rec)(raw, Path(tmp))
                except ValueError as e:
                    if str(e) not in {"Empty service data","Unsupported window"}:
                        raise
                    state["maps"][name]={"status":"unsupported","reason":str(e)}
                    continue
            ids={m[0] for m in g.mounts}
            net.check(not all_sites.intersection(ids),"Overlapping facilities")
            all_sites.update(ids)
            state["maps"][name]=dict(status="eligible",road=g.nr,crossings=g.nc,sites=len(g.xy),
                                     poses=len(g.poses),buildings=len(g.buildings),junctions=len(g.junctions))
            state["jobs"].extend((name,arm,r) for arm in ARMS for r in range(REPS))
        net.check(state["jobs"],"No supported windows")
        random.Random(98271).shuffle(state["jobs"])
        state["status"]="running"
        cold.save(root/"manifest.json",state)
        for name,arm,r in state["jobs"]:
            load=os.getloadavg()
            subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),str(root),
                            "--execute","--worker",name,arm,str(r)],check=True,
                env={**os.environ,"OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"1","MKL_NUM_THREADS":"1"})
            state["load_samples"].append([name,arm,r,load,os.getloadavg()])
            cold.save(root/"manifest.json",state)
        net.check(hashes()==state["code"],"Protocol or source changed during execution")
        state["status"]="validating"
        cold.save(root/"manifest.json",state)
        for name,info in state["maps"].items():
            if info["status"]=="unsupported":
                continue
            jobs=[(a,r) for s,a,r in state["jobs"] if s==name]
            fold=root/name
            info["validation"]=cold.validate(fold,jobs,scene_loader=loader(records[name]))
            info["validation"].update(independent_traces(fold,jobs,records[name]))
            info["artifacts"]={p.name:net.old.digest(p) for p in sorted(fold.iterdir()) if p.is_file()}
            info["status"]="validated"
        state["status"]="complete"
    except BaseException as e:
        state.update(status="failed",error=str(e))
        raise
    finally:
        state["finished"]=net.now()
        cold.save(root/"manifest.json",state)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path); ap.add_argument("--execute",action="store_true")
    ap.add_argument("--worker",nargs=3,metavar=("MAP","ARM","REP"))
    a=ap.parse_args()
    if a.worker:
        name,arm,rep=a.worker
        state=net.read(a.root/"manifest.json")
        if not a.execute or state["status"]!="running" or [name,arm,int(rep)] not in state["jobs"]:
            ap.error("Inactive worker")
        fold=a.root/name
        net.check(not (fold/f"{arm}-{rep}.json").exists(),"Duplicate worker")
        net.check(net.old.digest(fold/"lib_union.json")==state["pack_sha256"],"Changed library")
        cold.worker(fold,arm,int(rep),scene_loader=loader(state["inputs"][name]))
    elif a.execute:
        os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
        run(a.root)
    else:
        print(f"Dry run: {len(WINDOWS)} fixed maps x {len(ARMS)} arms x {REPS} repeats; no visibility or writes.")
