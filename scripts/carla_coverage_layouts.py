"""Coverage-only layouts for K=1..10 at the CARLA development junction. No detector is read.

Coverage is measured, not nominal: a 1 m road cell counts as covered by a pose when that pose's
stored LiDAR sweeps (G1 capture, drive 0) put points in the cell in most of the sampled frames,
so buildings, poles and terrain are accounted for. Layouts maximise the number of covered road
cells for each K (Gurobi), with one sensor per pole and at least 4 m between poles.

  python scripts/carla_coverage_layouts.py G1_ROOT OUT_DIR            # coverage matrix + K=1..10 optimum
  python scripts/carla_coverage_layouts.py G1_ROOT OUT_DIR --band 0.2 0.3   # add an overlap-share band
"""
import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path
import time

import numpy as np

FRAMES = (0, 50, 100, 150, 199)
MAJORITY = 3
CELL = 1.0
LIMIT = 48.
Z_RANGE = (-1., 3.)
DENSE = 5.  # mean points per cell for the stricter "dense" coverage


def read(path):
    return json.loads(path.read_bytes())


def cells(root):
    """Centres of 1 m cells inside the road ROI and inside the detector square."""
    from matplotlib.path import Path as PolygonPath
    n = int(2 * LIMIT / CELL)
    centre = (np.arange(n) + .5) * CELL - LIMIT
    xy = np.array(list(itertools.product(centre, centre)))
    mask = np.zeros(len(xy), bool)
    for p in read(root / "roi.json"):
        inc = PolygonPath(np.array(p["outer"])).contains_points(xy)
        for h in p["holes"]:
            inc &= ~PolygonPath(np.array(h)).contains_points(xy)
        mask |= inc
    return xy[mask], mask.reshape(n, n)


def measure(root, drive=0):
    poses = read(root / "domain.json")["poses"]
    xy, mask = cells(root)
    n = mask.shape[0]
    lookup = np.full(n * n, -1, np.int64)
    lookup[np.flatnonzero(mask.ravel())] = np.arange(len(xy))
    where = {}
    for folder in sorted((root / "jobs").glob(f"d{drive}b*")):
        receipt = read(folder / "receipt.json")
        if receipt["status"] != "complete" or receipt["verified_ticks"] != 200:
            raise ValueError("Incomplete capture")
        for i in receipt["ids"]:
            where[i] = (folder, receipt["counts"][str(i)])
    if sorted(where) != list(range(len(poses))):
        raise ValueError("Incomplete domain")
    hits = np.zeros((len(poses), len(xy)), np.uint8)
    density = np.zeros((len(poses), len(xy)), np.float32)
    for i in range(len(poses)):
        folder, counts = where[i]
        offset = np.cumsum([0] + counts)
        data = np.memmap(folder / f"p{i}.bin", dtype="<f4", mode="r").reshape(-1, 4)
        for f in FRAMES:
            p = np.asarray(data[offset[f]:offset[f + 1], :3])
            p = p[(p[:, 2] >= Z_RANGE[0]) & (p[:, 2] < Z_RANGE[1])]
            # float32 storage can round a coordinate just inside the square onto its edge
            ix = np.clip(np.floor((p[:, :2] + LIMIT) / CELL).astype(np.int64), 0, n - 1)
            cell = lookup[ix[:, 0] * n + ix[:, 1]]
            count = np.bincount(cell[cell >= 0], minlength=len(xy))
            hits[i] += count > 0
            density[i] += count / len(FRAMES)
    return poses, xy, hits, density


