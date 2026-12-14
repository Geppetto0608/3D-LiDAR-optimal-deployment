"""OpenPCDet PointPillars for fused inputs from 1 to 10 roadside LiDARs (Town10HD development).

Data come from carla_detector_collect_k10.py. Differences from carla_pointpillars_train.py:
no pillar truncation (65,536 pillars instead of 24,000), two anchor sizes taken from the training
boxes, training labels restricted to boxes with at least 5 points, rotation/flip/scale augmentation,
one-cycle learning rate, and validation reported per sensor count K.

  audit:     python scripts/carla_pointpillars_train_k10.py DATA --audit
  train:     CUDA_VISIBLE_DEVICES=n ENV/venv/bin/python -I -B -u scripts/carla_pointpillars_train_k10.py \
                 DATA OUT --upstream ENV/OpenPCDet --execute
  evaluate:  ... DATA OUT_JSON --upstream ENV/OpenPCDet --evaluate MODEL_DIR
"""
import argparse
import collections
import hashlib
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
from types import SimpleNamespace

import numpy as np

ROI = [-48., -48., -4., 48., 48., 8.]
SIZE = [.375, .375, 12.]
PIN = "233f849829b6ac19afb8af8837a0246890908755"
MAX_PILLARS, MAX_POINTS, MIN_POINTS = 65536, 32, 5
DEVELOPMENT_JUNCTION = 189
LARGE_LENGTH = 6.  # metres; splits the two anchor sizes


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def index(data):
    """Samples per split as (path, k, sha256); checks shard status and junction/drive separation."""
    groups = {"train": [], "val": []}
    junctions = {k: set() for k in groups}
    seeds, shards, collector = set(), {}, set()
    for manifest in sorted(data.glob("*/manifest.json")):
        m = json.loads(manifest.read_bytes())
        if m["status"] != "complete" or m["town"] != "Town10HD_Opt" or m["roi"] != ROI:
            raise ValueError(f"Wrong or incomplete shard: {manifest.parent.name}")
        shards[manifest.parent.name] = sha(manifest)
        collector.add(m["collector_sha256"])
        for d in m["drives"]:
            junctions[d["split"]].add(d["junction"])
            if d["seed"] in seeds:
                raise ValueError("Repeated drive")
            seeds.add(d["seed"])
            for layout in d["layouts"]:
                if len(layout["poses"]) != layout["k"]:
                    raise ValueError("Layout size mismatch")
                for s in layout["samples"]:
                    groups[d["split"]].append((manifest.parent / "samples" / (s["id"] + ".npz"), layout["k"], s["sha256"]))
    if (not groups["train"] or not groups["val"] or junctions["train"] & junctions["val"]
            or DEVELOPMENT_JUNCTION in junctions["train"] | junctions["val"] or len(collector) != 1):
        raise ValueError("Splits must be non-empty, junction-disjoint, from one collector, without the development junction")
    return groups, shards, {k: sorted(v) for k, v in junctions.items()}


def points_in_boxes(pts, boxes, margin=.1):
    out = np.zeros(len(boxes), dtype=np.int64)
    for i, (x, y, z, l, w, h, yaw) in enumerate(boxes[:, :7]):
        near = (np.abs(pts[:, 0] - x) <= l) & (np.abs(pts[:, 1] - y) <= l)
        p = pts[near]
        dx, dy = p[:, 0] - x, p[:, 1] - y
        co, si = math.cos(yaw), math.sin(yaw)
        out[i] = int(((np.abs(co * dx + si * dy) <= l / 2 + margin) & (np.abs(-si * dx + co * dy) <= w / 2 + margin)
                      & (np.abs(p[:, 2] - z) <= h / 2 + margin)).sum())
    return out


def _audit_one(item):
    path, k, digest = item
    if sha(path) != digest:
        raise ValueError(f"Changed sample: {path}")
    with np.load(path, allow_pickle=False) as f:
        pts, boxes, sensor, parked = f["points"], f["boxes"], f["sensor"], int(f["parked"])
    if (pts.ndim != 2 or pts.shape[1] != 4 or not len(pts) or boxes.ndim != 2 or boxes.shape[1] != 7
            or len(sensor) != len(pts) or len(np.unique(sensor)) > k or not np.isfinite(pts).all()
            or not np.isfinite(boxes).all() or not (boxes[:, 3:6] > 0).all() or (np.abs(pts[:, :2]) > 48.).any()
            or (pts[:, 2] < -4.).any() or (pts[:, 2] > 8.).any()):  # float32 storage can round onto the bound
        raise ValueError(f"Invalid sample: {path}")
    n = points_in_boxes(pts, boxes)
    pillars = len(np.unique(np.floor((pts[:, :2] + 48.) / SIZE[0]).astype(np.int32), axis=0))
    return k, len(pts), pillars, boxes[:, 3:6].tolist(), (n >= MIN_POINTS).tolist(), parked


