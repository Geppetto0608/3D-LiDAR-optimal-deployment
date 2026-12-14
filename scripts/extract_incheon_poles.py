"""Street-light and signal poles of the Incheon road-facility inventory near a route (list of lat/lon points).

The poles are sensor-mounting candidates for carla_generated_site.py (--poles). An inventoried pole is not
evidence of permission to mount a sensor, and the 2022 inventory may differ from the present road.

  .venv/bin/python scripts/extract_incheon_poles.py data/public/yeongjong_20261202/incheon_road_poi_20221031.zip \
      OUT.csv --route 37.4948457 126.5559063 37.4914033 126.5611094 --band 60
"""
import argparse
import csv
from pathlib import Path

import numpy as np
import pyogrio
from pyproj import Transformer

KINDS = ("가로등", "도로신호등", "보행자신호등")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--route", type=float, nargs="+", required=True, metavar="LAT LON")
    parser.add_argument("--band", type=float, default=60., help="metres either side of the route")
    args = parser.parse_args()
    to_utm = Transformer.from_crs(4326, 32652, always_xy=True)
    to_geo = Transformer.from_crs(32652, 4326, always_xy=True)
    route = np.array([to_utm.transform(lon, lat) for lat, lon in zip(args.route[::2], args.route[1::2])])
    box = (*(route.min(0) - args.band), *(route.max(0) + args.band))
    table = pyogrio.read_dataframe(args.inventory, bbox=box)
    if table.crs.to_epsg() != 32652:
        raise ValueError("Unexpected inventory projection")
    table = table[table["시설물명칭"].isin(KINDS)]
    xy = np.column_stack((table.geometry.x, table.geometry.y))
    distance = np.full(len(xy), np.inf)
    for a, b in zip(route[:-1], route[1:]):
        v = b - a
        t = np.clip((xy - a) @ v / (v @ v), 0, 1)
        distance = np.minimum(distance, np.linalg.norm(xy - a - t[:, None] * v, axis=1))
    keep = distance <= args.band
    lon, lat = to_geo.transform(xy[keep, 0], xy[keep, 1])
    with args.out.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["시설물명칭", "시설물ID", "도로명", "poi_lat", "poi_lon", "route_distance_m", "교차로번호"])
        for (_, row), la, lo, d in zip(table[keep].iterrows(), lat, lon, distance[keep]):
            writer.writerow([row["시설물명칭"], row["시설물ID"], row["도로명"], f"{la:.8f}", f"{lo:.8f}", f"{d:.2f}", ""])
    print(len(lat), "poles;", dict(table[keep]["시설물명칭"].value_counts()))