def solve(cover, poses, k, band=None, time_limit=300):
    """Maximum number of covered cells with k poses; optional (low, high) band on the overlap share."""
    import gurobipy as gp
    used = cover.any(0)
    sig, inverse, weight = np.unique(cover[:, used].T, axis=0, return_inverse=True, return_counts=True)
    m = gp.Model()
    m.Params.OutputFlag = 0
    m.Params.TimeLimit = time_limit
    m.Params.Threads = 4
    x = m.addVars(len(poses), vtype=gp.GRB.BINARY)
    y = m.addVars(len(sig), ub=1.)
    rows = [np.flatnonzero(s) for s in sig]
    for c, r in enumerate(rows):
        m.addConstr(y[c] <= gp.quicksum(x[int(i)] for i in r))
    m.addConstr(x.sum() == k)
    sites = {}
    for i, p in enumerate(poses):
        sites.setdefault(p["site"], []).append(i)
    for members in sites.values():
        m.addConstr(gp.quicksum(x[i] for i in members) <= 1)
    for a, b in itertools.combinations(sorted(sites), 2):
        if math.dist(poses[sites[a][0]]["pose"][:2], poses[sites[b][0]]["pose"][:2]) < 4.:
            m.addConstr(gp.quicksum(x[i] for i in sites[a] + sites[b]) <= 1)
    covered = gp.quicksum(int(weight[c]) * y[c] for c in range(len(sig)))
    if band and k > 1:
        z = m.addVars(len(sig), vtype=gp.GRB.BINARY)
        for c, r in enumerate(rows):
            total = gp.quicksum(x[int(i)] for i in r)
            m.addConstr(2 * z[c] <= total)
            m.addConstr((k - 1) * z[c] >= total - 1)
        double = gp.quicksum(int(weight[c]) * z[c] for c in range(len(sig)))
        m.addConstr(double >= band[0] * covered)
        m.addConstr(double <= band[1] * covered)
    elif band:
        return None  # a single sensor has no overlap
    m.setObjective(covered, gp.GRB.MAXIMIZE)
    start = time.monotonic()
    m.optimize()
    if m.SolCount == 0:
        return dict(k=k, status=int(m.Status), seconds=time.monotonic() - start)
    ids = [i for i in range(len(poses)) if x[i].X > .5]
    return dict(k=k, ids=ids, status=int(m.Status), gap=float(m.MIPGap), seconds=time.monotonic() - start,
                **describe(cover, ids))


def greedy(cover, poses, kmax):
    """Nested layouts: each step adds the pose with the largest gain in covered cells."""
    chosen, out = [], []
    count = np.zeros(cover.shape[1], np.int64)
    for _ in range(kmax):
        best, gain = None, -1
        for i, p in enumerate(poses):
            if any(p["site"] == poses[j]["site"] or math.dist(p["pose"][:2], poses[j]["pose"][:2]) < 4. for j in chosen):
                continue
            g = int((cover[i] & (count == 0)).sum())
            if g > gain:
                best, gain = i, g
        chosen.append(best)
        count += cover[best]
        out.append(dict(k=len(chosen), ids=list(chosen), **describe(cover, chosen)))
    return out


def describe(cover, ids):
    count = cover[ids].sum(0)
    reachable = cover.any(0).sum()
    once = int((count >= 1).sum())
    return dict(covered_cells=once, covered_share_of_roi=once / cover.shape[1],
                covered_share_of_reachable=once / int(reachable),
                overlap_share=float((count >= 2).sum() / once) if once else None,
                mean_sensors_per_covered_cell=float(count[count >= 1].mean()) if once else None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("g1", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--band", type=float, nargs=2, metavar=("LOW", "HIGH"))
    parser.add_argument("--kmax", type=int, default=10)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    matrix = args.out / "coverage.npz"
    if not matrix.exists():
        poses, xy, hits, density = measure(args.g1)
        np.savez_compressed(matrix, xy=xy, hits=hits, density=density)
    else:
        poses = read(args.g1 / "domain.json")["poses"]
        with np.load(matrix) as f:
            xy, hits, density = f["xy"], f["hits"], f["density"]
    result = dict(g1=str(args.g1), domain_sha256=hashlib.sha256((args.g1 / "domain.json").read_bytes()).hexdigest(),
                  script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  cell_m=CELL, frames=FRAMES, majority=MAJORITY, dense_points_per_cell=DENSE, roi_cells=len(xy),
                  band=args.band, definitions={})
    for name, cover in (("any", hits >= MAJORITY), ("dense", (hits >= MAJORITY) & (density >= DENSE))):
        single = cover.sum(1)
        entry = dict(reachable_cells=int(cover.any(0).sum()),
                     single_pose_share_of_roi=dict(zip(("min", "q25", "median", "q75", "max"),
                                                       np.percentile(single / len(xy), [0, 25, 50, 75, 100]).round(4).tolist())),
                     greedy=greedy(cover, poses, args.kmax),
                     optimum=[solve(cover, poses, k) for k in range(1, args.kmax + 1)])
        if args.band:
            entry["optimum_in_band"] = [solve(cover, poses, k, args.band) for k in range(2, args.kmax + 1)]
        result["definitions"][name] = entry
    name = "layouts.json" if not args.band else f"layouts_band_{args.band[0]}_{args.band[1]}.json"
    with (args.out / name).open("x") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    for key, entry in result["definitions"].items():
        print(key, "reachable", entry["reachable_cells"], "of", len(xy), entry["single_pose_share_of_roi"])
        for row in entry["optimum"]:
            print("  K", row["k"], "cover %.4f" % row["covered_share_of_roi"], "overlap %.3f" % (row["overlap_share"] or 0),
                  "gap %.4f" % row["gap"], "ids", row["ids"])
        for row in entry.get("optimum_in_band", []):
            print("  band K", row["k"], {k: (round(v, 4) if isinstance(v, float) else v) for k, v in row.items() if k != "k"})