def audit(data):
    from multiprocessing import Pool
    groups, shards, junctions = index(data)
    report = dict(status="complete", shards=shards, junctions=junctions, min_points=MIN_POINTS, splits={})
    for split, items in groups.items():
        with Pool(8) as pool:
            rows = pool.map(_audit_one, items, chunksize=16)
        by_k = collections.defaultdict(lambda: collections.Counter())
        sizes = []
        for k, pts, pillars, dims, seen, parked in rows:
            c = by_k[k]
            c.update(frames=1, points=pts, boxes=len(dims), boxes_with_points=sum(seen), parked_boxes=parked,
                     parked_with_points=sum(seen[len(seen) - parked:]) if parked else 0)
            c["max_pillars"] = max(c["max_pillars"], pillars)
            sizes += dims
        sizes = np.asarray(sizes)
        large = sizes[:, 0] >= LARGE_LENGTH
        report["splits"][split] = dict(
            frames=len(rows), by_k={str(k): dict(by_k[k]) for k in sorted(by_k)},
            box_count=len(sizes), large_share=float(large.mean()),
            median_size_small=np.median(sizes[~large], axis=0).round(3).tolist(),
            median_size_large=np.median(sizes[large], axis=0).round(3).tolist() if large.any() else None)
    save(data / "audit.json", report)
    return report


class Clouds:
    def __init__(self, items, train, max_pillars=MAX_PILLARS, max_points=MAX_POINTS):
        self.items, self.train, self.caps, self.vox = items, train, (max_points, max_pillars), None

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        import cumm.tensorview as tv
        from spconv.utils import Point2VoxelCPU3d
        if self.vox is None:
            self.vox = Point2VoxelCPU3d(vsize_xyz=SIZE, coors_range_xyz=ROI, num_point_features=4,
                                        max_num_points_per_voxel=self.caps[0], max_num_voxels=self.caps[1])
        path, k, _ = self.items[i]
        with np.load(path, allow_pickle=False) as f:
            pts, box = f["points"], f["boxes"]
        count = points_in_boxes(pts, box)
        if self.train:
            box = box[count >= MIN_POINTS]
            count = count[count >= MIN_POINTS]
            angle = random.uniform(0, 2 * math.pi)
            co, si = math.cos(angle), math.sin(angle)
            rot = np.array([[co, si], [-si, co]], dtype=np.float32)  # row vectors: counter-clockwise turn
            pts[:, :2] = pts[:, :2] @ rot
            box[:, :2] = box[:, :2] @ rot
            box[:, 6] += angle
            if random.random() < .5:
                pts[:, 1] *= -1
                box[:, 1] *= -1
                box[:, 6] *= -1
            scale = random.uniform(.95, 1.05)
            pts[:, :3] *= scale
            box[:, :6] *= scale
            box[:, 6] = (box[:, 6] + np.pi) % (2 * np.pi) - np.pi
            pts = pts[(np.abs(pts[:, :2]) < 48.).all(1) & (pts[:, 2] >= -4.) & (pts[:, 2] < 8.)]
            keep = (np.abs(box[:, :2]) < 48.).all(1)
            box, count = box[keep], count[keep]
            np.random.shuffle(pts)
        v, c, n = self.vox.point_to_voxel(tv.from_numpy(np.ascontiguousarray(pts)))
        return v.numpy().copy(), c.numpy().copy(), n.numpy().copy(), box, count, k


def collate(rows):
    import torch
    v, c, n, gt, count, k = zip(*rows)
    boxes = np.zeros((len(gt), max(1, max(map(len, gt))), 8), dtype=np.float32)
    for i, b in enumerate(gt):
        boxes[i, :len(b), :7] = b
        boxes[i, :len(b), 7] = 1
    return dict(voxels=torch.from_numpy(np.concatenate(v)), voxel_num_points=torch.from_numpy(np.concatenate(n)),
                voxel_coords=torch.from_numpy(np.concatenate([np.pad(a, ((0, 0), (1, 0)), constant_values=i)
                                                              for i, a in enumerate(c)])),
                gt_boxes=torch.from_numpy(boxes), batch_size=len(gt), gt_points=list(count), sensors=list(k))


