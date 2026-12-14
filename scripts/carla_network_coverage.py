"""Coverage design across connected tiles (junction tiles and the links between them). No detector.

measure: starts its own loopback CARLA server, builds the road-only world of a site
         (carla_generated_site.py), and records which 1 m road cells each candidate pose reaches
         in an empty scene. Also reports how long measuring every candidate takes.
solve:   compares four designs that all require the same coverage share in every tile:
         A  each junction tile on its own, links ignored
         B  every tile (junctions and links) on its own, then the union
         D  junction tiles on their own, then the fewest extra sensors that bring every tile to the target
         C  one joint optimisation over all tiles (reference)

  CARLA_PY -I -B scripts/carla_network_coverage.py measure SITE.json OUT_DIR --port 2900
  .venv/bin/python -B scripts/carla_network_coverage.py solve OUT_DIR --target 0.95 --definition dense
"""
import argparse
from contextlib import contextmanager
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import numpy as np

SCRIPTS = Path(__file__).resolve().parent
CELL, HALF, FRAMES, BATCH, DENSE = 1.0, 48., 2, 32, 5.
CARLA_ROOT = Path(os.environ.get("CARLA_ROOT", "/mnt/hdd/hj_ws_results/carla_1_0"))
SHIM = Path(os.environ.get("DETECTOR_ENV", str(Path.home() / ".local/share/trc-pcdet-20261207"))) / "loopback.so"


@contextmanager
def server(port, log):
    """A dedicated null-renderer server bound to loopback; its whole process group is removed on exit.

    The server keeps the road of a generated world in a file of its state folder and re-reads it on later map
    requests. By default that folder is shared by every server of the user (~/.config/Epic/CarlaUnreal/Saved), so
    servers running side by side can hand each other's road to their clients. Each server therefore gets a
    private state folder next to its log, removed on exit."""
    binary = CARLA_ROOT / "package/Carla-1.0-Linux-Shipping/CarlaUnreal/Binaries/Linux/CarlaUnreal-Linux-Shipping"
    state = Path(log).resolve().parent / f"server_state_{port}"
    with open(log, "wb") as stream:
        proc = subprocess.Popen([str(binary), "CarlaUnreal", "-nullrhi", "-nosound", f"-carla-rpc-port={port}",
                                 f"-carla-streaming-port={port + 1}", f"-carla-secondary-port={port + 2}",
                                 f"-userdir={state}"],
                                stdout=stream, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                env=dict(os.environ, LD_PRELOAD=str(SHIM)), start_new_session=True)
    try:
        import socket
        for _ in range(180):
            if proc.poll() is not None:
                raise RuntimeError("Server exited during start")
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", port)) == 0:
                    break
            time.sleep(1)
        else:
            raise RuntimeError("Server did not open its port")
        yield
    finally:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(proc.pid, sig)
                proc.wait(timeout=15)
                break
            except (ProcessLookupError, subprocess.TimeoutExpired):
                continue
        shutil.rmtree(state, ignore_errors=True)


def generate_world(client, xodr):
    """Road-only world from an OpenDRIVE text, with a check that the server's map is the road that was sent.

    Returns the world and its map. (See server(): without a private state folder another server's road can come back.)"""
    import carla
    world = client.generate_opendrive_world(xodr, carla.OpendriveGenerationParameters(
        vertex_distance=2.0, max_road_length=500.0, wall_height=0.0, additional_width=0.6,
        smooth_junctions=True, enable_mesh_visibility=True))
    cmap = world.get_map()
    # The server returns non-ASCII road names garbled, so only the ASCII part of the text is compared.
    if cmap.to_opendrive().encode("ascii", "ignore") != xodr.encode("ascii", "ignore"):
        raise RuntimeError("The server loaded a different road file than the one sent")
    return world, cmap


