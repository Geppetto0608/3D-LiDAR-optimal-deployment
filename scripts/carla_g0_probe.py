"""G0 environment gate for the CARLA detection protocol: no detector, no method comparison.

Run with the CARLA client interpreter against an already running server, e.g.
  /mnt/hdd/hj_ws_results/carla_1_0/venv/bin/python3 -I scripts/carla_g0_probe.py OUT.json
Checks: site inventory, junction arms, recorder replay fidelity, LiDAR returns inside
replayed vehicle boxes, repeat determinism, and wall time per LiDAR frame.
"""
import argparse
import collections
import hashlib
import json
import math
import queue
import re
import time
from pathlib import Path

import carla
import numpy as np

DT = 0.1
SITE_NAMES = re.compile(r"StreetLight|Lamppost|HighwayLight", re.I)
LIDAR = dict(channels=64, range=100.0, points_per_second=1_300_000, rotation_frequency=10.0,
             upper_fov=2.0, lower_fov=-24.9, noise_seed=7)


def sync(world, tm, on):
    s = world.get_settings()
    s.synchronous_mode = on
    s.fixed_delta_seconds = DT if on else None
    world.apply_settings(s)
    tm.set_synchronous_mode(on)


def sites(world):
    """Distinct mounting-site proxies: street-light bases and tall traffic-light poles."""
    out = {}
    L = carla.CityObjectLabel
    for label in (L.Static, L.Other, L.Poles):
        for o in world.get_environment_objects(label):
            light = SITE_NAMES.search(o.name)
            signal = label == L.Poles and "TrafficLight" in o.name and o.bounding_box.extent.z > 2.0
            if not (light or signal):
                continue
            # A lamp's actor origin can sit away from its post; the box centre is the mast.
            p = o.bounding_box.location
            key = (round(p.x), round(p.y))
            kind = "signal" if signal else "lamp"
            if key not in out or kind == "signal":
                out[key] = dict(x=p.x, y=p.y, kind=kind, name=o.name[:40])
    return list(out.values())


def junctions(cmap):
    found = {}
    for a, b in cmap.get_topology():
        for wp in (a, b):
            if wp.is_junction:
                found[wp.get_junction().id] = wp.get_junction()
    rows = []
    for jid, j in sorted(found.items()):
        c = j.bounding_box.location
        headings = []
        for entry, _ in j.get_waypoints(carla.LaneType.Driving):
            headings.append(math.degrees(math.atan2(entry.transform.location.y - c.y,
                                                    entry.transform.location.x - c.x)) % 360)
        arms = []
        for h in sorted(headings):  # merge entries within 35 degrees into one arm
            if not arms or min(abs(h - arms[-1][-1]), 360 - abs(h - arms[-1][-1])) > 35:
                arms.append([h])
            else:
                arms[-1].append(h)
        if len(arms) > 1 and 360 - arms[-1][-1] + arms[0][0] <= 35:
            arms[0] = arms.pop() + arms[0]
        rows.append(dict(id=jid, x=c.x, y=c.y, arms=len(arms)))
    return rows


def vehicle_rows(world):
    rows = []
    for v in world.get_actors().filter("vehicle.*"):
        t, e = v.get_transform(), v.bounding_box.extent
        c = v.bounding_box.location
        rows.append((v.type_id, t.location.x, t.location.y, t.location.z, t.rotation.yaw,
                     e.x, e.y, e.z, c.z))
    return sorted(rows)


def spawn_lidars(world, poses):
    bp = world.get_blueprint_library().find("sensor.lidar.ray_cast")
    for k, v in LIDAR.items():
        bp.set_attribute(k, str(v))
    out = []
    for x, y, z, yaw, pitch in poses:
        q = queue.Queue()
        s = world.spawn_actor(bp, carla.Transform(carla.Location(x, y, z),
                                                  carla.Rotation(pitch=pitch, yaw=yaw)))
        s.listen(lambda data, q=q: q.put((data.frame, np.frombuffer(
            data.raw_data, dtype=np.float32).reshape(-1, 4).copy(), data.transform)))
        out.append((s, q))
    return out