def ap_allpoints(hits, total):
    """hits: iterable of (score, is_true_positive). All-points interpolated AP in percent."""
    if not total:
        return None
    tp = np.array([ok for _, ok in sorted(hits, key=lambda z: -z[0])], dtype=float)
    if not len(tp):
        return 0.
    precision = np.cumsum(tp) / np.arange(1, len(tp) + 1)
    return float(100 * np.sum(tp * np.maximum.accumulate(precision[::-1])[::-1]) / total)


def build(cfg, pcdet_models):
    descriptor = SimpleNamespace(class_names=["Vehicle"], point_feature_encoder=SimpleNamespace(num_point_features=4),
                                 grid_size=np.array([256, 256, 1]), voxel_size=np.array(SIZE),
                                 point_cloud_range=np.array(ROI), depth_downsample_factor=1)
    return pcdet_models.build_network(cfg, 1, descriptor).cuda()


def evaluate(model, loader):
    """Vehicle 3D AP@0.5 on every GT box, and on GT boxes with >= MIN_POINTS points, overall and per K."""
    import torch
    from pcdet.ops.iou3d_nms import iou3d_nms_utils
    model.eval()
    rows = collections.defaultdict(lambda: dict(all=[], seen=[], total=0, total_seen=0, frames=0))
    with torch.no_grad():
        for batch in loader:
            gpu = {k: v.cuda(non_blocking=True) if torch.is_tensor(v) else v for k, v in batch.items()}
            predicted, _ = model(gpu)
            for p, g, count, k in zip(predicted, gpu["gt_boxes"], batch["gt_points"], batch["sensors"]):
                gt = g[g[:, 7] > 0, :7].contiguous()
                seen = np.asarray(count) >= MIN_POINTS
                scores = p["pred_scores"].cpu().tolist()
                iou = (iou3d_nms_utils.boxes_iou3d_gpu(p["pred_boxes"].contiguous(), gt).cpu().numpy()
                       if len(gt) and scores else None)
                used = set()
                for key in (k, "all"):
                    rows[key]["total"] += len(gt)
                    rows[key]["total_seen"] += int(seen.sum())
                    rows[key]["frames"] += 1
                for i in sorted(range(len(scores)), key=lambda z: -scores[z]):
                    cand = [j for j in range(len(gt)) if j not in used and iou[i, j] >= .5]
                    j = max(cand, key=lambda j: iou[i, j]) if cand else None
                    if j is not None:
                        used.add(j)
                    for key in (k, "all"):
                        rows[key]["all"].append((scores[i], j is not None))
                        if j is None or seen[j]:  # a hit on a box without points is neither TP nor FP here
                            rows[key]["seen"].append((scores[i], j is not None))
    return {str(key): dict(frames=r["frames"], gt=r["total"], gt_with_points=r["total_seen"],
                           ap50=ap_allpoints(r["all"], r["total"]),
                           ap50_gt_with_points=ap_allpoints(r["seen"], r["total_seen"]))
            for key, r in sorted(rows.items(), key=lambda z: (z[0] == "all", z[0] if z[0] != "all" else 0))}


def loaders(groups, batch, caps=(MAX_PILLARS, MAX_POINTS)):
    import torch

    def make(split):
        return torch.utils.data.DataLoader(Clouds(groups[split], split == "train", *caps), batch_size=batch,
                                           shuffle=split == "train", num_workers=10, collate_fn=collate,
                                           pin_memory=True, persistent_workers=True, drop_last=split == "train")
    return make


def checked(data, upstream):
    import pcdet
    groups, shards, junctions = index(data)
    report = json.loads((data / "audit.json").read_bytes())
    if report["status"] != "complete" or report["shards"] != shards:
        raise ValueError("Dataset audit missing or stale")
    commit = subprocess.check_output(["git", "-C", str(upstream), "rev-parse", "HEAD"], text=True).strip()
    if commit != PIN or PIN[:7] not in pcdet.__version__:
        raise ValueError("Unpinned OpenPCDet model")
    return groups, shards, junctions, report