def layout(cmap, spec):
    """Service cells and candidate poses of a site, from the generated map alone."""
    import carla
    centres = np.array(spec.get("centres") or [spec["centre"]])
    lo, hi = centres.min(0) - HALF, centres.max(0) + HALF
    shape = np.ceil((hi - lo) / CELL).astype(int)
    # Service cells: driving-lane surface inside the junction squares and the strip that joins them.
    mask = np.zeros(shape, bool)
    ground = []
    for wp in cmap.generate_waypoints(1.0):
        if wp.lane_type != carla.LaneType.Driving:
            continue
        t, r = wp.transform.location, wp.transform.get_right_vector()
        for off in np.arange(-wp.lane_width / 2, wp.lane_width / 2 + 1e-6, .5):
            ix = np.floor((np.array([t.x + r.x * off, t.y + r.y * off]) - lo) / CELL).astype(int)
            if (ix >= 0).all() and (ix < shape).all():
                mask[ix[0], ix[1]] = True
                ground.append(t.z)
    band = spec.get("link_band_m")
    if band is not None:
        # Real map: between the junction squares only the strip along the road is scored, not side streets.
        gx, gy = [(np.arange(n) + .5) * CELL + o for n, o in zip(shape, lo)]
        in_square = (np.abs(gx[:, None] - centres[:, 0]) <= HALF).any(1)
        mask &= in_square[:, None] | (np.abs(gy - centres[0][1]) <= band)[None, :]
    lookup = np.full(shape, -1, np.int64)
    lookup[mask] = np.arange(mask.sum())
    cells = (np.argwhere(mask) + .5) * CELL + lo
    z0 = float(np.median(ground))
    poses, kept = [], []
    for index, s in enumerate(spec["poles"]):
        wp = cmap.get_waypoint(carla.Location(x=s["x"], y=s["y"]), lane_type=carla.LaneType.Driving)
        w = wp.transform.location
        if math.hypot(w.x - s["x"], w.y - s["y"]) <= wp.lane_width / 2 + .5:
            continue  # a pole standing on a lane is not a candidate
        kept.append(index)
        yaw = math.degrees(math.atan2(w.y - s["y"], w.x - s["x"]))
        for h, a, p in itertools.product([3, 5], [-45, -22.5, 0, 22.5, 45], [-20, -10]):
            poses.append(dict(site=index, pose=[s["x"], s["y"], w.z + h, yaw + a, p]))
    return centres, lo, shape, lookup, cells, z0, band, poses, kept


def measure(site_path, out, port, library=None, stretch=0):
    """Coverage of candidate poses in the empty site. With `library`, only the poses that the tile library
    proposes on this road (its pool, found from pole positions alone) are measured."""
    import carla
    sys.path.insert(0, str(SCRIPTS))
    import carla_g0_probe as g0
    spec = json.loads(site_path.read_bytes())
    out.mkdir(parents=True, exist_ok=False)
    timing = {}
    with server(port, out / "server.log"):
        client = carla.Client("127.0.0.1", port)
        client.set_timeout(300.)
        xodr = (site_path.parent / spec["xodr"]).read_text()
        if hashlib.sha256(xodr.encode()).hexdigest() != spec["xodr_sha256"]:
            raise ValueError("Road file changed")
        start = time.monotonic()
        world, cmap = generate_world(client, xodr)
        timing["generate_world_s"] = time.monotonic() - start
        centres, lo, shape, lookup, cells, z0, band, poses, kept = layout(cmap, spec)
        todo = list(range(len(poses)))
        if library is not None:
            import carla_tile_library as tile_library
            start = time.monotonic()
            todo = tile_library.candidates(json.loads(library.read_bytes()), tile_library.frames(centres), poses, stretch)["pool"]
            timing["pool_s"] = time.monotonic() - start
        tm = client.get_trafficmanager(port + 6000)
        hits = np.zeros((len(poses), len(cells)), np.uint8)
        density = np.zeros((len(poses), len(cells)), np.float32)
        g0.sync(world, tm, True)
        start = time.monotonic()
        try:
            for first in range(0, len(todo), BATCH):
                rows = todo[first:first + BATCH]
                lidars = g0.spawn_lidars(world, [poses[i]["pose"] for i in rows])
                try:
                    for tick in range(FRAMES + 1):
                        frame = world.tick(60.)
                        for row, (_, q) in zip(rows, lidars):
                            f, cloud, transform = q.get(timeout=60)
                            while f < frame:
                                f, cloud, transform = q.get(timeout=60)
                            if tick == 0:
                                continue  # warm-up sweep
                            p = g0.world_points(cloud, transform)
                            p = p[(p[:, 2] >= z0 - 1.) & (p[:, 2] < z0 + 3.)]
                            ix = np.floor((p[:, :2] - lo) / CELL).astype(np.int64)
                            ok = (ix >= 0).all(1) & (ix < shape).all(1)
                            cell = lookup[ix[ok, 0], ix[ok, 1]]
                            count = np.bincount(cell[cell >= 0], minlength=len(cells))
                            hits[row] += count > 0
                            density[row] += count / FRAMES
                finally:
                    for sensor, _ in lidars:
                        sensor.stop()
                        sensor.destroy()
        finally:
            g0.sync(world, tm, False)
        spent = time.monotonic() - start
        timing["measure_all_poses_s" if library is None else "measure_pool_poses_s"] = spent
    timing.update(poses=len(poses), poses_measured=len(todo), seconds_per_pose=spent / max(1, len(todo)))
    np.savez_compressed(out / "coverage.npz", cells=cells, hits=hits, density=density)
    (out / "measure.json").write_text(json.dumps(dict(
        site=str(site_path), site_sha256=hashlib.sha256(site_path.read_bytes()).hexdigest(),
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), centres=centres.tolist(),
        cell_m=CELL, link_band_m=band, frames=FRAMES, batch=BATCH, lidar=g0.LIDAR, poles_listed=len(spec["poles"]),
        poles_used=len(kept), service_cells=len(cells), poses=poses, timing=timing,
        library=str(library) if library else None,
        library_sha256=hashlib.sha256(library.read_bytes()).hexdigest() if library else None,
        pool_stretch=stretch if library else None, measured_ids=[int(i) for i in todo] if library else None), indent=1) + "\n")
    print(json.dumps(dict(service_cells=len(cells), poles_used=len(kept), **timing)))


