"""Freeze a K<=10 design now; wait for both existing development jobs before inference."""
import argparse
import os
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0,str(Path(__file__).resolve().parent))
from carla_library_k10 import LIBRARY, PINS, design, read, sha, write
from carla_pointpillars_train import save


def run(root,prior,out):
    for parent in (root,prior,LIBRARY):
        if out==parent or parent in out.parents:
            raise ValueError("Refusing to write inside an input study")
    out.mkdir(exist_ok=False)
    state=dict(stage="freezing",pid=os.getpid(),g1=str(root),handoff=str(prior))
    try:
        src=out/"source"
        src.mkdir()
        for name in ("carla_library_k10.py","queue_carla_library_k10.py","carla_handoff.py",
                     "carla_g1_select.py","carla_pointpillars_train.py"):
            shutil.copy2(Path(__file__).resolve().parent/name,src/name)
        shutil.copy2(PINS,src/"pin_manifest.json")
        state["code_sha256"]={p.name:sha(p) for p in src.iterdir()}
        plan=design(root,src/"pin_manifest.json",LIBRARY)
        write(out/"plan.json",plan)
        state.update(stage="waiting_for_prior_handoff",plan_sha256=sha(out/"plan.json"))
        save(out/"state.json",state)
        while True:
            h=read(prior/"state.json")
            if Path(h["g1"]).resolve()!=root:
                raise ValueError("Not the same parent study")
            if h["stage"]=="complete":
                break
            if h["stage"] in ("failed","blocked_by_g1") or read(root/"manifest.json")["status"]=="failed":
                state.update(stage="blocked_by_dependency")
                return
            if not Path(f'/proc/{int(h["pid"])}/cmdline').exists():
                raise RuntimeError("Prior supervisor missing")
            time.sleep(120)
        if sha(out/"plan.json")!=state["plan_sha256"] or any(sha(src/k)!=v for k,v in state["code_sha256"].items()):
            raise ValueError("Frozen inputs changed")
        state.update(stage="library_continuity_audit")
        save(out/"state.json",state)
        # Execute the frozen evaluator, not files that may have changed while queued.
        import subprocess
        subprocess.run([sys.executable,"-I","-B",str(src/"carla_library_k10.py"),str(root),
                        "--frozen-plan",str(out/"plan.json"),"--results",str(out/"results")],check=True)
        state.update(stage="complete")
    except BaseException as exc:
        state.update(stage="failed",error=repr(exc))
        raise
    finally:
        save(out/"state.json",state)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("g1",type=Path)
    p.add_argument("prior_handoff",type=Path)
    p.add_argument("output",type=Path)
    p.add_argument("--execute",action="store_true")
    a=p.parse_args()
    if a.execute:
        run(a.g1.resolve(),a.prior_handoff.resolve(),a.output.resolve())
    else:
        print("No run. --execute freezes the plan and waits; no new simulator traffic.")