def train(data, out, upstream, epochs, batch):
    out.mkdir(parents=True, exist_ok=False)
    state = dict(status="initializing", epochs_requested=epochs, steps=0, history=[], validation=[], seed=487,
                 trainer=sha(Path(__file__)))
    save(out / "manifest.json", state)
    try:
        import torch
        import yaml
        from easydict import EasyDict
        from pcdet import models
        import pcdet
        groups, shards, junctions, report = checked(data, upstream)
        state.update(pcdet=pcdet.__version__, torch=torch.__version__, cuda=torch.version.cuda, shards=shards,
                     junctions=junctions, audit_sha256=sha(data / "audit.json"))
        (out / "packages.txt").write_bytes(subprocess.check_output([sys.executable, "-I", "-m", "pip", "freeze"]))
        if not torch.cuda.is_available() or torch.cuda.device_count() != 1:
            raise ValueError("Choose exactly one free CUDA GPU using CUDA_VISIBLE_DEVICES")
        random.seed(487)
        np.random.seed(487)
        torch.manual_seed(487)
        cfg = EasyDict(yaml.safe_load((upstream / "tools/cfgs/kitti_models/pointpillar.yaml").read_text())["MODEL"])
        stats = report["splits"]["train"]
        anchor = cfg.DENSE_HEAD.ANCHOR_GENERATOR_CONFIG[0]
        anchor.update(class_name="Vehicle", anchor_bottom_heights=[0.],
                      anchor_sizes=[s for s in (stats["median_size_small"], stats["median_size_large"]) if s])
        cfg.DENSE_HEAD.ANCHOR_GENERATOR_CONFIG = [anchor]
        cfg.POST_PROCESSING.SCORE_THRESH = .02
        cfg.POST_PROCESSING.NMS_CONFIG.NMS_THRESH = .1
        save(out / "model_config.json", dict(
            config=cfg, roi=ROI, voxel_size=SIZE, max_pillars=MAX_PILLARS, max_points_per_pillar=MAX_POINTS,
            train_min_points_in_box=MIN_POINTS, optimizer="AdamW", schedule="OneCycle max_lr 0.003, 40% warm-up",
            weight_decay=.01, batch_size=batch, epochs=epochs,
            augmentation="uniform rotation, flip, scale 0.95-1.05, point shuffle"))
        model = build(cfg, models)
        make = loaders(groups, batch)
        train_loader, val_loader = make("train"), make("val")
        total = epochs * len(train_loader)
        opt = torch.optim.AdamW(model.parameters(), lr=.0003, weight_decay=.01, betas=(.9, .99))
        sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=.003, total_steps=total, pct_start=.4, div_factor=10)
        state.update(status="training", train_frames=len(groups["train"]), val_frames=len(groups["val"]),
                     steps_planned=total, gpu=torch.cuda.get_device_name(),
                     gpu_visible=os.environ.get("CUDA_VISIBLE_DEVICES"), commit=PIN,
                     model_config_sha256=sha(out / "model_config.json"))
        save(out / "manifest.json", state)
        param = next(model.parameters())
        original = param.detach().clone()
        for epoch in range(1, epochs + 1):
            model.train()
            losses = []
            for b in train_loader:
                opt.zero_grad(set_to_none=True)
                ret, _, _ = model({k: v.cuda(non_blocking=True) if torch.is_tensor(v) else v for k, v in b.items()})
                loss = ret["loss"].mean()
                if not torch.isfinite(loss):
                    raise ValueError("Nonfinite loss")
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 10, error_if_nonfinite=True)
                opt.step()
                sched.step()
                model.update_global_step()
                losses.append(loss.item())
                state["steps"] += 1
                if state["steps"] == 1:
                    state["verified_gpu_update"] = not torch.equal(original, param.detach())
                    if not state["verified_gpu_update"]:
                        raise ValueError("First GPU step did not change weights")
                    print(json.dumps(dict(event="first_gpu_update", gpu=state["gpu"], loss=losses[-1])), flush=True)
            state["history"].append(dict(epoch=epoch, mean_train_loss=float(np.mean(losses))))
            tmp = out / "checkpoint.tmp"
            torch.save(dict(model_state=model.state_dict(), epoch=epoch, steps=state["steps"],
                            model_config_sha256=state["model_config_sha256"]), tmp)
            tmp.replace(out / "latest.pt")
            if epoch % 5 == 0 or epoch == epochs:
                result = evaluate(model, val_loader)
                state["validation"].append(dict(epoch=epoch, **result["all"]))
                if epoch == epochs:
                    state["final_validation_by_k"] = result
            save(out / "manifest.json", state)
            print(json.dumps(dict(steps=state["steps"], **state["history"][-1],
                                  val=state["validation"][-1] if epoch % 5 == 0 or epoch == epochs else None)), flush=True)
        # The reported model is the last epoch, not the best validation epoch.
        state.update(status="complete", final_checkpoint_sha256=sha(out / "latest.pt"))
    except BaseException as exc:
        state.update(status="failed", error=repr(exc))
        raise
    finally:
        save(out / "manifest.json", state)
        print(json.dumps({k: v for k, v in state.items() if k in ("status", "steps", "error")}), flush=True)