def verify(out, port):
    """Regenerates the world of a stored measurement and checks that its service cells and poses are the stored ones.

    A measurement taken in another road's world (see generate_world) fails this check."""
    import carla
    meta = json.loads((out / "measure.json").read_bytes())
    site_path = Path(meta["site"])
    spec = json.loads(site_path.read_bytes())
    with np.load(out / "coverage.npz") as f:
        stored = f["cells"]
    with server(port, out / "verify_server.log"):
        client = carla.Client("127.0.0.1", port)
        client.set_timeout(300.)
        cmap = generate_world(client, (site_path.parent / spec["xodr"]).read_text())[1]
        found = layout(cmap, spec)
        cells, poses = found[4], found[7]
    same_cells = cells.shape == stored.shape and bool(np.allclose(cells, stored))
    same_poses = len(poses) == len(meta["poses"]) and all(
        a["site"] == b["site"] and np.allclose(a["pose"], b["pose"], atol=1e-3) for a, b in zip(poses, meta["poses"]))
    print(json.dumps(dict(measurement=str(out), cells_stored=len(stored), cells_now=len(cells), same_cells=same_cells,
                          poses_stored=len(meta["poses"]), poses_now=len(poses), same_poses=same_poses)))
    return same_cells and same_poses


def minimum(cover, need, poses, allowed, fixed=(), limit=300, start=None):
    """Fewest poses from `allowed` (plus already `fixed` ones) so that each tile reaches its required cell count.

    cover: bool (poses, cells); need: list of (cell index array, required covered cells);
    start: a known feasible choice within `allowed`, so the answer is never worse than it."""
    import gurobipy as gp
    m = gp.Model()
    m.Params.OutputFlag = 0
    m.Params.TimeLimit = limit
    m.Params.Threads = 16
    allowed = sorted(int(i) for i in set(allowed) - set(fixed))
    x = m.addVars(allowed, vtype=gp.GRB.BINARY)
    base = cover[list(fixed)].any(0) if fixed else np.zeros(cover.shape[1], bool)
    for cells_of_tile, required in need:
        open_cells = np.array([c for c in cells_of_tile if not base[c]], dtype=np.int64)
        # Cells seen by exactly the same set of poses share one variable, weighted by their number.
        patterns, weight = np.unique(cover[np.ix_(allowed, open_cells)].T, axis=0, return_counts=True)
        y = m.addVars(len(patterns), ub=1.)
        for c, pattern in enumerate(patterns):
            m.addConstr(y[c] <= gp.quicksum(x[allowed[int(i)]] for i in np.flatnonzero(pattern)))
        m.addConstr(gp.quicksum(int(weight[c]) * y[c] for c in range(len(patterns)))
                    >= required - int(base[cells_of_tile].sum()))
    sites = {}
    for i in allowed:
        sites.setdefault(poses[i]["site"], []).append(i)
    taken = {poses[i]["site"] for i in fixed}
    for site, members in sites.items():
        m.addConstr(gp.quicksum(x[i] for i in members) <= (0 if site in taken else 1))
    m.setObjective(x.sum(), gp.GRB.MINIMIZE)
    if start is not None:
        chosen = set(int(i) for i in start)
        for i in allowed:
            x[i].Start = float(i in chosen)
    m.optimize()
    if m.SolCount == 0:
        return None
    return sorted(i for i in allowed if x[i].X > .5), float(m.MIPGap)


