"""Town10HD detector data for fused inputs from 1 to 10 roadside LiDARs. Development only.

Differs from carla_detector_collect.py (K=1..3, 576 frames) in three ways: K is uniform on 1..10,
parked-vehicle meshes of the map are labelled, and each point keeps its sensor index.
No placement arm is compared here and no evaluation town is loaded.

Run through the session wrapper, one shard per dedicated loopback server:
  bash scripts/carla_detector_session_k10.sh OUT_DIR/SHARD PORT --split train --junctions 664 841 --drives 14

With --site SITE.json (from carla_generated_site.py) the same collection runs on a road-only world
generated from that site's OpenDRIVE file; its poles are the sensor candidates and --junctions is 0.
"""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import queue
import re
import sys

import numpy as np

TOWN = "Town10HD_Opt"
DEVELOPMENT_JUNCTION = 189  # placement development junction: never a detector training site
LIMIT = 48.
KS = tuple(range(1, 11))
LAYOUTS_PER_K = 2           # 20 layouts per drive
SAVE_TICKS = (4, 8, 12, 16)  # tick 0 is the sensors' warm-up sweep; 0.4 s between saved frames
SCRIPTS = Path(__file__).resolve().parent
G0_VEHICLES = set("""vehicle.ambulance.ford vehicle.dodgecop.charger vehicle.firetruck.actors
vehicle.fuso.mitsubishi vehicle.kia.niro vehicle.lincoln.mkz vehicle.mini.cooper
vehicle.nissan.patrol vehicle.sprinter.mercedes vehicle.taxi.ford vehicle.tesla.model3
vehicle.ue4.audi.tt vehicle.ue4.chevrolet.impala vehicle.ue4.ford.crown
vehicle.ue4.ford.mustang vehicle.ue4.mercedes.ccc""".split())


