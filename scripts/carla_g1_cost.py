"""G1 only. Real Town10HD cost measurement; dry-run unless --execute is supplied."""
import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
DATA=Path("/mnt/hdd/hj_ws_results")
ENV=Path.home()/".local/share/trc-pcdet-20261207"
FILES=("carla_g1_cost.py","carla_g1_capture.py","carla_g1_select.py","carla_detector_session.sh",
       "carla_replay_gate.py","carla_g0_probe.py","carla_pointpillars_train.py","carla_detector_collect.py")
SPEC=dict(town="Town10HD_Opt",junction=189,batch=32,frames=200,drives=[[5101,40],[5102,50],[5103,60]],
          order_seed=18932,k=2,gate_seconds=1800,model=str(DATA/"trc_carla_pointpillars_20261207_r1"),
          weights_sha256="6ea82cd6176cc8fa42f80379daa9e8c9de516cecd67b73f5745e3d8d12ab59bb",
          model_config_sha256="774ad16d9f3e75df5b58f4b68da61abdf6be0019325546b85ee72babf7fb33f4",
          geometry="55m pole domain; oriented junction bounding rectangle plus 40m strips of entry and exit driving lanes",
          capture="sequential fresh loopback servers; 32 LiDARs/pass, last batch may be smaller",
          decision="sum real record, domain/ROI, full captures and full K2 greedy subprocess wall; exclude calibration",
          detector="single frozen GPU; batch 4 frames, square training input, score centers in road ROI",
          result_scope="development cost only; no G2 and no evaluation towns")
GPU="GPU-1cbcfe33-e795-a4b4-8efd-ae39839bc538"


def read(p):
    return json.loads(p.read_bytes())


def save(p,obj):
    temp=p.with_suffix(".tmp")
    temp.write_text(json.dumps(obj,indent=2,allow_nan=False)+"\n")
    temp.replace(p)


def order(poses):
    ids=list(range(len(poses)))
    random.Random(SPEC["order_seed"]).shuffle(ids)
    head=[]
    for i in ids:
        if all(math.dist(poses[i]["pose"][:2],poses[j]["pose"][:2])>=4. for j in head):
            head.append(i)
        if len(head)==4:
            break
    if len(head)!=4:
        raise ValueError("No four separated calibration sites")
    return head+[i for i in ids if i not in head]


def roi(root,domain):
    from shapely import Polygon, union_all
    poly=union_all([Polygon(p).buffer(0) for p in domain["polygons"]])
    if not poly.is_valid or poly.is_empty:
        raise ValueError("Invalid junction ROI")
    pieces=[poly] if poly.geom_type=="Polygon" else list(poly.geoms)
    save(root/"roi.json",[dict(outer=list(p.exterior.coords), holes=[list(h.coords) for h in p.interiors]) for p in pieces])


def run(root):
    gate=read(DATA/"trc_carla_replay_gate_20261207_r1/result.json")
    if gate["status"]!="passed" or min(gate["equal_frames"][k] for k in ("traffic","fleet","voxel","live_single","live_batch"))!=200:
        raise ValueError("Missing verified replay gate")
    reserve=200*1024**3
    if shutil.disk_usage(root.parent).free < reserve+1_600_000_000_000:
        raise ValueError("Insufficient space for conservative full-study allocation")
    root.mkdir(exist_ok=False)
    (root/"jobs").mkdir()
    src=root/"source"
    src.mkdir()
    for n in FILES:
        shutil.copy2(HERE/n,src/n)
    save(root/"spec.json",dict(**SPEC,script_sha256={n:hashlib.sha256((src/n).read_bytes()).hexdigest() for n in FILES}))
    state=dict(status="running",started_unix=time.time(),pid=os.getpid(),stage="preflight",timing={},
               completed_full_pose_drives=0,decision=None)
    def publish():
        save(root/"manifest.json",state)
        print(time.strftime("%FT%T%z"),state["status"],state["stage"],state["completed_full_pose_drives"],flush=True)
    def session(name,job):
        if shutil.disk_usage(root).free<reserve+32*200*130000*16:
            raise ValueError("Disk reserve reached")
        folder=root/"jobs"/name
        folder.mkdir()
        save(folder/"job.json",job)
        state["stage"]=name
        publish()
        start=time.monotonic()
        with (folder/"client.log").open("x") as f:
            subprocess.run(["bash",str(src/"carla_detector_session.sh"),str(folder/"receipt.json"),"g1"],
                           stdout=f,stderr=subprocess.STDOUT,check=True)
        seconds=time.monotonic()-start
        receipt=read(folder/"receipt.json")
        if receipt["status"]!="complete":
            raise ValueError("Incomplete capture")
        state["timing"][name]=seconds
        if name.startswith("d") and job["kind"]=="capture":
            state["completed_full_pose_drives"]+=len(receipt["ids"])
        publish()
    def select(mode):
        state["stage"]=mode
        publish()
        start=time.monotonic()
        with (root/f"{mode}.log").open("x") as f:
            subprocess.run([str(ENV/"venv/bin/python"),"-I","-B","-u",str(src/"carla_g1_select.py"),str(root),mode],
                           env=dict(os.environ,CUDA_VISIBLE_DEVICES=GPU,OMP_NUM_THREADS="1",OPENBLAS_NUM_THREADS="1",MKL_NUM_THREADS="1"),
                           stdout=f,stderr=subprocess.STDOUT,check=True)
        state["timing"][mode]=time.monotonic()-start
        publish()
    try:
        for d,(seed,count) in enumerate(SPEC["drives"]):
            session(f"record{d}",dict(kind="record",drive=d,seed=seed,vehicles=count))
            if d==0:
                t=time.monotonic()
                geo=read(root/"domain.json")
                ids=order(geo["poses"])
                roi(root,geo)
                state["timing"]["prepare"]=time.monotonic()-t
                state.update(domain_size=len(ids),full_pose_drives=len(ids)*len(SPEC["drives"]))
                for n in [1,4]:
                    session(f"cal{n}",dict(kind="capture",drive=0,ids=ids[:n]))
                select("pilot")
            for b,start in enumerate(range(0,len(ids),SPEC["batch"])):
                session(f"d{d}b{b}",dict(kind="capture",drive=d,ids=ids[start:start+SPEC["batch"]]))
        select("full")
        times=state["timing"]
        elapsed=sum(v for k,v in times.items() if k not in ("cal1","cal4","pilot"))
        state.update(status="complete",full_total_seconds=elapsed,
                     decision="H3_only" if elapsed<1800 else "budget_condition_met_G2_not_run",
                     stage="finished")
    except BaseException as exc:
        state.update(status="failed",error=repr(exc))
        raise
    finally:
        publish()


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--execute",action="store_true")
    a=p.parse_args()
    if a.execute:
        with (Path.home()/".cache/carla-trc-g1.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            run(a.output.resolve())
    else:
        print(json.dumps(SPEC,indent=2))