def greedy(cover, need, poses):
    """Add, one at a time, the pose that closes the largest part of the remaining tile shortfalls."""
    chosen, taken = [], set()
    got = np.zeros(cover.shape[1], bool)
    while True:
        short = [(cells, required - int(got[cells].sum())) for cells, required in need]
        if all(r <= 0 for _, r in short):
            return chosen
        gain = np.zeros(len(poses))
        for cells, r in short:
            if r > 0:
                gain += np.minimum((cover[:, cells] & ~got[cells]).sum(1), r)
        for i, p in enumerate(poses):
            if p["site"] in taken:
                gain[i] = -1
        best = int(gain.argmax())
        if gain[best] <= 0:
            return None
        chosen.append(best)
        taken.add(poses[best]["site"])
        got |= cover[best]


def load(out, target, definition):
    """Coverage matrix, poses and tiles (junction squares and the links between them) of a measured site."""
    meta = json.loads((out / "measure.json").read_bytes())
    with np.load(out / "coverage.npz") as f:
        cells, hits, density = f["cells"], f["hits"], f["density"]
    cover = hits >= meta["frames"]
    if definition == "dense":
        cover &= density >= DENSE
    poses, centres = meta["poses"], np.array(meta["centres"])
    centres = centres[np.argsort(centres[:, 0])]
    px = np.array([p["pose"][0] for p in poses])
    pxy = np.array([p["pose"][:2] for p in poses])
    tiles = []
    for i, c in enumerate(centres):
        tiles.append(dict(name=f"junction{i}", kind="junction", centre=c.tolist(),
                          cells=np.flatnonzero(np.abs(cells[:, 0] - c[0]) <= HALF),
                          poses=np.flatnonzero(np.hypot(*(pxy - c).T) <= 55.)))
        if i + 1 < len(centres):
            a, b = c[0] + HALF, centres[i + 1][0] - HALF
            tiles.append(dict(name=f"link{i}", kind="link", span=[float(a), float(b)], y=float(c[1]),
                              cells=np.flatnonzero((cells[:, 0] > a) & (cells[:, 0] < b)),
                              poses=np.flatnonzero((px > a) & (px < b))))
    tiles = [t for t in tiles if len(t["cells"])]
    reachable = cover.any(0)
    for t in tiles:
        t["need"] = int(math.ceil(target * len(t["cells"])))
        t["reachable_share"] = float(reachable[t["cells"]].mean())
    return meta, cover, cells, poses, tiles


