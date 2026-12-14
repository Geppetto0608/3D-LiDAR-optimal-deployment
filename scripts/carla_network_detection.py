"""Detection test of multi-tile designs on a corridor: recall inside junction tiles and on the links
between them, and whether a vehicle stays detected while it drives from one tile into the next.

capture:  own loopback CARLA server, road-only world of the site, Traffic Manager vehicles; records the
          sweeps of every sensor that appears in any listed design, in one drive, so designs are compared
          on identical traffic.
evaluate: fuses the sweeps of one design, runs the K=1..10 PointPillars model on 96 m windows that slide
          along the corridor, and scores each window only in its own strip.

  CARLA_PY -I -B scripts/carla_network_detection.py capture COVERAGE_DIR DESIGNS.json OUT_DIR --port 2910
  CUDA_VISIBLE_DEVICES=<uuid> PCDET_PY -I -B scripts/carla_network_detection.py evaluate OUT_DIR MODEL_DIR
"""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import sys
import time

import numpy as np

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
HALF, STRIDE, SCORE = 48., 2, .3
EDGE_FRAMES = 5  # frames before and after a tile boundary that must all be detected (1 s at 5 Hz)


def capture(cover_dir, designs_path, out, port, ticks, seed):
    import carla
    import carla_g0_probe as g0
    from carla_network_coverage import generate_world, server
    meta = json.loads((cover_dir / "measure.json").read_bytes())
    site_path = Path(meta["site"])
    spec = json.loads(site_path.read_bytes())
    designs = {k: v["ids"] for k, v in json.loads(designs_path.read_bytes())["designs"].items() if "ids" in v}
    ids = sorted({i for v in designs.values() for i in v})
    centres = np.array(meta["centres"])
    lo, hi = centres.min(0) - HALF, centres.max(0) + HALF
    out.mkdir(parents=True, exist_ok=False)
    (out / "frames").mkdir()
    with server(port, out / "server.log"):
        client = carla.Client("127.0.0.1", port)
        client.set_timeout(300.)
        xodr = (site_path.parent / spec["xodr"]).read_text()
        world, cmap = generate_world(client, xodr)
        z0 = cmap.get_waypoint(carla.Location(x=float(centres[0][0]), y=float(centres[0][1]))).transform.location.z
        tm = client.get_trafficmanager(port + 6000)
        tm.set_random_device_seed(seed)
        rng = np.random.default_rng(seed)
        spawns = []
        for wp in cmap.generate_waypoints(3.0):
            t = wp.transform
            if (not wp.is_junction and wp.lane_type == carla.LaneType.Driving
                    and lo[0] - 200 <= t.location.x <= hi[0] + 200
                    # 260 m keeps the ring of a generated corridor (250 m out); on a real map it leaves out far streets
                    and lo[1] - 260 <= t.location.y <= hi[1] + 260
                    and all(math.hypot(t.location.x - k.location.x, t.location.y - k.location.y) >= 9 for k in spawns)):
                spawns.append(carla.Transform(t.location + carla.Location(z=.3), t.rotation))
        bps = sorted([b for b in world.get_blueprint_library().filter("vehicle.*") if b.has_attribute("base_type")
                      and b.get_attribute("base_type").as_str() in ("car", "bus", "truck")], key=lambda b: b.id)
        g0.sync(world, tm, True)
        try:
            pick = rng.permutation(len(spawns))[:len(spawns) * 3 // 5]
            done = client.apply_batch_sync([carla.command.SpawnActor(bps[int(rng.integers(len(bps)))], spawns[i]).then(
                carla.command.SetAutopilot(carla.command.FutureActor, True, port + 6000)) for i in pick], True)
            actors = list(world.get_actors([r.actor_id for r in done if not r.error]))
            for _ in range(100):
                world.tick(30.)
            lidars = g0.spawn_lidars(world, [meta["poses"][i]["pose"] for i in ids])
            start = time.monotonic()
            saved = 0
            for tick in range(ticks + 1):
                frame = world.tick(60.)
                clouds = []
                for _, q in lidars:
                    f, cloud, transform = q.get(timeout=60)
                    while f < frame:
                        f, cloud, transform = q.get(timeout=60)
                    if tick and tick % STRIDE == 0:
                        p = g0.world_points(cloud, transform)
                        keep = ((p[:, 0] >= lo[0]) & (p[:, 0] < hi[0]) & (p[:, 1] >= lo[1]) & (p[:, 1] < hi[1])
                                & (p[:, 2] >= z0 - 4) & (p[:, 2] < z0 + 8))
                        # detector frame: x east, y flipped, z above the road
                        clouds.append(np.column_stack((p[keep, 0], -p[keep, 1], p[keep, 2] - z0, cloud[keep, 3])).astype(np.float32))
                if not tick or tick % STRIDE:
                    continue
                boxes, who = [], []
                snapshot = world.get_snapshot()
                for a in actors:
                    state = snapshot.find(a.id)
                    if state is None:  # removed by the simulator; a removed actor reports the world origin
                        continue
                    bb = a.bounding_box
                    m = np.asarray(state.get_transform().get_matrix()) @ np.asarray(
                        carla.Transform(bb.location, bb.rotation).get_matrix())
                    x, y, z = m[:3, 3]
                    if lo[0] <= x < hi[0] and lo[1] <= y < hi[1]:
                        boxes.append([x, -y, z - z0, 2 * bb.extent.x, 2 * bb.extent.y, 2 * bb.extent.z, math.atan2(-m[1, 0], m[0, 0])])
                        who.append(a.id)
                np.savez(out / "frames" / f"{saved:04d}.npz", points=np.concatenate(clouds),
                         sensor=np.concatenate([np.full(len(c), i, np.uint8) for i, c in enumerate(clouds)]),
                         boxes=np.asarray(boxes, np.float32).reshape(-1, 7), vehicles=np.asarray(who, np.int64))
                saved += 1
                alive = sum(snapshot.find(a.id) is not None for a in actors)
                first_alive = alive if saved == 1 else first_alive
            seconds = time.monotonic() - start
            for s, _ in lidars:
                s.stop()
                s.destroy()
            # The map is asked for again at the end: it must still be this site's road.
            if world.get_map().to_opendrive().encode("ascii", "ignore") != xodr.encode("ascii", "ignore"):
                raise RuntimeError("The server's map changed during the drive")
        finally:
            g0.sync(world, tm, False)
    (out / "capture.json").write_text(json.dumps(dict(
        coverage=str(cover_dir), link_band_m=meta.get("link_band_m"), designs_file=str(designs_path), designs=designs, sensor_ids=ids,
        centres=centres.tolist(), lo=[float(lo[0]), float(-hi[1])], hi=[float(hi[0]), float(-lo[1])],
        vehicles=len(actors), vehicles_present_first_frame=first_alive, vehicles_present_last_frame=alive, frames=saved, hz=10 / STRIDE, seed=seed, capture_seconds=seconds,
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()), indent=1) + "\n")
    print(json.dumps(dict(vehicles=len(actors), present_first=first_alive, present_last=alive, sensors=len(ids), frames=saved, capture_seconds=round(seconds, 1))))


def evaluate(out, model_dir):
    import torch
    from easydict import EasyDict
    import cumm.tensorview as tv
    from spconv.utils import Point2VoxelCPU3d
    from pcdet import models
    from pcdet.ops.iou3d_nms import iou3d_nms_utils
    from carla_pointpillars_train_k10 import ROI, SIZE, ap_allpoints, build, collate, sha
    cap = json.loads((out / "capture.json").read_bytes())
    meta = json.loads((model_dir / "model_config.json").read_bytes())
    model = build(EasyDict(meta["config"]), models)
    model.load_state_dict(torch.load(model_dir / "latest.pt", weights_only=True, map_location="cpu")["model_state"])
    model.eval()
    vox = Point2VoxelCPU3d(vsize_xyz=SIZE, coors_range_xyz=ROI, num_point_features=4,
                           max_num_points_per_voxel=meta["max_points_per_pillar"], max_num_voxels=meta["max_pillars"])
    lo, hi = np.array(cap["lo"]), np.array(cap["hi"])
    cy = (lo[1] + hi[1]) / 2
    service = None
    if cap.get("link_band_m") is not None:
        # Real map: vehicles and detections count only on the scored road area (within 2 m of a service cell).
        with np.load(Path(cap["coverage"]) / "coverage.npz") as f:
            cells = f["cells"]
        shape = np.ceil(hi - lo).astype(int)
        ix = np.clip(np.floor(np.column_stack((cells[:, 0], -cells[:, 1])) - lo).astype(int), 0, shape - 1)
        core = np.zeros(shape, bool)
        core[ix[:, 0], ix[:, 1]] = True
        padded = np.pad(core, 2)
        service = np.zeros(shape, bool)
        for dx in range(5):
            for dy in range(5):
                service |= padded[dx:dx + shape[0], dy:dy + shape[1]]

    def served(xy):
        if service is None:
            return np.ones(len(xy), bool)
        ix = np.floor(np.asarray(xy, np.float64).reshape(-1, 2) - lo).astype(int)
        ok = ((ix >= 0) & (ix < service.shape)).all(1)
        ok[ok] = service[ix[ok, 0], ix[ok, 1]]
        return ok
    count = max(1, math.ceil((hi[0] - lo[0] - 2 * HALF) / 64.) + 1)
    wx = np.linspace(lo[0] + HALF, hi[0] - HALF, count)          # window centres along the corridor
    edges = np.concatenate(([lo[0]], (wx[:-1] + wx[1:]) / 2, [hi[0]]))  # each window scores its own strip
    junction_x = sorted(c[0] for c in cap["centres"])

    def zone(x):
        return "junction" if any(abs(x - j) <= HALF for j in junction_x) else "link"
    frames = sorted((out / "frames").glob("*.npz"))
    result = dict(model=str(model_dir), checkpoint_sha256=sha(model_dir / "latest.pt"), windows=wx.tolist(),
                  frames=len(frames), hz=cap["hz"], score=SCORE, designs={})
    with torch.inference_mode():
        for name, ids in cap["designs"].items():
            index = np.array([cap["sensor_ids"].index(i) for i in ids])
            dets = collections.defaultdict(list)
            total = collections.Counter()
            hit = collections.Counter()
            false = 0
            seen = collections.defaultdict(list)  # vehicle -> [(frame, x, detected)]
            for number, path in enumerate(frames):
                with np.load(path) as f:
                    pts, sensor, boxes, who = f["points"], f["sensor"], f["boxes"], f["vehicles"]
                pts = pts[np.isin(sensor, index)]
                on_road = served(boxes[:, :2])
                boxes, who = boxes[on_road], who[on_road]
                batch, parts = [], []
                for k, x in enumerate(wx):
                    local = pts[(np.abs(pts[:, 0] - x) < HALF) & (np.abs(pts[:, 1] - cy) < HALF)].copy()
                    local[:, 0] -= x
                    local[:, 1] -= cy
                    if not len(local):
                        local = np.zeros((1, 4), np.float32)
                    v, c, n = vox.point_to_voxel(tv.from_numpy(np.ascontiguousarray(local)))
                    mine = (boxes[:, 0] >= edges[k]) & (boxes[:, 0] < edges[k + 1])
                    gt = boxes[mine].copy()
                    gt[:, 0] -= x
                    gt[:, 1] -= cy
                    batch.append((v.numpy().copy(), c.numpy().copy(), n.numpy().copy(), gt, np.zeros(len(gt)), len(ids)))
                    parts.append((x, who[mine], boxes[mine]))
                predicted, _ = model({k: v.cuda() if torch.is_tensor(v) else v for k, v in collate(batch).items()})
                for k, (p, (x, vehicles, world)) in enumerate(zip(predicted, parts)):
                    pb, ps = p["pred_boxes"], p["pred_scores"]
                    inside = ((pb[:, 0] + x >= edges[k]) & (pb[:, 0] + x < edges[k + 1])).cpu().numpy()
                    inside &= served(pb[:, :2].cpu().numpy() + (x, cy))
                    pb, scores = pb[torch.from_numpy(inside).to(pb.device)].contiguous(), ps.cpu().numpy()[inside].tolist()
                    gt = torch.from_numpy(batch[k][3]).cuda()
                    iou = iou3d_nms_utils.boxes_iou3d_gpu(pb, gt).cpu().numpy() if len(gt) and scores else None
                    used = {}
                    for a in sorted(range(len(scores)), key=lambda z: -scores[z]):
                        cand = [j for j in range(len(gt)) if j not in used and iou[a, j] >= .5]
                        j = max(cand, key=lambda j: iou[a, j]) if cand else None
                        z = zone(world[j][0]) if j is not None else zone(float(pb[a, 0]) + x)
                        if j is not None:
                            used[j] = scores[a]
                        dets[z].append((scores[a], j is not None))
                        dets["all"].append((scores[a], j is not None))
                        false += j is None and scores[a] >= SCORE
                    for j, vehicle in enumerate(vehicles):
                        z = zone(world[j][0])
                        ok = used.get(j, 0.) >= SCORE
                        total[z] += 1
                        total["all"] += 1
                        hit[z] += ok
                        hit["all"] += ok
                        seen[int(vehicle)].append((number, float(world[j][0]), ok))
            # continuity: longest run of missed frames per vehicle, and tile-boundary crossings without a miss
            longest, crossings, clean = [], 0, 0
            for track in seen.values():
                run = best = 0
                for _, _, ok in track:
                    run = 0 if ok else run + 1
                    best = max(best, run)
                longest.append(best / cap["hz"])
                for a in range(1, len(track)):
                    if track[a][0] == track[a - 1][0] + 1 and zone(track[a][1]) != zone(track[a - 1][1]):
                        window = [t for t in track if abs(t[0] - track[a][0]) <= EDGE_FRAMES]
                        if len(window) == 2 * EDGE_FRAMES + 1:
                            crossings += 1
                            clean += all(t[2] for t in window)
            result["designs"][name] = dict(
                sensors=len(ids), vehicle_frames=dict(total), recall={z: hit[z] / total[z] for z in total},
                ap50={z: ap_allpoints(dets[z], total[z]) for z in total}, false_positives=int(false),
                vehicles_tracked=len(longest), longest_miss_s=dict(zip(("median", "p90", "max"),
                                                                    np.percentile(longest, [50, 90, 100]).tolist())),
                boundary_crossings=crossings, crossings_without_miss=clean)
            r = result["designs"][name]
            print(name, "sensors", r["sensors"], "recall", {z: round(v, 3) for z, v in r["recall"].items()},
                  "AP", {z: round(v, 1) for z, v in r["ap50"].items()}, "longest miss s", r["longest_miss_s"],
                  "crossings", clean, "/", crossings, flush=True)
    with (out / "detection.json").open("x") as stream:
        json.dump(result, stream, indent=1)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("capture")
    one.add_argument("coverage", type=Path)
    one.add_argument("designs", type=Path)
    one.add_argument("out", type=Path)
    one.add_argument("--port", type=int, default=2910)
    one.add_argument("--ticks", type=int, default=600)
    one.add_argument("--seed", type=int, default=7101)
    two = sub.add_parser("evaluate")
    two.add_argument("out", type=Path)
    two.add_argument("model", type=Path)
    args = parser.parse_args()
    if args.command == "capture":
        capture(args.coverage, args.designs, args.out, args.port, args.ticks, args.seed)
    else:
        evaluate(args.out, args.model)
