"""Detection test of given sensor layouts (any K) on the stored G1 sweeps of the development junction.

No simulator is started: the point clouds of the listed poses are fused per tick and passed to a
trained PointPillars model. Scoring follows the G1 selector (vehicle 3D AP@0.5, centres inside the
road ROI, every ground-truth vehicle kept), reported per drive and pooled, plus recall at a fixed
score. By default the scoring area is also limited to +-46 m, inside the +-48 m square that the
stored sweeps cover; the G1 selector scored out to +-60 m, where no layout has any points. Parked map vehicles are added to the ground truth unless --no-parked is given.

  CUDA_VISIBLE_DEVICES=n ENV/venv/bin/python -I -B scripts/carla_layout_detection.py \
      G1_ROOT MODEL_DIR LAYOUTS.json OUT.json [--parked PARKED.json | --no-parked]

LAYOUTS.json: [{"name": "...", "ids": [pose ids]}, ...]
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
from carla_pointpillars_train_k10 import MIN_POINTS, ROI, SIZE, ap_allpoints, build, collate, points_in_boxes, sha

SCORE = .3


def read(path):
    return json.loads(path.read_bytes())


class Reader:
    def __init__(self, folder, i, counts):
        self.offset = np.cumsum([0] + counts)
        path = folder / f"p{i}.bin"
        if len(counts) != 200 or path.stat().st_size != self.offset[-1] * 16:
            raise ValueError(f"Invalid point stream {path}")
        self.data = np.memmap(path, dtype="<f4", mode="r").reshape(-1, 4)

    def __getitem__(self, tick):
        return self.data[self.offset[tick]:self.offset[tick + 1]]


def run(root, model_dir, layouts, out, parked, stride, limit):
    import torch
    from easydict import EasyDict
    from matplotlib.path import Path as PolygonPath
    import cumm.tensorview as tv
    from spconv.utils import Point2VoxelCPU3d
    from pcdet import models
    from pcdet.ops.iou3d_nms import iou3d_nms_utils

    meta = read(model_dir / "model_config.json")
    caps = (meta.get("max_points_per_pillar", 24), meta.get("max_pillars", 24000))
    model = build(EasyDict(meta["config"]), models)
    model.load_state_dict(torch.load(model_dir / "latest.pt", weights_only=True, map_location="cpu")["model_state"], strict=True)
    model.eval()
    vox = Point2VoxelCPU3d(vsize_xyz=SIZE, coors_range_xyz=ROI, num_point_features=4,
                           max_num_points_per_voxel=caps[0], max_num_voxels=caps[1])
    rings = [(PolygonPath(np.array(p["outer"])), [PolygonPath(np.array(h)) for h in p["holes"]])
             for p in read(root / "roi.json")]

    def inside(xy):
        mask = np.zeros(len(xy), bool)
        for exterior, holes in rings:
            inc = exterior.contains_points(xy)
            for h in holes:
                inc &= ~h.contains_points(xy)
            mask |= inc
        # The stored sweeps and the detector input end at +-48 m; the G1 road ROI reaches +-60 m.
        return mask & (np.abs(xy) < limit).all(1).reshape(len(xy))

    geo = read(root / "domain.json")
    origin = geo["origin"]
    static = np.array([[p["x"] - origin[0], -(p["y"] - origin[1]), p["z"] - origin[2], 2 * p["ex"], 2 * p["ey"], 2 * p["ez"],
                        -math.radians(p["yaw"])] for p in parked], np.float32).reshape(-1, 7)
    drives = list(range(len(read(root / "spec.json")["drives"])))
    labels, where = {}, {}
    for d in drives:
        frames = []
        for boxes in read(root / "jobs" / f"record{d}" / "labels.json"):
            boxes = np.concatenate((np.array(boxes, np.float32).reshape(-1, 7), static))
            frames.append(boxes[inside(boxes[:, :2])])
        labels[d] = frames
        for folder in sorted((root / "jobs").glob(f"d{d}b*")):
            receipt = read(folder / "receipt.json")
            for i in receipt["ids"]:
                where[(d, i)] = (folder, receipt["counts"][str(i)])
    result = dict(g1=str(root), model=str(model_dir), checkpoint_sha256=sha(model_dir / "latest.pt"),
                  max_points_per_pillar=caps[0], max_pillars=caps[1], parked_vehicles_in_gt=int(inside(static[:, :2]).sum()),
                  score_for_recall=SCORE, tick_stride=stride, scoring_half_width_m=limit, min_points=MIN_POINTS,
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), layouts=[])
    with torch.inference_mode():
        for layout in layouts:
            start = time.monotonic()
            pooled = dict(all=[], seen=[], gt=0, gt_seen=0, hit=0, false=0)
            per_drive = {}
            for d in drives:
                readers = [Reader(*((where[(d, i)][0], i, where[(d, i)][1]))) for i in layout["ids"]]
                row = dict(all=[], seen=[], gt=0, gt_seen=0, hit=0, false=0)
                ticks = list(range(0, 200, stride))
                for start_tick in range(0, len(ticks), 4):
                    batch = []
                    for tick in ticks[start_tick:start_tick + 4]:
                        pts = np.concatenate([np.asarray(r[tick]) for r in readers])
                        v, c, n = vox.point_to_voxel(tv.from_numpy(pts))
                        gt = labels[d][tick]
                        batch.append((v.numpy().copy(), c.numpy().copy(), n.numpy().copy(), gt,
                                      points_in_boxes(pts, gt), len(readers)))
                    inputs = collate(batch)
                    predicted, _ = model({k: v.cuda() if torch.is_tensor(v) else v for k, v in inputs.items()})
                    for p, (_, _, _, gt, count, _) in zip(predicted, batch):
                        boxes, scores = p["pred_boxes"], p["pred_scores"]
                        keep = torch.from_numpy(inside(boxes[:, :2].cpu().numpy())).to(boxes.device)
                        boxes, scores = boxes[keep].contiguous(), scores[keep].cpu().tolist()
                        seen = count >= MIN_POINTS
                        row["gt"] += len(gt)
                        row["gt_seen"] += int(seen.sum())
                        iou = (iou3d_nms_utils.boxes_iou3d_gpu(boxes, torch.from_numpy(gt).cuda()).cpu().numpy()
                               if len(gt) and scores else None)
                        used = set()
                        for a in sorted(range(len(scores)), key=lambda z: -scores[z]):
                            cand = [j for j in range(len(gt)) if j not in used and iou[a, j] >= .5]
                            j = max(cand, key=lambda j: iou[a, j]) if cand else None
                            if j is not None:
                                used.add(j)
                            row["all"].append((scores[a], j is not None))
                            if j is None or seen[j]:
                                row["seen"].append((scores[a], j is not None))
                            if scores[a] >= SCORE:
                                row["hit" if j is not None else "false"] += 1
                per_drive[d] = row
                for key in pooled:
                    pooled[key] += row[key]

            def summary(r):
                return dict(gt=r["gt"], gt_with_points=r["gt_seen"], ap50=ap_allpoints(r["all"], r["gt"]),
                            ap50_gt_with_points=ap_allpoints(r["seen"], r["gt_seen"]),
                            recall_at_score=r["hit"] / r["gt"] if r["gt"] else None, false_positives_at_score=r["false"])
            result["layouts"].append(dict(name=layout["name"], k=len(layout["ids"]), ids=layout["ids"],
                                          seconds=time.monotonic() - start, pooled=summary(pooled),
                                          drives={str(d): summary(r) for d, r in per_drive.items()}))
            print(json.dumps({k: v for k, v in result["layouts"][-1].items() if k in ("name", "k", "pooled")}), flush=True)
    with out.open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("g1", type=Path)
    parser.add_argument("model", type=Path)
    parser.add_argument("layouts", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--parked", type=Path)
    parser.add_argument("--no-parked", action="store_true")
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--limit", type=float, default=46., metavar="METRES",
                        help="score only centres within this half-width; use inf for the original G1 scoring area")
    args = parser.parse_args()
    if bool(args.parked) == args.no_parked:
        parser.error("Give exactly one of --parked FILE or --no-parked")
    run(args.g1, args.model, read(args.layouts), args.out, [] if args.no_parked else read(args.parked), args.stride, args.limit)