def world_points(cloud, transform):
    m = np.array(transform.get_matrix())
    xyz = np.c_[cloud[:, :3], np.ones(len(cloud))]
    return (xyz @ m.T)[:, :3]


def in_box(points, row):
    _, x, y, z, yaw, ex, ey, ez, cz = row
    c, s = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    dx, dy = points[:, 0] - x, points[:, 1] - y
    lx, ly = c * dx + s * dy, -s * dx + c * dy
    return (np.abs(lx) <= ex + .1) & (np.abs(ly) <= ey + .1) & (np.abs(points[:, 2] - z - cz) <= ez + .1)


def replay(client, world, log, frames, poses):
    """Replay `frames` ticks with LiDARs at `poses`; return per-frame vehicles, cloud digests, timing."""
    lidars = spawn_lidars(world, poses)
    world.tick()
    for _, q in lidars:  # drop the warm-up sweep
        q.get(timeout=30)
    client.replay_file(str(log), 0.0, 0.0, 0)
    truth, digests, hits, seconds = [], [], [], []
    for _ in range(frames):
        t = time.perf_counter()
        frame = world.tick()
        clouds = []
        for _, q in lidars:
            f, cloud, tr = q.get(timeout=60)
            while f < frame:
                f, cloud, tr = q.get(timeout=60)
            clouds.append((cloud, tr))
        seconds.append(time.perf_counter() - t)
        rows = vehicle_rows(world)
        truth.append(rows)
        digests.append(hashlib.sha256(b"".join(c.tobytes() for c, _ in clouds)).hexdigest())
        merged = np.concatenate([world_points(c, tr) for c, tr in clouds]) if clouds else np.zeros((0, 3))
        hits.append([int(in_box(merged, r).sum()) for r in rows])
    client.stop_replayer(False)
    for s, _ in lidars:
        s.stop()
        s.destroy()
    world.tick()
    return truth, digests, hits, seconds


