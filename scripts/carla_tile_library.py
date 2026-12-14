"""Tile library: optimum layouts of source tiles, reused on a new multi-tile road.

build:  for each measured source site, the fewest-sensor layout that reaches the coverage target in a
        junction tile (single-junction site) or a link tile (corridor site) is stored relative to the tile.
        Several sources of each kind may be given (cross and T junctions, different lane counts).
place:  on a target site
        L0_library_plain       the first stored layout of each kind, as stored; tiles ignore each other.
        L0_library_best_fit    per tile, the stored layout and orientation whose sensors land closest to
                               existing poles (geometry only, nothing measured).
        The symmetry variants of every stored layout (rotations/mirrors of a junction layout,
        mirrored/reversed link layouts, and with --stretch N link layouts with up to N fewer sensors) form
        a small pool of poses. Only the pool needs its coverage measured on the new road.
        L1g_library_neighbours_greedy  greedy choice inside the pool until every tile reaches the target.
        L1_library_neighbours          fewest poses of the pool that bring every tile to the target (MILP,
                                       started from L1g), so a sensor that also serves the next tile counts once.
        L2_library_neighbours_finetuned  as L1, but every height/heading/tilt on the pool's poles may be used
                                       (needs those poses measured; skipped on a pool-only measurement).

  .venv/bin/python -B scripts/carla_tile_library.py build LIBRARY.json --junction SRC_COV [SRC_COV ...] --link SRC_COV [...]
  .venv/bin/python -B scripts/carla_tile_library.py place LIBRARY.json TARGET_COV OUT_DESIGNS.json [--stretch 2] [--limit 30]
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carla_network_coverage import HALF, greedy, load, minimum

SNAP = 13.0  # metres: a transferred sensor must find a pole this close (half of the 25 m pole spacing, rounded up)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def attributes(poses):
    """Mounting height above the pole's lowest pose and pitch, per pose (20 poses per pole, fixed order)."""
    base = {}
    for p in poses:
        base[p["site"]] = min(base.get(p["site"], 1e9), p["pose"][2])
    return [(round(p["pose"][2] - base[p["site"]] + 3.), p["pose"][4]) for p in poses]


def build(out, junction_dirs, link_dirs, target, definition):
    library = dict(target=target, definition=definition, tiles=[], sources=[])
    for kind, folders in (("junction", junction_dirs), ("link", link_dirs)):
        for folder in folders:
            meta, cover, cells, poses, tiles = load(folder, target, definition)
            tile = next(t for t in tiles if t["kind"] == kind)
            start = time.monotonic()
            answer = minimum(cover, [(tile["cells"], tile["need"])], poses, tile["poses"])
            if answer is None:
                raise ValueError(f"Target unreachable in source {kind} tile of {folder}")
            site = json.loads(Path(meta["site"]).read_bytes())
            attr = attributes(poses)
            origin = tile["centre"] if kind == "junction" else [tile["span"][0], tile["y"]]
            entry = dict(kind=kind, source=site.get("name"), lanes=site.get("lanes"), arms=len(site.get("angles", [])) or None,
                         pole_spacing_m=site.get("pole_spacing_m"), sensors=len(answer[0]), gap=answer[1],
                         covered=float(cover[answer[0]].any(0)[tile["cells"]].mean()),
                         poses=[dict(dx=poses[i]["pose"][0] - origin[0], dy=poses[i]["pose"][1] - origin[1],
                                     yaw=poses[i]["pose"][3], height=attr[i][0], pitch=attr[i][1]) for i in answer[0]])
            if kind == "link":
                entry["length"] = tile["span"][1] - tile["span"][0]
            library["tiles"].append(entry)
            library["sources"].append(dict(kind=kind, folder=str(folder), measure_sha256=digest(Path(folder) / "measure.json"),
                                           candidate_poses=len(poses), measure_seconds=meta["timing"].get("measure_all_poses_s"),
                                           solve_seconds=time.monotonic() - start))
    Path(out).write_text(json.dumps(library, indent=1) + "\n")
    for t in library["tiles"]:
        print(t["kind"], t["source"], "lanes", t["lanes"], "arms", t["arms"], "sensors", t["sensors"], "covered", round(t["covered"], 3))


