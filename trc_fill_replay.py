"""Post-hoc matched-fill replay. Dry run by default; write only to a fresh output."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import numpy as np

HERE = Path(__file__).resolve().parent
DEFAULT = Path("/mnt/hdd/hj_ws_results/library_mechanism_development_20261127")
PROTOCOL = HERE / "TR-C/revision_01/FILL_PROTOCOL.md"
METHOD = "library_nearest_s3_a12_diverse"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")


def pools(plan, n, scene_seed):
    lib, fill = plan["library_ids"], plan["geometry_fill_ids"]
    anchor = sorted(lib + fill)
    require(anchor == sorted(plan["selected_ids"]) and len(anchor) == len(set(anchor)) == 256
            and 0 <= anchor[0] <= anchor[-1] < n and lib and fill, "bad anchor partition")
    other = np.setdiff1d(np.arange(n), anchor)
    arms = {"transfer": anchor}
    for seed in range(3):
        rng = np.random.default_rng([scene_seed, seed])
        sample = rng.choice(other, size=len(lib), replace=False).tolist()
        arms[f"replace_{seed}"] = sorted(fill + sample)
    return dict(fill=fill, transferred=lib, arms=arms)


def prepare(root):
    spec = read(root / "spec.json")
    require(spec["query_budget"] == 256 and spec["requirements"] == dict(
        overlap_ratio=0, critical_overlap_ratio=0, min_separation_m=4), "unexpected domain")
    inputs = {"spec.json": sha(root / "spec.json")}
    scenes = {}
    for m in spec["targets"]:
        if m["track"] != "A":
            continue
        for scene, level in enumerate(spec["scene_levels"]):
            key = m["name"] + "_" + level
            d = root / "cases" / key
            require(read(d / "result.json")["status"] == "complete" and
                    sha(d / "query_plans.json") == read(d / "result.json")["plans_sha256"], "plan provenance")
            with np.load(d / "candidates.npz", allow_pickle=False) as z:
                n = len(z["poses"])
            plans = [p for p in read(d / "query_plans.json") if p["method"] == METHOD]
            require(len(plans) == len(spec["profiles"]) == 4 and
                    {p["profile"] for p in plans} == set(spec["profiles"]), "missing profile")
            scenes[key] = dict(road=m["name"], ks=spec["target_k"][m["name"]],
                               profiles={p["profile"]: pools(p, n, 2*m["seed"] + scene) for p in plans})
            for name in ["candidates.npz", "installation_costs.npy", "query_plans.json", "result.json",
                         *(p["arm_id"] + "/queried.npz" for p in plans)]:
                path = d / name
                inputs[str(path.relative_to(root))] = sha(path)
    require(len(scenes) == 8 and all(s["ks"] == [2, 3, 4] for s in scenes.values()), "incomplete design")
    return spec, dict(protocol_sha256=sha(PROTOCOL), inputs=inputs, scenes=scenes,
                      code_sha256={p: sha(HERE / p) for p in ("trc_fill_replay.py",
                            "src/methods/rsu_coverage_greedy.py", "src/methods/rsu_coverage_milp.py")})


def validate(poses, packed, costs, critical, ids, k, budget, ratio, metrics):
    require(len(set(ids)) == len(ids) <= k, "budget/duplicate pose")
    xy = poses[ids, :2]
    sep = np.linalg.norm(xy[:, None] - xy[None, :], axis=2)
    require(np.all(sep[np.triu_indices(len(ids), 1)] >= 4 - 1e-7), "separation")
    cost = float(costs[ids].sum())
    require(abs(cost-metrics["installation_cost"]) < 1e-7 and
            (budget is None or cost <= budget+1e-7), "cost mismatch")
    union = np.unpackbits(np.bitwise_or.reduce(packed[ids], axis=0), count=len(critical)).astype(bool)
    covered, c = int(union.sum()), int((union & critical).sum())
    require(covered == metrics["covered_count"] and c == metrics["critical_covered_count"] and
            c >= int(np.ceil(critical.sum()*ratio - 1e-9)), "coverage or floor mismatch")
    return 100 * covered / len(union)


def summarize(rows):
    cells = defaultdict(dict)
    for r in rows:
        key = (r["road"], r["scene"], r["profile"], r["k"])
        require(r["arm"] not in cells[key], "duplicate return")
        cells[key][r["arm"]] = r["coverage_pct"]
    states = Counter(both=0, transfer_only=0, replacement_only=0, neither=0)
    by_road, complete = defaultdict(list), defaultdict(list)
    for (road, *_), arms in cells.items():
        require(set(arms) == {"transfer","replace_0","replace_1","replace_2"}, "missing arm")
        a, diffs = arms["transfer"], []
        for seed in range(3):
            b = arms[f"replace_{seed}"]
            if a is not None and b is not None:
                states["both"] += 1
                diffs.append(a-b)
            else:
                states["neither" if a is None and b is None else
                       ("replacement_only" if a is None else "transfer_only")] += 1
        if diffs:
            by_road[road].append(mean(diffs))
        if len(diffs) == 3:
            complete[road].append(mean(diffs))
    def macro(groups):
        return mean(mean(v) for v in groups.values()) if groups else None
    return dict(rows=len(rows), cells=len(cells), feasibility=dict(states), map_macro_pp=macro(by_road),
                roads={key:dict(cells=len(v),effect_pp=mean(v)) for key,v in by_road.items()},
                complete_seed_cells=sum(map(len, complete.values())), complete_seed_macro_pp=macro(complete),
                selector_deadlines=sum(r["termination"] == "soft_deadline" for r in rows))


def execute(root, out, spec, freeze):
    from src.methods.rsu_coverage_greedy import select
    out.mkdir(parents=True, exist_ok=False)
    write(out / "freeze.json", freeze)
    rows = []
    for key, case in freeze["scenes"].items():
        d = root / "cases" / key
        with np.load(d / "candidates.npz", allow_pickle=False) as z:
            poses, packed, critical = (z[name] for name in ("poses","packed_masks","critical"))
        costs = np.load(d / "installation_costs.npy", allow_pickle=False)
        for profile, plan in case["profiles"].items():
            with np.load(d / f"{profile}_{METHOD}/queried.npz", allow_pickle=False) as z:
                ids = plan["arms"]["transfer"]
                require(np.array_equal(ids, z["candidate_ids"]) and
                        np.array_equal(packed[ids], z["packed_masks"]), "anchor/archive mismatch")
            cfg = spec["profiles"][profile]
            ratio = cfg["critical_coverage_ratio"]
            for arm, ids in plan["arms"].items():
                masks = np.unpackbits(packed[ids], axis=1, count=len(critical)).astype(bool)
                for k in case["ks"]:
                    budget = None if cfg["cost_per_k"] is None else k * cfg["cost_per_k"]
                    res = select(poses[ids], masks, critical, k, spec["requirements"],
                                 costs=costs[ids], cost_budget=budget, critical_ratio=ratio, seconds=60, starts=8)
                    chosen, score = None, None
                    if res["selected_ids"] is not None:
                        chosen = [ids[i] for i in res["selected_ids"]]
                        score = validate(poses, packed, costs, critical, chosen, k, budget, ratio, res["metrics"])
                    rows.append(dict(road=case["road"],scene=key,profile=profile,k=k,arm=arm,
                                     fill=len(plan["fill"]),coverage_pct=score,selected=chosen,status=res["status"],
                                     termination=res["termination_reason"]))
    summary = summarize(rows)
    require(len(rows) == 384 and summary["cells"] == 96, "incomplete")
    with (out/"rows.csv").open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    write(out/"summary.json", dict(**summary,freeze_sha256=sha(out/"freeze.json"),rows_sha256=sha(out/"rows.csv")))
    print(json.dumps(summary))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    spec, freeze = prepare(args.root)
    print("8 development scenes, 96 cells, 384 returns; protocol", freeze["protocol_sha256"], flush=True)
    if args.execute:
        execute(args.root, args.out, spec, freeze)