def solve(out, target, definition, joint_limit=300, tag=""):
    meta, cover, cells, poses, tiles = load(out, target, definition)

    def report(ids):
        got = cover[ids].any(0) if ids else np.zeros(cover.shape[1], bool)
        return dict(sensors=len(ids), ids=[int(i) for i in ids], overall=float(got.mean()),
                    tiles={t["name"]: float(got[t["cells"]].mean()) for t in tiles},
                    tiles_below_target=[t["name"] for t in tiles if got[t["cells"]].sum() < t["need"]])
    everything = range(len(poses))
    result = dict(target=target, definition=definition, cells=len(cells), poses=len(poses),
                  tiles={t["name"]: dict(cells=len(t["cells"]), candidate_poses=len(t["poses"]),
                                         reachable_share=t["reachable_share"]) for t in tiles}, designs={})
    own = {}
    for t in tiles:
        start = time.monotonic()
        answer = minimum(cover, [(t["cells"], t["need"])], poses, t["poses"])
        own[t["name"]] = dict(ids=answer[0] if answer else None, seconds=time.monotonic() - start)
    junction_ids = sorted({i for n, v in own.items() if n.startswith("junction") and v["ids"] for i in v["ids"]})
    result["designs"]["A_junction_tiles_alone"] = report(junction_ids)
    if all(v["ids"] is not None for v in own.values()):
        # Tiles designed alone may pick different poses on a shared pole; the union then counts that pole twice.
        result["designs"]["B_every_tile_alone"] = dict(report(sorted({i for v in own.values() for i in v["ids"]})),
                                                      sensors_summed_over_tiles=sum(len(v["ids"]) for v in own.values()))
    else:
        result["designs"]["B_every_tile_alone"] = dict(infeasible=[n for n, v in own.items() if v["ids"] is None])
    start = time.monotonic()
    repair = minimum(cover, [(t["cells"], t["need"]) for t in tiles], poses, everything, fixed=junction_ids)
    result["designs"]["D_junction_tiles_then_repair"] = (dict(report(sorted(junction_ids + repair[0])), added=len(repair[0]),
                                                              gap=repair[1], seconds=time.monotonic() - start)
                                                         if repair else dict(infeasible=True))
    start = time.monotonic()
    picked = greedy(cover, [(t["cells"], t["need"]) for t in tiles], poses)
    result["designs"]["G_greedy_all_candidates"] = (dict(report(sorted(picked)), seconds=time.monotonic() - start)
                                                    if picked else dict(infeasible=True))
    if joint_limit > 0:
        start = time.monotonic()
        joint = minimum(cover, [(t["cells"], t["need"]) for t in tiles], poses, everything, limit=joint_limit)
        result["designs"]["C_joint"] = (dict(report(joint[0]), gap=joint[1], seconds=time.monotonic() - start)
                                        if joint else dict(infeasible=True))
    result["own_tile_seconds"] = {n: v["seconds"] for n, v in own.items()}
    result["joint_time_limit_s"] = joint_limit
    with (out / f"designs_{definition}_{target}{tag}.json").open("x") as stream:
        json.dump(result, stream, indent=1)
        stream.write("\n")
    print("tiles", {n: (v["cells"], v["candidate_poses"], round(v["reachable_share"], 3)) for n, v in result["tiles"].items()})
    for name, d in result["designs"].items():
        print(name, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in d.items() if k not in ("ids",)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("measure")
    one.add_argument("site", type=Path)
    one.add_argument("out", type=Path)
    one.add_argument("--port", type=int, default=2900)
    one.add_argument("--library", type=Path, help="measure only the poses this tile library proposes (its pool)")
    one.add_argument("--stretch", type=int, default=0, help="with --library: as in carla_tile_library.py place")
    two = sub.add_parser("solve")
    two.add_argument("out", type=Path)
    two.add_argument("--target", type=float, default=.95)
    two.add_argument("--definition", choices=("any", "dense"), default="dense")
    two.add_argument("--joint-limit", type=int, default=300, help="seconds allowed for the joint optimisation; 0 skips it")
    two.add_argument("--tag", default="", help="suffix of the result file")
    three = sub.add_parser("verify")
    three.add_argument("out", type=Path, nargs="+")
    three.add_argument("--port", type=int, default=2900)
    args = parser.parse_args()
    if args.command == "verify":
        sys.exit(0 if all([verify(folder, args.port) for folder in args.out]) else 1)
    if args.command == "measure":
        measure(args.site, args.out, args.port, args.library, args.stretch)
    else:
        solve(args.out, args.target, args.definition, args.joint_limit, args.tag)