def frames(centres):
    """Tile frames (junction squares and the links between them) from junction centres alone."""
    centres = sorted((list(map(float, c)) for c in centres), key=lambda c: c[0])
    tiles = []
    for i, c in enumerate(centres):
        tiles.append(dict(name=f"junction{i}", kind="junction", centre=c))
        if i + 1 < len(centres) and centres[i + 1][0] - HALF > c[0] + HALF:
            tiles.append(dict(name=f"link{i}", kind="link", span=[c[0] + HALF, centres[i + 1][0] - HALF], y=c[1]))
    return tiles


def variants(entry, tile, stretch=0):
    """World-frame (x, y, yaw, height, pitch) lists: the stored layout first, then its symmetry variants.

    A link layout keeps the source spacing; with `stretch` it is also laid out with up to that many fewer sensors."""
    out = []
    if entry["kind"] == "junction":
        cx, cy = tile["centre"]
        for mirror in (False, True):
            for turn in (0, 90, 180, 270):
                co, si = math.cos(math.radians(turn)), math.sin(math.radians(turn))
                rows = []
                for p in entry["poses"]:
                    dx, dy, yaw = p["dx"], (-p["dy"] if mirror else p["dy"]), (-p["yaw"] if mirror else p["yaw"])
                    rows.append((cx + dx * co - dy * si, cy + dx * si + dy * co, yaw + turn, p["height"], p["pitch"]))
                out.append(rows)
        return out
    a, b = tile["span"]
    length = b - a
    source = sorted(entry["poses"], key=lambda p: p["dx"])
    full = max(1, math.ceil(length / (entry["length"] / len(source)) - 1e-9))  # keep the source spacing
    for count in range(full, max(0, full - stretch - 1), -1):
        for mirror in (False, True):
            for reverse in (False, True):
                rows = []
                for k in range(count):
                    p = source[k % len(source)]
                    station = (k + .5) * length / count
                    dy, yaw = (-p["dy"] if mirror else p["dy"]), (-p["yaw"] if mirror else p["yaw"])
                    if reverse:
                        station, yaw = length - station, 180. - yaw
                    rows.append((a + station, tile["y"] + dy, yaw, p["height"], p["pitch"]))
                out.append(rows)
    return out


def candidates(library, tiles, poses, stretch=0):
    """Pose ids a library proposes on a road, from pole positions alone (no coverage needed).

    pool: every variant of every stored layout; plain: first layout of each kind as stored;
    best_fit: per tile the layout and orientation with the fewest unplaced sensors, then the smallest mean snap distance."""
    attr = attributes(poses)
    pxy = np.array([p["pose"][:2] for p in poses])
    by_site = {}
    for i, p in enumerate(poses):
        by_site.setdefault(p["site"], []).append(i)

    def snap(x, y, yaw, height, pitch):
        d = np.hypot(pxy[:, 0] - x, pxy[:, 1] - y)
        nearest = int(d.argmin())
        if d[nearest] > SNAP:
            return None, None
        same = [i for i in by_site[poses[nearest]["site"]] if attr[i] == (height, pitch)]
        if not same:
            return None, None
        return min(same, key=lambda i: abs((poses[i]["pose"][3] - yaw + 180.) % 360. - 180.)), float(d[nearest])
    first = {}
    for e in library["tiles"]:
        first.setdefault(e["kind"], e)
    plain, best, pool, failed, chosen = [], [], set(), 0, {}
    for tile in tiles:
        fit = None
        for e in library["tiles"]:
            if e["kind"] != tile["kind"]:
                continue
            base = len(variants(e, tile, 0))  # variants beyond these are the stretched link layouts
            for number, rows in enumerate(variants(e, tile, stretch)):
                got = [snap(*r) for r in rows]
                ids = [i for i, _ in got if i is not None]
                pool.update(ids)
                if e is first[tile["kind"]] and number == 0:
                    failed += len(rows) - len(ids)
                    plain += ids
                if number < base:
                    score = (len(rows) - len(ids), float(np.mean([d for i, d in got if i is not None])) if ids else 1e9)
                    if fit is None or score < fit[0]:
                        fit = (score, ids, e.get("source"), number)
        best += fit[1]
        chosen[tile["name"]] = dict(source=fit[2], variant=fit[3], unplaced=fit[0][0], mean_snap_m=fit[0][1])
    return dict(pool=sorted(pool), plain=sorted(set(plain)), best_fit=sorted(set(best)), plain_failures=failed, best_fit_choice=chosen)


