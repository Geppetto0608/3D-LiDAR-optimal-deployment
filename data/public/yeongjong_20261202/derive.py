"""Reproduce the Yeongjong crosswalk/road-furniture extracts from public snapshots."""
from hashlib import sha256
from pathlib import Path

import pandas as pd
import pyogrio
from pyproj import Transformer
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parent
RADIUS_M = 100
KINDS = ["가로등", "도로신호등", "보행자신호등", "횡단보도", "방범CCTV"]


def snapshot(name, digest):
    path = ROOT / name
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected snapshot: {name}")
    return path


def main():
    crosswalks = pd.read_csv(snapshot("incheon_smart_crosswalks_20260910.csv",
        "d06fa12caf5b0eecbbc175b7eb66ab6dd2ab61948aaeb8a6a6c506fd95f304fc"),
        encoding="cp949", dtype=str)
    district = crosswalks[crosswalks["군_구명"] == "영종구(경제청)"]
    sites = district[(district["설치년도"] == "2022")
                     & (district["분류"] == "바닥형 보행신호등")
                     & (district["운영기관"] == "인천경제자유구역청")]
    assert len(sites) == sites["교차로번호"].nunique() == 4
    xy = Transformer.from_crs(4326, 32652, always_xy=True)
    x, y = xy.transform(sites["경도"].astype(float), sites["위도"].astype(float))
    roi = (min(x)-RADIUS_M, min(y)-RADIUS_M, max(x)+RADIUS_M, max(y)+RADIUS_M)
    poi = pyogrio.read_dataframe(snapshot("incheon_road_poi_20221031.zip",
        "8aec9adb45189505ff46c66f48a2ab78f642decfd2462e0e8dfb1bd1784b25eb"),
        bbox=roi)
    assert poi.crs.to_epsg() == 32652
    poi = poi[poi["시설물명칭"].isin(KINDS)].copy()
    ll = poi.geometry.to_crs(4326)
    poi["poi_lon"], poi["poi_lat"] = ll.x, ll.y
    frames = []
    for site_id, east, north in zip(sites["교차로번호"], x, y, strict=True):
        distance = poi.distance(Point(east, north))
        frame = poi.loc[distance <= RADIUS_M].drop(columns="geometry").copy()
        frame["center_distance_m"] = distance.loc[frame.index].round(3)
        frame["교차로번호"] = site_id
        frames.append(frame)
    nearby = pd.concat(frames, ignore_index=True)
    assert not nearby.duplicated(["교차로번호", "시설물ID"]).any()
    counts = pd.crosstab(nearby["교차로번호"], nearby["시설물명칭"]).reindex(
        index=sites["교차로번호"], columns=KINDS, fill_value=0)
    summary = sites.join(counts, on="교차로번호", validate="one_to_one")
    district.to_csv(ROOT / "yeongjong_crosswalk_records.csv", index=False)
    summary.to_csv(ROOT / "four_sites_100m_counts.csv", index=False)
    nearby.sort_values(["교차로번호", "center_distance_m", "시설물ID"]).to_csv(
        ROOT / "four_sites_100m_poi.csv", index=False)
    print(f"{len(district)} district records; {len(summary)} study sites; "
          f"{len(nearby)} selected POI records within {RADIUS_M} m")


if __name__ == "__main__":
    main()