def main(out):
    result = dict(started=time.strftime("%F %T"), lidar=LIDAR, dt=DT)
    client = carla.Client("127.0.0.1", 2000)
    client.set_timeout(120.0)
    result.update(client=client.get_client_version(), server=client.get_server_version(),
                  maps=sorted(client.get_available_maps()))
    world = client.get_world()
    cmap = world.get_map()
    tm = client.get_trafficmanager(8000)
    tm.set_random_device_seed(11)
    result["map"] = cmap.name
    sts, jn = sites(world), junctions(cmap)
    for j in jn:
        j["sites_55m"] = sum(math.hypot(s["x"] - j["x"], s["y"] - j["y"]) <= 55 for s in sts)
    result.update(sites=len(sts), site_kinds=collections.Counter(s["kind"] for s in sts), junctions=jn)
    target = max((j for j in jn if j["arms"] in (3, 4)), key=lambda j: (j["sites_55m"], -j["id"]))
    result["junction"] = target
    near = sorted((s for s in sts if math.hypot(s["x"] - target["x"], s["y"] - target["y"]) <= 55),
                  key=lambda s: math.hypot(s["x"] - target["x"], s["y"] - target["y"]))
    poses = [(s["x"], s["y"], 5.0, math.degrees(math.atan2(target["y"] - s["y"], target["x"] - s["x"])),
              -10.0) for s in near]
    log = Path(out).with_suffix(".log").resolve()
    try:
        sync(world, tm, True)
        rng = np.random.default_rng(11)
        blueprints = sorted(world.get_blueprint_library().filter("vehicle.*"), key=lambda b: b.id)
        spawns = sorted(cmap.get_spawn_points(), key=lambda t: math.hypot(
            t.location.x - target["x"], t.location.y - target["y"]))[:60]
        batch = [carla.command.SpawnActor(blueprints[int(rng.integers(len(blueprints)))], t).then(
            carla.command.SetAutopilot(carla.command.FutureActor, True, 8000)) for t in spawns]
        ids = [r.actor_id for r in client.apply_batch_sync(batch, True) if not r.error]
        result["vehicles_spawned"] = len(ids)
        for _ in range(100):
            world.tick()
        client.start_recorder(str(log), False)
        recorded = []
        for _ in range(100):
            world.tick()
            recorded.append(vehicle_rows(world))
        client.stop_recorder()
        client.apply_batch_sync([carla.command.DestroyActor(i) for i in ids], True)
        world.tick()
        result["log_bytes"] = log.stat().st_size

        frames = 90
        a = replay(client, world, log, frames, poses[:4])
        b = replay(client, world, log, frames, poses[:4])
        result["replay_vehicle_counts"] = sorted(set(len(r) for r in a[0]))
        result["replays_identical_truth"] = a[0] == b[0]
        result["replays_identical_clouds"] = a[1] == b[1]
        # Replay against the live recording: best frame offset, then worst position error.
        best = None
        for off in range(0, 8):
            errs = []
            for k in range(5, frames - 8):
                live, rep = recorded[k + off], a[0][k]
                if len(live) != len(rep):
                    errs = None
                    break
                errs.append(max(math.hypot(p[1] - q[1], p[2] - q[2]) for p, q in zip(live, rep)))
            if errs and (best is None or max(errs) < best[1]):
                best = (off, max(errs))
        result["replay_vs_live"] = None if best is None else dict(frame_offset=best[0], max_xy_error_m=best[1])
        close, struck, counts = 0, 0, []
        for rows, hit in zip(a[0], a[2]):
            for r, h in zip(rows, hit):
                if math.hypot(r[1] - target["x"], r[2] - target["y"]) <= 30:
                    close += 1
                    struck += h > 0
                    counts.append(h)
        result["vehicles_within_30m"] = dict(vehicle_frames=close, with_points_in_box=int(struck),
                                             median_points=float(np.median(counts)) if counts else None)
        timing = {}
        for n in (1, 4, 8, 16, 32):
            if n > len(poses):
                break
            sec = replay(client, world, log, 40, poses[:n])[3][5:]
            timing[n] = dict(median_tick_s=float(np.median(sec)), per_lidar_ms=1000 * float(np.median(sec)) / n)
        result["timing"] = timing
        result["baseline_tick_s"] = float(np.median(replay(client, world, log, 40, [])[3][5:]))
        result["status"] = "complete"
    except BaseException as error:
        result.update(status="failed", error=repr(error))
        raise
    finally:
        try:
            sync(world, tm, False)
        finally:
            result["finished"] = time.strftime("%F %T")
            with open(out, "x") as stream:
                json.dump(result, stream, indent=2, default=dict)
                stream.write("\n")


def census(out, towns):
    """Count candidate junctions per town from geometry only; no traffic, sensors or outcomes."""
    client = carla.Client("127.0.0.1", 2000)
    client.set_timeout(300.0)
    rows = {}
    for town in towns:
        try:
            world = client.load_world(town)
            sts, jn = sites(world), junctions(world.get_map())
            for j in jn:
                j["sites_55m"] = sum(math.hypot(s["x"] - j["x"], s["y"] - j["y"]) <= 55 for s in sts)
            rows[town] = dict(sites=len(sts), kinds=collections.Counter(s["kind"] for s in sts),
                              junctions=len(jn), arms=collections.Counter(j["arms"] for j in jn),
                              eligible=sum(j["arms"] in (3, 4) and j["sites_55m"] >= 8 for j in jn),
                              detail=jn)
        except RuntimeError as error:
            rows[town] = dict(error=repr(error))
    with open(out, "x") as stream:
        json.dump(rows, stream, indent=2, default=dict)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out")
    parser.add_argument("--census", nargs="+", metavar="TOWN")
    args = parser.parse_args()
    census(args.out, args.census) if args.census else main(args.out)
