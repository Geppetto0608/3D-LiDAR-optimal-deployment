"""Library transfer onto corridors that differ from the library's sources: one full pass per target.

For every target: build the road-only site, measure all candidate poses, design by direct optimisation
(A junction tiles alone, D with repair, G greedy), place the tile library (L0 plain, L1 neighbour-aware,
L2 fine-tuned), record one drive with every design's sensors, and score detection.

  .venv/bin/python scripts/carla_network_sweep.py LIBRARY.json OUT_DIR --gpu <uuid> [--targets lanes6 poles40 ...]
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
CARLA_PY = "/mnt/hdd/hj_ws_results/carla_1_0/venv/bin/python3"
PCDET_PY = str(Path.home() / ".local/share/trc-pcdet-20261207/venv/bin/python")
MODEL = "/mnt/hdd/hj_ws_results/trc_carla_pointpillars_k10_20261210"
TARGETS = {  # the library sources are four-lane roads with poles every 25 m
    "lanes6": ["--count", "2", "--gap", "250", "--lanes", "6"],
    "lanes2": ["--count", "2", "--gap", "250", "--lanes", "2"],
    "poles40": ["--count", "2", "--gap", "250", "--lanes", "4", "--pole-spacing", "40"],
    "gap150": ["--count", "2", "--gap", "150", "--lanes", "4"],
    "three320": ["--count", "3", "--gap", "320", "--lanes", "4"],
    "four250": ["--count", "4", "--gap", "250", "--lanes", "4"],
    "five250": ["--count", "5", "--gap", "250", "--lanes", "4"],
}


def run(cmd, log, env=None):
    with open(log, "ab") as stream:
        subprocess.run(cmd, check=True, stdout=stream, stderr=subprocess.STDOUT, cwd=ROOT,
                       env=dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", **(env or {})))


def one(name, library, out, gpu, port, joint_limit=0, seeds=(7101,)):
    log = out / f"{name}.log"
    meta = json.loads(library.read_bytes())
    definition, target = meta["definition"], str(meta["target"])
    run([CARLA_PY, "-I", "-B", "scripts/carla_generated_site.py", str(out), "corridor", "--name", name, *TARGETS[name]], log)
    cov = out / f"{name}_cov"
    run([CARLA_PY, "-I", "-B", "scripts/carla_network_coverage.py", "measure", str(out / f"{name}.site.json"), str(cov),
         "--port", str(port)], log)
    run([sys.executable, "-B", "scripts/carla_network_coverage.py", "solve", str(cov), "--definition", definition,
         "--target", target, "--joint-limit", str(joint_limit)], log)
    placed = out / f"{name}_placed.json"
    run([sys.executable, "-B", "scripts/carla_tile_library.py", "place", str(library), str(cov), str(placed)], log)
    direct = json.loads((cov / f"designs_{definition}_{target}.json").read_bytes())
    lib = json.loads(placed.read_bytes())
    designs = {k: v for k, v in {**direct["designs"], **lib["designs"]}.items()
               if "ids" in v and not k.startswith("B_")}
    (out / f"{name}_designs.json").write_text(json.dumps(dict(designs={k: dict(ids=v["ids"]) for k, v in designs.items()}), indent=1))
    detections = []
    for number, seed in enumerate(seeds):
        drive = out / f"{name}_drive{number}"
        run([CARLA_PY, "-I", "-B", "scripts/carla_network_detection.py", "capture", str(cov), str(out / f"{name}_designs.json"),
             str(drive), "--port", str(port + 10 + number), "--ticks", "400", "--seed", str(seed)], log)
        run([PCDET_PY, "-I", "-B", "scripts/carla_network_detection.py", "evaluate", str(drive), MODEL], log,
            env=dict(CUDA_VISIBLE_DEVICES=gpu))
        detections.append(json.loads((drive / "detection.json").read_bytes())["designs"])
    measure = json.loads((cov / "measure.json").read_bytes())
    rows = {}
    for key, d in {**direct["designs"], **lib["designs"]}.items():
        if key.startswith("B_"):
            continue
        row = dict(sensors=d.get("sensors"), below_target=d.get("tiles_below_target"),
                   measured_poses=d.get("measured_poses", len(measure["poses"])),
                   infeasible=any(k.startswith("infeasible") for k in d),
                   seconds=d.get("seconds"), gap=d.get("gap"), drives=[])
        for detection in detections:
            if key in detection:
                r = detection[key]
                row["drives"].append(dict(recall_junction=r["recall"].get("junction"), recall_link=r["recall"].get("link"),
                                          vehicle_frames=r["vehicle_frames"], false_positives=r["false_positives"],
                                          crossings=[r["crossings_without_miss"], r["boundary_crossings"]]))
        rows[key] = row
    return dict(args=TARGETS[name], candidate_poses=len(measure["poses"]), measure_seconds=measure["timing"]["measure_all_poses_s"],
                transfer_failures=lib["designs"]["L0_library_plain"].get("transfer_failures"), designs=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("library", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--gpu", required=True)
    parser.add_argument("--targets", nargs="+", default=list(TARGETS))
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--joint-limit", type=int, default=0, help="seconds for the joint optimisation; 0 skips it")
    parser.add_argument("--seeds", type=int, nargs="+", default=[7101], help="one recorded drive per seed")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for number, target in enumerate(args.targets):
        try:
            summary[target] = one(target, args.library.resolve(), args.out.resolve(), args.gpu, args.port + 40 * number,
                                  args.joint_limit, args.seeds)
        except Exception as error:  # keep going: one failed target must not hide the others
            summary[target] = dict(failed=repr(error))
        (args.out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