def place(library_path, target_dir, out, stretch=0, limit=300, finetune_limit=60):
    library = json.loads(Path(library_path).read_bytes())
    meta, cover, cells, poses, tiles = load(target_dir, library["target"], library["definition"])
    start = time.monotonic()
    cand = candidates(library, tiles, poses, stretch)
    pool = cand["pool"]
    pool_seconds = time.monotonic() - start
    measured = meta.get("measured_ids")
    if measured is not None and not set(pool) <= set(measured):
        raise ValueError("The pool of this library was not measured on the target (other library or stretch)")
    needs = [(t["cells"], t["need"]) for t in tiles]

    def report(ids):
        got = cover[ids].any(0)
        return dict(ids=[int(i) for i in ids], sensors=len(ids), overall=float(got.mean()),
                    tiles={t["name"]: float(got[t["cells"]].mean()) for t in tiles},
                    tiles_below_target=[t["name"] for t in tiles if got[t["cells"]].sum() < t["need"]])
    designs = {"L0_library_plain": dict(report(cand["plain"]), measured_poses=0, transfer_failures=cand["plain_failures"]),
               "L0_library_best_fit": dict(report(cand["best_fit"]), measured_poses=0, choice=cand["best_fit_choice"])}
    inside = np.zeros_like(cover)
    inside[pool] = cover[pool]
    start = time.monotonic()
    picked = greedy(inside, needs, poses)
    designs["L1g_library_neighbours_greedy"] = (
        dict(report(sorted(picked)), measured_poses=len(pool), seconds=time.monotonic() - start)
        if picked else dict(infeasible_within_pool=True, measured_poses=len(pool)))
    start = time.monotonic()
    answer = minimum(cover, needs, poses, pool, limit=limit, start=picked)
    if answer is None:
        designs["L1_library_neighbours"] = dict(infeasible_within_pool=True, measured_poses=len(pool))
    else:
        designs["L1_library_neighbours"] = dict(report(answer[0]), measured_poses=len(pool), gap=answer[1],
                                                seconds=time.monotonic() - start, time_limit_s=limit)
    if measured is None and finetune_limit > 0:
        # Fine-tuning: the same poles as the pool, but any height, heading and tilt on them.
        poles = {poses[i]["site"] for i in pool}
        wide = [i for i, p in enumerate(poses) if p["site"] in poles]
        start = time.monotonic()
        first = designs["L1_library_neighbours"].get("ids")  # fine-tuning starts from the L1 layout when there is one
        answer = minimum(cover, needs, poses, wide, limit=finetune_limit, start=first)
        designs["L2_library_neighbours_finetuned"] = (
            dict(report(answer[0]), measured_poses=len(wide), poles=len(poles), gap=answer[1], seconds=time.monotonic() - start)
            if answer else dict(infeasible_on_library_poles=True, measured_poses=len(wide), poles=len(poles)))
    result = dict(library=str(library_path), library_sha256=digest(library_path), target=str(target_dir),
                  coverage_target=library["target"], definition=library["definition"], stretch=stretch,
                  all_candidate_poses=len(poses), pool_poses=len(pool), pool_seconds=pool_seconds,
                  pool_only_measurement=measured is not None, designs=designs)
    with Path(out).open("x") as stream:
        json.dump(result, stream, indent=1)
        stream.write("\n")
    for name, d in designs.items():
        print(name, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in d.items() if k not in ("ids", "choice")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("build")
    one.add_argument("library", type=Path)
    one.add_argument("--junction", type=Path, nargs="+", required=True, help="measured single-junction source sites")
    one.add_argument("--link", type=Path, nargs="+", required=True, help="measured corridor source sites (first link of each)")
    one.add_argument("--target", type=float, default=.95)
    one.add_argument("--definition", choices=("any", "dense"), default="dense")
    two = sub.add_parser("place")
    two.add_argument("library", type=Path)
    two.add_argument("target", type=Path)
    two.add_argument("out", type=Path)
    two.add_argument("--stretch", type=int, default=0, help="also offer link layouts with up to this many fewer sensors")
    two.add_argument("--limit", type=int, default=300, help="seconds for the L1 optimisation inside the pool")
    two.add_argument("--finetune-limit", type=int, default=60, help="seconds for L2; 0 skips it")
    args = parser.parse_args()
    if args.command == "build":
        build(args.library, args.junction, args.link, args.target, args.definition)
    else:
        place(args.library, args.target, args.out, args.stretch, args.limit, args.finetune_limit)
