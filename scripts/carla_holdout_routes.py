"""Straight road segments between two major junctions of an OSM extract, chosen by a fixed geometric rule.

Used to pick held-out real roads for the tile-library test without looking at any coverage or detection result.
Rule (all from the map and the pole inventory alone):
  road       a way with highway = primary, secondary or tertiary, not one-way, not a bridge or tunnel;
  junction   a node where three or more such road ends meet;
  segment    the chain of roads from one junction to the next (side streets of lower class may join in between);
  straight   every node of the chain lies within STRAIGHT_M of the line between the two junctions;
  length     MIN_M to MAX_M between the junctions;
  poles      with --inventory: at least one street-light or signal pole per POLE_EVERY_M of length within
             POLE_BAND_M of that line.
Segments are listed longest first; --take N keeps the N longest that share no junction with one already kept.

  .venv/bin/python scripts/carla_holdout_routes.py data/public/trc_spatial_20261205/songdo.osm.gz \
      --inventory data/public/yeongjong_20261202/incheon_road_poi_20221031.zip --take 2
"""
import argparse
import gzip
import json
import math
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
from carla_generated_site import to_local

ROADS = ("primary", "secondary", "tertiary")
STRAIGHT_M, MIN_M, MAX_M = 3.0, 300.0, 700.0
POLE_BAND_M, POLE_EVERY_M = 25.0, 40.0
POLE_KINDS = ("가로등", "도로신호등", "보행자신호등")


def segments(path):
    opener = gzip.open if str(path).endswith(".gz") else open
    root = ET.parse(opener(path)).getroot()
    bounds = root.find("bounds")
    lat0 = (float(bounds.get("minlat")) + float(bounds.get("maxlat"))) / 2
    lon0 = (float(bounds.get("minlon")) + float(bounds.get("maxlon"))) / 2
    box = [float(bounds.get(k)) for k in ("minlat", "maxlat", "minlon", "maxlon")]
    node = {n.get("id"): (float(n.get("lat")), float(n.get("lon"))) for n in root.iter("node")}
    xy = {i: to_local(la, lo, lat0, lon0) for i, (la, lo) in node.items()}
    edges, names = {}, {}
    for way in root.iter("way"):
        tags = {t.get("k"): t.get("v") for t in way.iter("tag")}
        if (tags.get("highway") not in ROADS or tags.get("oneway") in ("yes", "-1", "true")
                or tags.get("junction") == "roundabout" or "bridge" in tags or "tunnel" in tags):
            continue
        refs = [nd.get("ref") for nd in way.iter("nd") if nd.get("ref") in node]
        for a, b in zip(refs[:-1], refs[1:]):
            edges.setdefault(a, set()).add(b)
            edges.setdefault(b, set()).add(a)
            names[frozenset((a, b))] = (tags.get("name"), tags.get("highway"), tags.get("lanes"))
    junctions = {n for n, others in edges.items() if len(others) >= 3}
    found = []
    for start in sorted(junctions):
        for first in sorted(edges[start]):
            chain = [start, first]
            while chain[-1] not in junctions and len(edges[chain[-1]]) == 2:
                chain.append(next(n for n in edges[chain[-1]] if n != chain[-2]))
            end = chain[-1]
            if end not in junctions or not start < end:
                continue  # dead end or map edge; each segment once
            (ax, ay), (bx, by) = xy[start], xy[end]
            length = math.hypot(bx - ax, by - ay)
            if not MIN_M <= length <= MAX_M:
                continue
            off = max(abs((xy[n][0] - ax) * (by - ay) - (xy[n][1] - ay) * (bx - ax)) / length for n in chain)
            if off > STRAIGHT_M:
                continue
            # Both junction squares (48 m half-width) must lie inside the extract.
            margin_lat, margin_lon = 60. / 110950., 60. / (111320. * math.cos(math.radians(lat0)))
            if not all(box[0] + margin_lat <= node[n][0] <= box[1] - margin_lat
                       and box[2] + margin_lon <= node[n][1] <= box[3] - margin_lon for n in (start, end)):
                continue
            tags = {names[frozenset(pair)] for pair in zip(chain[:-1], chain[1:])}
            found.append(dict(a=start, b=end, a_latlon=node[start], b_latlon=node[end], length_m=round(length, 1),
                              max_offset_m=round(off, 2), nodes=len(chain),
                              names=sorted({t[0] or "" for t in tags}), classes=sorted({t[1] for t in tags}),
                              lanes_tag=sorted({t[2] or "" for t in tags})))
    return sorted(found, key=lambda s: (-s["length_m"], s["a"], s["b"]))


def count_poles(inventory, segment):
    import numpy as np
    import pyogrio
    from pyproj import Transformer
    to_utm = Transformer.from_crs(4326, 32652, always_xy=True)
    a = np.array(to_utm.transform(segment["a_latlon"][1], segment["a_latlon"][0]))
    b = np.array(to_utm.transform(segment["b_latlon"][1], segment["b_latlon"][0]))
    box = (*(np.minimum(a, b) - POLE_BAND_M), *(np.maximum(a, b) + POLE_BAND_M))
    table = pyogrio.read_dataframe(inventory, bbox=box)
    table = table[table["시설물명칭"].isin(POLE_KINDS)]
    p = np.column_stack((table.geometry.x, table.geometry.y))
    if not len(p):
        return 0
    v = b - a
    t = np.clip((p - a) @ v / (v @ v), 0, 1)
    return int((np.linalg.norm(p - a - t[:, None] * v, axis=1) <= POLE_BAND_M).sum())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("osm", type=Path)
    parser.add_argument("--inventory", type=Path, help="Incheon road-facility inventory (zip of the SHP)")
    parser.add_argument("--take", type=int, default=0, help="keep this many, longest first, sharing no junction")
    parser.add_argument("--out", type=Path, help="write the list as JSON")
    args = parser.parse_args()
    rows = segments(args.osm)
    for row in rows:
        if args.inventory:
            row["poles_in_band"] = count_poles(args.inventory, row)
            row["poles_enough"] = row["poles_in_band"] >= row["length_m"] / POLE_EVERY_M
    kept, used = [], set()
    for row in rows:
        ok = row.get("poles_enough", True) and not {row["a"], row["b"]} & used
        row["taken"] = bool(args.take and ok and len(kept) < args.take)
        if row["taken"]:
            kept.append(row)
            used |= {row["a"], row["b"]}
        print(json.dumps(row, ensure_ascii=False))
    if args.out:
        args.out.write_text(json.dumps(dict(osm=str(args.osm), rule=dict(
            roads=ROADS, straight_m=STRAIGHT_M, min_m=MIN_M, max_m=MAX_M, pole_band_m=POLE_BAND_M,
            pole_every_m=POLE_EVERY_M), segments=rows), indent=1, ensure_ascii=False) + "\n")
