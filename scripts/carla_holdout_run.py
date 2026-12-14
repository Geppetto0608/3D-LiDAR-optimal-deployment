"""Held-out test of the tile library: roads that were not used to choose any setting (protocol:
TR-C/revision_01/CARLA_HOLDOUT_PROTOCOL.md). Every step calls the existing tools; nothing is tuned here.

  prepare OUT                     held-out sites: six generated corridors and, per OSM extract in data/public
                                  (except the development map), the longest segment that carla_holdout_routes.py takes
  design OUT [NAME ...]           one road at a time: measure all candidate poses, measure only the library pool,
                                  solve both (greedy and tile-wise MILP), place the unmeasured library layout
  drive OUT GPU_UUID PORT NAME... three drives per road with the four layouts on the same traffic, scored by the detector
  summary OUT                     OUT/summary.json and a printed table

Run from the repository copy that was frozen for the test (OUT/code), with any Python 3 that has no special needs:
  python3 OUT/code/scripts/carla_holdout_run.py design OUT
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

ROOT = Path(__file__).resolve().parent.parent
N = Path("/mnt/hdd/hj_ws_results/trc_carla_network_20261211")
LIBRARY = N / "library2/library2_any.json"
CARLA_PY = "/mnt/hdd/hj_ws_results/carla_1_0/venv/bin/python3"
PCDET_PY = str(Path.home() / ".local/share/trc-pcdet-20261207/venv/bin/python")
VENV_PY = "/home/robotserver/hj_ws_main/.venv/bin/python"
MODEL = "/mnt/hdd/hj_ws_results/trc_carla_pointpillars_k10_20261210"
INVENTORY = "/home/robotserver/hj_ws_main/data/public/yeongjong_20261202/incheon_road_poi_20221031.zip"
MAPS = Path("/home/robotserver/hj_ws_main/data/public")
DEVELOPMENT_MAP = "yeongjong_20261202/map.osm.gz"
STRETCH, TARGET, DEFINITION, DRIVES, SEED, TICKS = "1", "0.99", "any", 3, 7101, "400"
SYNTHETIC = {  # values absent from the library sources (pole spacing 25 m, 2/4/6 lanes, setback 1.5 m) are marked *
    "h_sp30": ["--count", "2", "--gap", "250", "--lanes", "4", "--pole-spacing", "30"],                 # spacing*
    "h_sp35_x3": ["--count", "3", "--gap", "300", "--lanes", "4", "--pole-spacing", "35"],              # spacing*
    "h_sp50": ["--count", "2", "--gap", "250", "--lanes", "4", "--pole-spacing", "50"],                 # spacing*
    "h_lanes8": ["--count", "2", "--gap", "250", "--lanes", "8", "--pole-spacing", "25"],               # lanes*
    "h_l6_gap500_sp30": ["--count", "2", "--gap", "500", "--lanes", "6", "--pole-spacing", "30"],       # spacing*, long link
    "h_l2_x4_sp40_sb3": ["--count", "4", "--gap", "200", "--lanes", "2", "--pole-spacing", "40", "--pole-setback", "3"],
}
DIRECT, POOL = "designs_any_0.99.json", "designs_any_0.99_pool.json"
LAYOUTS = {"G": ("full", "G_greedy_all_candidates"), "D": ("full", "D_junction_tiles_then_repair"),
           "L1g": ("pool", "G_greedy_all_candidates"), "Ld": ("pool", "D_junction_tiles_then_repair")}


def run(cmd, log, env=None):
    start = time.monotonic()
    with open(log, "ab") as stream:
        stream.write((" ".join(map(str, cmd)) + "\n").encode())
        stream.flush()
        subprocess.run(list(map(str, cmd)), check=True, stdout=stream, stderr=subprocess.STDOUT, cwd=ROOT,
                       env=dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", **(env or {})))
    return time.monotonic() - start


def prepare(out):
    out.mkdir(parents=True, exist_ok=True)
    (out / "routes").mkdir(exist_ok=True)
    log, roads = out / "prepare.log", {}
    for name, extra in SYNTHETIC.items():
        try:
            run([CARLA_PY, "-I", "-B", "scripts/carla_generated_site.py", out, "corridor", "--name", name, *extra], log)
            roads[name] = dict(kind="generated", arguments=extra)
        except subprocess.CalledProcessError as error:
            roads[name] = dict(kind="generated", arguments=extra, dropped=f"site generation failed: {error}")
    for osm in sorted(MAPS.glob("*/*.osm.gz")):
        if str(osm).endswith(DEVELOPMENT_MAP):
            continue
        stem = osm.name[:-7] if osm.name != "map.osm.gz" else osm.parent.name
        listed = out / "routes" / f"{stem}.json"
        run([VENV_PY, "-B", "scripts/carla_holdout_routes.py", osm, "--inventory", INVENTORY, "--take", "1", "--out", listed], log)
        taken = [s for s in json.loads(listed.read_bytes())["segments"] if s["taken"]]
        if not taken:
            continue
        name, s = f"r_{stem}", taken[0]
        route = [*s["a_latlon"], *s["b_latlon"]]
        roads[name] = dict(kind="osm", osm=str(osm), route=route, length_m=s["length_m"], names=s["names"],
                           classes=s["classes"], lanes_tag=s["lanes_tag"], poles_in_band=s["poles_in_band"])
        try:
            run([VENV_PY, "-B", "scripts/extract_incheon_poles.py", INVENTORY, out / f"{name}.poles.csv",
                 "--route", *route, "--band", "60"], log)
            run([CARLA_PY, "-I", "-B", "scripts/carla_generated_site.py", out, "osm", "--name", name, "--osm", osm,
                 "--route", *route, "--poles", out / f"{name}.poles.csv"], log)
        except subprocess.CalledProcessError as error:
            roads[name]["dropped"] = f"site generation failed: {error}"
    (out / "roads.json").write_text(json.dumps(roads, indent=1, ensure_ascii=False) + "\n")
    for name, r in roads.items():
        print(name, {k: v for k, v in r.items() if k != "arguments"})


def design(out, names, port):
    roads = json.loads((out / "roads.json").read_bytes())
    for number, name in enumerate(names or [n for n, r in roads.items() if "dropped" not in r]):
        log, row = out / f"{name}.log", {}
        site, full, pool = out / f"{name}.site.json", out / f"{name}_full_cov", out / f"{name}_pool_cov"
        base = port + 40 * number
        try:
            row["load_average_start"] = os.getloadavg()[0]
            row["measure_full_command_s"] = run([CARLA_PY, "-I", "-B", "scripts/carla_network_coverage.py", "measure",
                                                 site, full, "--port", base], log)
            row["measure_pool_command_s"] = run([CARLA_PY, "-I", "-B", "scripts/carla_network_coverage.py", "measure",
                                                 site, pool, "--port", base + 10, "--library", LIBRARY, "--stretch", STRETCH], log)
            for folder, tag in ((full, ""), (pool, "_pool")):
                run([VENV_PY, "-B", "scripts/carla_network_coverage.py", "solve", folder, "--target", TARGET,
                     "--definition", DEFINITION, "--joint-limit", "0", *(["--tag", tag] if tag else [])], log)
            # The unmeasured library layout (L0) is recorded here; its 1 s joint optimisation is not used.
            run([VENV_PY, "-B", "scripts/carla_tile_library.py", "place", LIBRARY, pool, out / f"{name}_placed.json",
                 "--stretch", STRETCH, "--limit", "1", "--finetune-limit", "0"], log)
            row["done"] = True
        except Exception as error:
            row["failed"] = repr(error)
        (out / f"{name}_design_status.json").write_text(json.dumps(row, indent=1) + "\n")
        print(name, row, flush=True)


def layouts(out, name):
    """The four layouts of a road, or None when one of them does not reach the target in every tile."""
    found = {}
    for key, (folder, design_name) in LAYOUTS.items():
        path = out / f"{name}_{folder}_cov" / (DIRECT if folder == "full" else POOL)
        if not path.exists():
            return None
        d = json.loads(path.read_bytes())["designs"].get(design_name, {})
        if "ids" not in d or d.get("tiles_below_target"):
            return None
        found[key] = d
    return found


def drive(out, gpu, port, names):
    for number, name in enumerate(names):
        log, row = out / f"{name}.log", {}
        try:
            found = layouts(out, name)
            if found is None:
                row["excluded"] = "a layout is missing or below the coverage target"
            else:
                designs = out / f"{name}_designs.json"
                designs.write_text(json.dumps(dict(designs={k: dict(ids=d["ids"]) for k, d in found.items()}), indent=1))
                for d in range(DRIVES):
                    folder = out / f"{name}_drive{d}"
                    run([CARLA_PY, "-I", "-B", "scripts/carla_network_detection.py", "capture", out / f"{name}_pool_cov",
                         designs, folder, "--port", port + 40 * number + d, "--ticks", TICKS, "--seed", SEED + d], log)
                    run([PCDET_PY, "-I", "-B", "scripts/carla_network_detection.py", "evaluate", folder, MODEL], log,
                        env=dict(CUDA_VISIBLE_DEVICES=gpu))
                row["done"] = True
        except Exception as error:
            row["failed"] = repr(error)
        (out / f"{name}_drive_status.json").write_text(json.dumps(row, indent=1) + "\n")
        print(name, row, flush=True)


def tilewise(result):
    """Design D of a solve result with its whole solve time (junction tiles alone + repair)."""
    d = dict(result["designs"]["D_junction_tiles_then_repair"])
    if "seconds" in d:
        d["seconds"] += sum(s for n, s in result["own_tile_seconds"].items() if n.startswith("junction"))
    return d


def summary(out):
    roads, table = json.loads((out / "roads.json").read_bytes()), {}
    for name, road in roads.items():
        row = dict(kind=road["kind"], dropped=road.get("dropped"))
        status = out / f"{name}_design_status.json"
        if status.exists():
            row["design_status"] = json.loads(status.read_bytes())
        full, pool = out / f"{name}_full_cov", out / f"{name}_pool_cov"
        if (full / DIRECT).exists() and (pool / POOL).exists():
            a, b = (json.loads((f / "measure.json").read_bytes())["timing"] for f in (full, pool))
            direct, inside = json.loads((full / DIRECT).read_bytes()), json.loads((pool / POOL).read_bytes())
            row.update(candidates=a["poses"], pool=b["poses_measured"], cells=direct["cells"],
                       full_measure_s=a["measure_all_poses_s"], pool_measure_s=b["measure_pool_poses_s"] + b["pool_s"],
                       generate_world_s=dict(full=a["generate_world_s"], pool=b["generate_world_s"]),
                       reachable={n: t["reachable_share"] for n, t in direct["tiles"].items()},
                       reachable_in_pool={n: t["reachable_share"] for n, t in inside["tiles"].items()}, designs={})
            for key, d, measure in (("G", direct["designs"]["G_greedy_all_candidates"], row["full_measure_s"]),
                                    ("D", tilewise(direct), row["full_measure_s"]),
                                    ("L1g", inside["designs"]["G_greedy_all_candidates"], row["pool_measure_s"]),
                                    ("Ld", tilewise(inside), row["pool_measure_s"])):
                ok = "ids" in d and not d.get("tiles_below_target")
                row["designs"][key] = dict(reaches_target=ok, sensors=d.get("sensors"), solve_s=d.get("seconds"),
                                           measure_plus_solve_s=(measure + d["seconds"]) if ok else None,
                                           gap=d.get("gap"), below_target=d.get("tiles_below_target"), drives=[])
            placed = out / f"{name}_placed.json"
            if placed.exists():
                l0 = json.loads(placed.read_bytes())["designs"]["L0_library_best_fit"]
                row["L0_best_fit"] = dict(sensors=l0["sensors"], below_target=l0["tiles_below_target"],
                                          lowest_tile=min(l0["tiles"].values()))
            for folder in sorted(out.glob(f"{name}_drive*/detection.json")):
                for key, r in json.loads(folder.read_bytes())["designs"].items():
                    row["designs"][key]["drives"].append(dict(
                        junction=r["recall"].get("junction"), link=r["recall"].get("link"),
                        ap50_junction=r["ap50"].get("junction"), ap50_link=r["ap50"].get("link"),
                        crossings=[r["crossings_without_miss"], r["boundary_crossings"]],
                        longest_miss_max_s=r["longest_miss_s"]["max"], false_positives=r["false_positives"],
                        vehicle_frames=r["vehicle_frames"]))
        table[name] = row
    compared = [r for r in table.values() if "designs" in r and all(d["reaches_target"] for d in r["designs"].values())]
    total = dict(roads=len(table), roads_compared=len(compared),
                 candidates=sum(r["candidates"] for r in compared), pool=sum(r["pool"] for r in compared),
                 full_measure_s=sum(r["full_measure_s"] for r in compared),
                 pool_measure_s=sum(r["pool_measure_s"] for r in compared),
                 designs={k: dict(sensors=sum(r["designs"][k]["sensors"] for r in compared),
                                  solve_s=sum(r["designs"][k]["solve_s"] for r in compared),
                                  measure_plus_solve_s=sum(r["designs"][k]["measure_plus_solve_s"] for r in compared))
                          for k in LAYOUTS})
    digest = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT / "scripts").glob("carla_*.py"))}
    (out / "summary.json").write_text(json.dumps(dict(roads=table, total=total, library=str(LIBRARY),
                                                      library_sha256=hashlib.sha256(LIBRARY.read_bytes()).hexdigest(),
                                                      scripts_sha256=digest), indent=1, ensure_ascii=False) + "\n")
    for name, row in table.items():
        if "designs" not in row:
            print(name, "no result:", row.get("dropped") or row.get("design_status"))
            continue
        print(f"{name}: candidates {row['candidates']} pool {row['pool']} | measure {row['full_measure_s']:.1f}s -> {row['pool_measure_s']:.1f}s"
              f" | least reachable tile {min(row['reachable'].values()):.3f} (pool {min(row['reachable_in_pool'].values()):.3f})"
              f" | L0 {row.get('L0_best_fit')}")
        for key, d in row["designs"].items():
            print(f"   {key:4s} ok {d['reaches_target']} sensors {d['sensors']} solve {d['solve_s'] and round(d['solve_s'], 1)} "
                  f"total {d['measure_plus_solve_s'] and round(d['measure_plus_solve_s'], 1)} gap {d['gap']}",
                  [(round(x['junction'], 3), round(x['link'], 3), x['crossings'], round(x['longest_miss_max_s'], 1)) for x in d['drives']])
    print("TOTAL", {k: (round(v, 1) if isinstance(v, float) else v) for k, v in total.items() if k != "designs"})
    for key, d in total["designs"].items():
        print(f"   {key:4s}", {k: (round(v, 1) if isinstance(v, float) else v) for k, v in d.items()})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("prepare", "design", "drive", "summary"))
    parser.add_argument("out", type=Path)
    parser.add_argument("rest", nargs="*")
    parser.add_argument("--port", type=int, default=7000, help="design: first server port")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.out)
    elif args.command == "design":
        design(args.out, args.rest, args.port)
    elif args.command == "drive":
        drive(args.out, args.rest[0], int(args.rest[1]), args.rest[2:])
    else:
        summary(args.out)
