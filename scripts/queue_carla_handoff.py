"""One-shot dependency on the completed G1 cost run. Does not start CARLA."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
FILES=("carla_handoff.py","carla_g1_select.py","carla_pointpillars_train.py","queue_carla_handoff.py")


def run(root,out):
    if out==root or root in out.parents:
        raise ValueError("Use a separate output root")
    out.mkdir(exist_ok=False)
    status={"stage":"freeze","g1":str(root),"pid":os.getpid()}
    def update(stage):
        status["stage"]=stage
        tmp=out/"state.tmp"
        tmp.write_text(json.dumps(status,indent=2)+"\n")
        tmp.replace(out/"state.json")
    def sha(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()
    try:
        update("freeze")
        src=out/"source"
        src.mkdir()
        for n in FILES:
            shutil.copy2(HERE/n,src/n)
        status["source_sha256"]={n:sha(src/n) for n in FILES}
        pins={n:sha(root/n) for n in ("spec.json","domain.json","roi.json")}
        status["input_sha256"]=pins
        cmd=[sys.executable,"-I","-B",str(src/"carla_handoff.py"),str(root),str(out/"results")]
        design=subprocess.check_output(cmd)
        (out/"frozen_plan.json").write_bytes(design)
        status["plan_sha256"]=sha(out/"frozen_plan.json")
        update("waiting_for_g1")
        while True:
            state=json.loads((root/"manifest.json").read_bytes())
            if state["status"]!="running":
                break
            if not Path(f'/proc/{int(state["pid"])}/cmdline').exists():
                raise RuntimeError("G1 supervisor no longer present")
            time.sleep(120)
        if state["status"]!="complete" or state.get("decision")!="budget_condition_met_G2_not_run":
            update("blocked_by_g1")
            return
        if any(sha(root/n)!=h for n,h in pins.items()) or subprocess.check_output(cmd)!=design:
            raise ValueError("Inputs or prespecified geometry pairs changed")
        update("scoring_and_fitting")
        with (out/"worker.log").open("xb") as log:
            subprocess.run(cmd+["--execute"],check=True,stdout=log,stderr=subprocess.STDOUT)
        status["fit"]=json.loads((out/"results/layout_learning.json").read_bytes())["status"]
        update("complete")
    except BaseException as exc:
        status["error"]=repr(exc)
        update("failed")
        raise


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("g1",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--execute",action="store_true")
    args=p.parse_args()
    if args.execute:
        run(args.g1.resolve(),args.output.resolve())
    else:
        print("No job submitted. Use the detector interpreter with one visible GPU and --execute.")