def write_json(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def cloud_local(raw, matrix, origin):
    xyz = raw[:, :3] @ matrix[:3, :3].T + (matrix[:3, 3] - origin)
    xyz[:, 1] *= -1  # UE +Y right to detector +Y left
    keep = (np.abs(xyz[:, :2]) < LIMIT).all(1) & (xyz[:, 2] >= -4) & (xyz[:, 2] < 8)
    return np.column_stack((xyz[keep], raw[keep, 3])).astype(np.float32)


def inside(box):
    return max(abs(box[0]), abs(box[1])) < LIMIT and -4 <= box[2] < 8


def parked_boxes(world, carla):
    """One world-frame box per parked-vehicle mesh group: (x, y, z, length, width, height, yaw_deg)."""
    groups = collections.defaultdict(list)
    L = carla.CityObjectLabel
    for label in (L.Car, L.Truck, L.Bus):
        for o in world.get_environment_objects(label):
            groups[re.sub(r"_SM_\d+$", "", o.name)].append(o.bounding_box)
    rows = []
    for name in sorted(groups):
        b = max(groups[name], key=lambda b: b.extent.x * b.extent.y * b.extent.z)
        rows.append((b.location.x, b.location.y, b.location.z, 2 * b.extent.x, 2 * b.extent.y, 2 * b.extent.z,
                     b.rotation.yaw))
    return rows


def collect(out, port, tmport, split, junction_ids, drives, seed_base, site=None):
    import carla
    sys.path.insert(0, str(SCRIPTS))
    import carla_g0_probe as g0

    if site is None and DEVELOPMENT_JUNCTION in junction_ids:
        raise ValueError("The placement development junction is not a detector data site")
    out.mkdir(parents=True, exist_ok=False)
    (out / "samples").mkdir()
    spec = json.loads(site.read_bytes()) if site else None
    state = dict(status="collecting", town=spec["name"] if spec else TOWN, split=split, junctions=list(junction_ids), drives=[],
                 collector_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                 g0_code_sha256=hashlib.sha256(Path(g0.__file__).read_bytes()).hexdigest(),
                 roi=[-LIMIT, -LIMIT, -4, LIMIT, LIMIT, 8], lidar=g0.LIDAR, ks=KS, save_ticks=SAVE_TICKS)
    write_json(out / "manifest.json", state)
    world = tm = original = None
    try:
        client = carla.Client("127.0.0.1", port)
        client.set_timeout(60.)
        world = client.get_world()
        if world.get_settings().synchronous_mode or world.get_actors().filter("vehicle.*"):
            raise ValueError("Need a fresh, dedicated server")
        if client.get_server_version() != client.get_client_version():
            raise ValueError("Client and server builds differ")
        if spec:
            xodr = (site.parent / spec["xodr"]).read_text()
            if hashlib.sha256(xodr.encode()).hexdigest() != spec["xodr_sha256"]:
                raise ValueError("Road file changed")
            client.set_timeout(300.)
            from carla_network_coverage import generate_world  # serialised and checked against the road sent
            world = generate_world(client, xodr)[0]
        cmap = world.get_map()
        if not spec and cmap.name.split("/")[-1] != TOWN:
            raise ValueError("Wrong map: never load evaluation towns here")
        tm = client.get_trafficmanager(tmport)
        original = world.get_settings()
        if spec:
            # Keep inventoried or generated poles that stand clear of every driving lane.
            poles = []
            for s in spec["poles"]:
                wp = cmap.get_waypoint(carla.Location(x=s["x"], y=s["y"]), lane_type=carla.LaneType.Driving)
                gap = math.hypot(wp.transform.location.x - s["x"], wp.transform.location.y - s["y"])
                if gap > wp.lane_width / 2 + .5:
                    poles.append(s)
            rows = {0: dict(x=spec["centre"][0], y=spec["centre"][1])}
            parked = []
            state.update(site_sha256=hashlib.sha256(site.read_bytes()).hexdigest(), poles_listed=len(spec["poles"]),
                         poles_clear_of_lanes=len(poles))
        else:
            rows = {r["id"]: r for r in g0.junctions(cmap)}
            poles = g0.sites(world)
            parked = parked_boxes(world, carla)
        bps = sorted([b for b in world.get_blueprint_library().filter("vehicle.*") if b.id in G0_VEHICLES or
                      (b.has_attribute("base_type") and b.get_attribute("base_type").as_str() in ("car", "bus", "truck"))],
                     key=lambda b: b.id)
        if not bps:
            raise ValueError("Vehicle class filter matched no blueprints")
        state.update(opendrive_sha256=hashlib.sha256(cmap.to_opendrive().encode()).hexdigest(),
                     vehicle_blueprints=[b.id for b in bps], version=client.get_server_version(),
                     parked_vehicles_in_map=len(parked))

        def road(x, y):
            return cmap.get_waypoint(carla.Location(x=x, y=y), lane_type=carla.LaneType.Driving)

        g0.sync(world, tm, True)
        for jid in junction_ids:
            rec = rows[jid]
            x, y = rec["x"], rec["y"]
            origin = np.array([x, y, road(x, y).transform.location.z])
            sites = sorted((s for s in poles if math.hypot(s["x"] - x, s["y"] - y) <= 55), key=lambda s: (s["x"], s["y"]))
            static = [b for b in ([px - origin[0], -(py - origin[1]), pz - origin[2], l, w, h, -math.radians(yaw)]
                                  for px, py, pz, l, w, h, yaw in parked) if inside(b)]
            if spec:
                # Generated maps have few built-in spawn points: use lane waypoints within 300 m, 9 m apart.
                spawns = []
                for wp in cmap.generate_waypoints(3.0):
                    t = wp.transform
                    if (not wp.is_junction and wp.lane_type == carla.LaneType.Driving
                            and math.hypot(t.location.x - x, t.location.y - y) <= 300
                            and all(math.hypot(t.location.x - k.location.x, t.location.y - k.location.y) >= 9 for k in spawns)):
                        spawns.append(carla.Transform(t.location + carla.Location(z=.3), t.rotation))
                if len(sites) < KS[-1]:
                    raise ValueError(f"Only {len(sites)} usable poles within 55 m")
            else:
                spawns = sorted(cmap.get_spawn_points(), key=lambda t: math.hypot(t.location.x - x, t.location.y - y))[:100]
            for d in range(drives):
                seed = seed_base + jid * 100 + d
                rng = np.random.default_rng(seed)
                tm.set_random_device_seed(seed)
                wanted = int(rng.integers(30, 81)) if not spec else int(rng.integers(len(spawns) // 2, len(spawns) * 3 // 4 + 1))
                batch = [carla.command.SpawnActor(bps[int(rng.integers(len(bps)))], spawns[i]).then(
                    carla.command.SetAutopilot(carla.command.FutureActor, True, tmport))
                    for i in rng.permutation(len(spawns))[:wanted]]
                ids = [r.actor_id for r in client.apply_batch_sync(batch, True) if not r.error]
                if not ids:
                    raise ValueError("No traffic spawned")
                drive = dict(split=split, junction=jid, seed=seed, origin=origin.tolist(), traffic=len(ids),
                             parked_in_roi=len(static), layouts=[])
                try:
                    for _ in range(55):
                        world.tick(20.)
                    actors = list(world.get_actors(ids))
                    for chunk, k in enumerate(int(v) for v in rng.permutation(np.repeat(KS, LAYOUTS_PER_K))):
                        # Uniform draws of sites/poses conditioned on distinct sites and 4 m spacing.
                        for _ in range(500):
                            picks = [sites[i] for i in rng.choice(len(sites), k, replace=False)]
                            if all(math.hypot(a["x"] - b["x"], a["y"] - b["y"]) >= 4
                                   for i, a in enumerate(picks) for b in picks[i + 1:]):
                                break
                        else:
                            raise ValueError("No separated training layout")
                        poses = []
                        for p in picks:
                            wp = road(p["x"], p["y"]).transform.location
                            yaw = math.degrees(math.atan2(wp.y - p["y"], wp.x - p["x"]))
                            poses.append((p["x"], p["y"], wp.z + int(rng.choice([3, 5])),
                                          yaw + float(rng.choice([-45, -22.5, 0, 22.5, 45])), int(rng.choice([-20, -10]))))
                        lidars = g0.spawn_lidars(world, poses)
                        entry = dict(k=k, poses=poses, samples=[])
                        try:
                            for tick in range(SAVE_TICKS[-1] + 1):
                                frame = world.tick(30.)
                                clouds = []
                                for _, q in lidars:
                                    f, points, t = q.get(timeout=30)
                                    while f < frame:
                                        f, points, t = q.get(timeout=30)
                                    if f != frame:
                                        raise ValueError("Cross-frame sensor fusion")
                                    if tick in SAVE_TICKS:
                                        clouds.append(cloud_local(points, np.asarray(t.get_matrix()), origin))
                                if tick not in SAVE_TICKS:
                                    continue
                                if world.get_snapshot().frame != frame:
                                    raise ValueError("Ground truth frame mismatch")
                                boxes = []
                                for a in actors:
                                    bb = a.bounding_box
                                    m = np.asarray(a.get_transform().get_matrix()) @ np.asarray(
                                        carla.Transform(bb.location, bb.rotation).get_matrix())
                                    px, py, pz = m[:3, 3] - origin
                                    b = [px, -py, pz, 2 * bb.extent.x, 2 * bb.extent.y, 2 * bb.extent.z,
                                         math.atan2(-m[1, 0], m[0, 0])]
                                    if inside(b):
                                        boxes.append(b)
                                moving = len(boxes)
                                boxes = np.asarray(boxes + static, dtype=np.float32).reshape(-1, 7)
                                points = np.concatenate(clouds)
                                sensor = np.concatenate([np.full(len(c), i, np.uint8) for i, c in enumerate(clouds)])
                                if not np.isfinite(points).all() or not np.isfinite(boxes).all() or not len(points):
                                    raise ValueError("Invalid frame")
                                key = f"{split}-{jid}-{seed}-{chunk}-{tick}"
                                path = out / "samples" / (key + ".npz")
                                np.savez(path, points=points, boxes=boxes, sensor=sensor, parked=np.int32(len(static)))
                                entry["samples"].append(dict(id=key, frame=frame, points=len(points), boxes=len(boxes),
                                                             actor_boxes=moving,
                                                             sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
                        finally:
                            for a, _ in lidars:
                                a.stop()
                                a.destroy()
                        drive["layouts"].append(entry)
                finally:
                    client.apply_batch_sync([carla.command.DestroyActor(i) for i in ids], True)
                    world.tick(20.)
                state["drives"].append(drive)
                write_json(out / "manifest.json", state)
                print(json.dumps(dict(junction=jid, drive=d, traffic=len(ids),
                                      frames=sum(len(e["samples"]) for e in drive["layouts"]))), flush=True)
        state["status"] = "complete"
    except BaseException as exc:
        state.update(status="failed", error=repr(exc))
        raise
    finally:
        try:
            if original is not None:
                tm.set_synchronous_mode(False)
                world.apply_settings(original)
        finally:
            write_json(out / "manifest.json", state)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("output", type=Path)
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--split", choices=("train", "val"), required=True)
    p.add_argument("--junctions", type=int, nargs="+", required=True)
    p.add_argument("--drives", type=int, required=True)
    p.add_argument("--seed-base", type=int, default=5_000_000)
    p.add_argument("--site", type=Path, help="site JSON from carla_generated_site.py; use --junctions 0")
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    frames = len(a.junctions) * a.drives * len(KS) * LAYOUTS_PER_K * len(SAVE_TICKS)
    if a.execute:
        collect(a.output, a.port, a.port + 6000, a.split, a.junctions, a.drives, a.seed_base, a.site)
    else:
        print(f"Plan only: {a.site or TOWN}, {a.split}, junctions {a.junctions}, {a.drives} drives each, {frames} fused frames. No RPC.")