def evaluate_saved(data, report_path, upstream, model_dir):
    """Score an existing checkpoint (either trainer) on this dataset's validation split."""
    import torch
    from easydict import EasyDict
    from pcdet import models
    groups, shards, _, _ = checked(data, upstream)
    meta = json.loads((model_dir / "model_config.json").read_bytes())
    caps = (meta.get("max_pillars", 24000), meta.get("max_points_per_pillar", 24))
    model = build(EasyDict(meta["config"]), models)
    model.load_state_dict(torch.load(model_dir / "latest.pt", map_location="cuda")["model_state"])
    result = evaluate(model, loaders(groups, 4, caps)("val"))
    with report_path.open("x") as f:
        json.dump(dict(model=str(model_dir), checkpoint_sha256=sha(model_dir / "latest.pt"), shards=shards,
                       max_pillars=caps[0], max_points_per_pillar=caps[1], validation_by_k=result), f, indent=2)
        f.write("\n")
    print(json.dumps(result, indent=1))


def evaluate_shards(shards, report_path, model_dir):
    """Score a checkpoint on whole shards from any site (no split rules): used for transfer checks."""
    import torch
    from easydict import EasyDict
    from pcdet import models
    items, digests = [], {}
    for shard in shards:
        m = json.loads((shard / "manifest.json").read_bytes())
        if m["status"] != "complete" or m["roi"] != ROI:
            raise ValueError(f"Wrong or incomplete shard: {shard}")
        digests[str(shard)] = sha(shard / "manifest.json")
        for d in m["drives"]:
            for layout in d["layouts"]:
                for sample in layout["samples"]:
                    path = shard / "samples" / (sample["id"] + ".npz")
                    if sha(path) != sample["sha256"]:
                        raise ValueError(f"Changed sample: {path}")
                    items.append((path, layout["k"], sample["sha256"]))
    meta = json.loads((model_dir / "model_config.json").read_bytes())
    caps = (meta.get("max_pillars", 24000), meta.get("max_points_per_pillar", 24))
    model = build(EasyDict(meta["config"]), models)
    model.load_state_dict(torch.load(model_dir / "latest.pt", map_location="cuda")["model_state"])
    result = evaluate(model, loaders({"val": items}, 4, caps)("val"))
    with report_path.open("x") as f:
        json.dump(dict(model=str(model_dir), checkpoint_sha256=sha(model_dir / "latest.pt"), shards=digests,
                       frames=len(items), by_k=result), f, indent=2)
        f.write("\n")
    print(json.dumps({k: (round(v["ap50"], 1), round(v["ap50_gt_with_points"], 1), v["gt"], v["gt_with_points"])
                      for k, v in result.items()}))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dataset", type=Path)
    p.add_argument("out", type=Path, nargs="?")
    p.add_argument("--upstream", type=Path)
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--batch", type=int, default=8)
    p.add_argument("--audit", action="store_true")
    p.add_argument("--evaluate", type=Path, metavar="MODEL_DIR")
    p.add_argument("--execute", action="store_true")
    p.add_argument("--shards", type=Path, nargs="+", help="with --evaluate: score these shard folders; DATASET is the report path")
    a = p.parse_args()
    if a.shards:
        evaluate_shards(a.shards, a.dataset, a.evaluate)
    elif a.audit:
        print(json.dumps(audit(a.dataset), indent=1))
    elif a.evaluate:
        evaluate_saved(a.dataset, a.out, a.upstream, a.evaluate)
    elif a.execute:
        train(a.dataset, a.out, a.upstream, a.epochs, a.batch)
    else:
        print("Plan only: PointPillars for K=1..10 fused inputs, one GPU, last-epoch model. No training.")
