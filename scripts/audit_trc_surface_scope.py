"""Score frozen Cheongna plans on the original and non-tunnel road samples.

This is a denominator sensitivity, not a new 3D scene or a re-optimization.
"""
import argparse
import gzip
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

import numpy as np
import shapely as sh
from shapely.affinity import translate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import trc_district_study as study


def audit(root, osm):
    net = study.net
    meta = net.read(root / "manifest.json")
    path = root / "cheongna/mechanism.json"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if meta["status"] != "complete" or meta["artifacts"]["cheongna/mechanism.json"] != digest:
        raise ValueError("Unverified archived plans")
    g = net.geometry(osm, study.EXT_SHA)
    with gzip.open(osm) as f:
        ways = ET.parse(f).getroot().findall("way")
    underground, surface, tunnel_ways = set(), set(), []
    for way in ways:
        tags = {t.get("k"): t.get("v") for t in way.findall("tag")}
        if tags.get("highway") not in net.old.ROAD:
            continue
        is_tunnel = tags.get("tunnel") not in (None, "no")
        if is_tunnel:
            tunnel_ways.append(way.get("id"))
        nodes = [n.get("ref") for n in way.findall("nd")]
        edges = underground if is_tunnel else surface
        edges.update(tuple(sorted((i, j))) for i, j in zip(nodes, nodes[1:]) if i != j)
    if underground & surface:
        raise ValueError("Conflicting layer tags for identical graph edges")
    flags = []
    bounds = translate(g.window, -g.origin[0], -g.origin[1])
    for i in sorted(g.road_adj):
        for j in sorted(g.road_adj[i]):
            if i >= j:
                continue
            line = bounds.intersection(sh.LineString([g.road_nodes[i], g.road_nodes[j]]))
            if not isinstance(line, sh.LineString) or line.length < 1e-6:
                continue
            n = int(np.ceil(line.length / 2))
            a, b = np.array(line.coords)[[0, -1]]
            positions = a + ((np.arange(n) + .5) / n)[:, None] * (b - a)
            np.testing.assert_allclose(g.targets[len(flags):len(flags) + n, :2], positions, atol=1e-7, rtol=0)
            flags.extend([(i, j) in underground] * n)
    tunnel = np.array(flags)
    if len(flags) != g.nr or not 0 < tunnel.sum() < g.nr:
        raise ValueError("Inconsistent service domain")
    scene = net.independent(g)

    @lru_cache(maxsize=None)
    def mask(i):
        return scene.mask(g.poses[i])

    rows = []
    for saved in net.read(path)["rows"]:
        seen = np.zeros(len(g.targets), dtype=bool)
        for i in saved["chosen"]:
            seen |= mask(i)
        road = seen[:g.nr]
        if road.sum() != saved["road_seen"] or seen[g.nr:].sum() != saved["critical_seen"]:
            raise ValueError("Stored deployment did not replay")
        rows.append({k: saved[k] for k in ("method", "k", "critical_ratio", "feasible", "road_pct", "critical_seen")} |
                    {"seen_tunnel": int(road[tunnel].sum()), "surface_road_pct": float(100 * road[~tunnel].mean())})
    return {"scope": "fixed plans, exclude tagged tunnel road targets only; no field coverage estimate",
            "input_sha256": digest, "osm_sha256": study.EXT_SHA, "road_samples": g.nr,
            "tagged_tunnel_samples": int(tunnel.sum()), "tagged_length_m": float(g.weights[tunnel].sum()),
            "tunnel_ways": sorted(tunnel_ways), "rows": rows}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "osm", "output"):
        p.add_argument(name, type=Path)
    args = p.parse_args()
    if args.output.exists():
        p.error("new output path required")
    report = audit(args.root, args.osm)
    with args.output.open("x") as f:
        json.dump(report, f, indent=2, allow_nan=False)
        f.write("\n")
