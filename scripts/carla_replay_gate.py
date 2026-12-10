"""Town10HD only: compare the first replay in two fresh processes, with 1 vs 4 LiDARs."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
FRAMES, PAD, SEED = 200, 5, 11
TOWN, JUNCTION = "Carla/Maps/Town10HD_Opt", 189


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    with path.open("x") as f:
        json.dump(obj, f, indent=2, allow_nan=False)
        f.write("\n")


def truth(world):
    rows = []
    for v in world.get_actors().filter("vehicle.*"):
        t = v.get_transform()
        p, r = t.location, t.rotation
        rows.append((v.type_id, p.x, p.y, p.z, r.pitch, r.yaw, r.roll))
    # Replay actor IDs can depend on how many sensors were spawned first.
    return sorted(rows)


def truth_sha(rows):
    return digest(json.dumps(rows, separators=(",", ":"), allow_nan=False).encode())


def record(carla, g0, np, client, world, root):
    cmap = world.get_map()
    junction = next(j for j in g0.junctions(cmap) if j["id"] == JUNCTION)
    def distance(x, y):
        return math.hypot(x-junction["x"], y-junction["y"])
    sites = sorted(g0.sites(world), key=lambda s: (distance(s["x"], s["y"]), s["x"], s["y"]))
    poses = []
    for s in sites:
        x, y = s["x"], s["y"]
        if distance(x, y) <= 55 and all(math.hypot(x-a, y-b) >= 4 for a,b,*_ in poses):
            poses.append([x, y, 5., math.degrees(math.atan2(junction["y"]-y,junction["x"]-x)), -10.])
        if len(poses) == 4:
            break
    if len(poses) != 4:
        raise ValueError("Insufficient distinct mounting sites")
    rng = np.random.default_rng(SEED)
    bps = sorted(world.get_blueprint_library().filter("vehicle.*"), key=lambda b: b.id)
    spawns = sorted(cmap.get_spawn_points(), key=lambda t: distance(t.location.x,t.location.y))[:60]
    cmds = [carla.command.SpawnActor(bps[int(rng.integers(len(bps)))], t).then(
        carla.command.SetAutopilot(carla.command.FutureActor, True, 8620)) for t in spawns]
    responses = client.apply_batch_sync(cmds, True)
    errors = [r.error for r in responses if r.error]
    if len(spawns) != 60 or errors:
        raise RuntimeError(f"Spawned fewer than 60 vehicles: {errors}")
    for _ in range(100):
        world.tick(30.)
    log = root / "drive.log"
    if log.exists():
        raise FileExistsError(log)
    client.start_recorder(str(log), False)
    live = []
    try:
        for _ in range(PAD + FRAMES + PAD):
            world.tick(30.)
            rows = truth(world)
            if len(rows) != 60:
                raise ValueError(f"Live traffic count changed to {len(rows)}")
            live.append(rows)
    finally:
        client.stop_recorder()
    save(root / "live_truth.json", live)
    return dict(poses=poses, log_sha256=digest(log.read_bytes()), live_sha256=digest((root/"live_truth.json").read_bytes()),
                traffic_seed=SEED, warmup=100, recorded_ticks=len(live), vehicle_count=60,
                junction=junction, sensor=g0.LIDAR, fixed_delta_seconds=g0.DT)


def sweep(q, frame):
    observed, cloud, tr = q.get(timeout=30)
    if observed != frame:
        raise ValueError(f"Sensor frame {observed}, expected {frame}")
    return cloud, tr


def replay(g0, np, client, world, root, n):
    meta = read(root/"record.json")
    log = root/"drive.log"
    if (meta["status"] != "complete" or meta["log_sha256"] != digest(log.read_bytes())
            or meta["sensor"] != g0.LIDAR or meta["fixed_delta_seconds"] != g0.DT):
        raise ValueError("Recording or settings mismatch")
    poses = meta["poses"][:n]
    sensors = g0.spawn_lidars(world, poses)
    frames = []
    try:
        warm = world.tick(30.)
        for _, q in sensors:
            sweep(q, warm)
        client.replay_file(str(log), 0., 0., 0)
        prev = None
        for i in range(PAD + FRAMES):
            frame = world.tick(30.)
            if prev is not None and frame != prev+1:
                raise ValueError("Nonconsecutive world ticks")
            prev = frame
            captures = [sweep(q, frame) for _, q in sensors]
            if i < PAD:
                continue
            clouds = [c for c, _ in captures]
            if not all(len(c) and np.isfinite(c).all() for c in clouds):
                raise ValueError(f"Empty or nonfinite sensor sweep at tick {i}")
            cloud, tr = captures[0]
            vox = np.unique(np.floor(cloud[:,:3].astype("float64")/.05).astype("<i4"),axis=0)
            rows = truth(world)
            frames.append(dict(tick=i, world_frame=frame, counts=[len(c) for c in clouds],
                               anchor_matrix=tr.get_matrix(), anchor_raw=digest(cloud.tobytes()),
                               anchor_voxel=digest(vox.tobytes()), voxel_count=len(vox),
                               vehicles=len(rows), truth=truth_sha(rows)))
    finally:
        for sensor, _ in sensors:
            sensor.stop()
            sensor.destroy()
        client.stop_replayer(False)
    return dict(log_sha256=meta["log_sha256"], poses=poses, sensor=g0.LIDAR, frames=frames)


def stage(out, name):
    import carla
    import numpy as np
    sys.path.insert(0, str(HERE))
    import carla_g0_probe as g0
    client = carla.Client("127.0.0.1",2620)
    client.set_timeout(60.)
    world = client.get_world()
    if world.get_map().name != TOWN or world.get_actors().filter("vehicle.*"):
        raise ValueError("Requires empty, dedicated Town10HD_Opt")
    tm = client.get_trafficmanager(8620)
    g0.sync(world, tm, True)
    tm.set_random_device_seed(SEED)
    data = (record(carla, g0, np, client, world, out.parent) if name == "record" else
            replay(g0, np, client, world, out.parent, {"single":1,"batch":4}[name]))
    save(out, dict(status="complete", stage=name, town=TOWN, server=client.get_server_version(), **data))


def compare(root):
    rec, a, b = (read(root/f"{s}.json") for s in ("record","single","batch"))
    live_file = root/"live_truth.json"
    if (not all(r["status"] == "complete" and r["town"] == TOWN and r["server"] == rec["server"]
                for r in (rec,a,b))
            or not rec["log_sha256"] == a["log_sha256"] == b["log_sha256"] == digest((root/"drive.log").read_bytes())
            or rec["live_sha256"] != digest(live_file.read_bytes())
            or not rec["sensor"] == a["sensor"] == b["sensor"]
            or a["poses"] != rec["poses"][:1] or b["poses"] != rec["poses"]
            or len(b["poses"]) != 4):
        raise ValueError("Inconsistent provenance across passes")
    live = read(live_file)
    ticks = list(range(PAD, PAD+FRAMES))
    if (len(live) != FRAMES + 2*PAD or
            any([f["tick"] for f in run["frames"]] != ticks for run in (a,b))):
        raise ValueError("Incomplete or misaligned receipt")
    counts, first = Counter(), {}
    for x,y in zip(a["frames"], b["frames"], strict=True):
        i=x["tick"]
        checks=dict(fleet=x["vehicles"]==y["vehicles"]==rec["vehicle_count"],
                    traffic=x["truth"]==y["truth"], mount=x["anchor_matrix"]==y["anchor_matrix"],
                    voxel=x["anchor_voxel"]==y["anchor_voxel"], raw=x["anchor_raw"]==y["anchor_raw"],
                    live_single=truth_sha(live[i])==x["truth"], live_batch=truth_sha(live[i])==y["truth"])
        for k, ok in checks.items():
            counts[k] += int(ok)
            if not ok:
                first.setdefault(k,i)
    distinct = [len({f["truth"] for f in r["frames"]}) for r in (a,b)]
    passed = all(counts[k]==FRAMES for k in ("fleet","traffic","mount","voxel")) and min(distinct)>1
    return dict(status="passed" if passed else "failed_gate", frames=FRAMES, equal_frames=counts,
                first_unequal_record_tick=first, distinct_traffic_frames=distinct,
                live_truth_note="Exact original/replay transform hashes at preselected offset 0; diagnostic.",
                next_gate="awaiting_review" if passed else "blocked")


def run(root):
    root.mkdir(exist_ok=False)
    started = time.monotonic()
    timers = {}
    result = dict(status="execution_error", first_tick=PAD, frames=FRAMES, voxel_m=.05,
                  script_hashes={n:digest((HERE/n).read_bytes()) for n in
                                 ("carla_replay_gate.py","carla_detector_session.sh","carla_g0_probe.py")})
    try:
        for s in ("record","single","batch"):
            t = time.monotonic()
            with (root/f"{s}.client.log").open("x") as stream:
                subprocess.run(["bash",str(HERE/"carla_detector_session.sh"),str(root/f"{s}.json"),f"gate-{s}"],
                               stdout=stream,stderr=subprocess.STDOUT,check=True)
            timers[s] = time.monotonic()-t
        result.update(compare(root))
    except BaseException as exc:
        result.update(error=repr(exc), next_gate="blocked")
        raise
    finally:
        result.update(session_seconds=timers,wall_seconds=time.monotonic()-started)
        save(root/"result.json", result)
    return 0 if result["status"]=="passed" else 2


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out",type=Path)
    g=p.add_mutually_exclusive_group()
    g.add_argument("--execute",action="store_true")
    g.add_argument("--stage",choices=["record","single","batch"],help=argparse.SUPPRESS)
    args=p.parse_args()
    out=args.out.resolve()
    if args.stage:
        stage(out,args.stage)
    elif args.execute:
        sys.exit(run(out))
    else:
        print(f"PLAN: {TOWN}/{JUNCTION}, 60 vehicles, fresh record + single + batch(4), "
              f"{FRAMES} matched ticks, noise_seed=7, voxel=0.05 m. Output: {out}. No execution.")
