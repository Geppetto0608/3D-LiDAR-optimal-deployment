"""Development planning case on public geometry; not a surveyed installation."""
import argparse
import csv
import gzip
import hashlib
import itertools
import json
import math
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely.geometry import LineString, Point, Polygon
from shapely.ops import substring

from src.environment import angular_visibility_mask, compute_view_angles_numpy

DATA = Path(__file__).resolve().parent / "data/public/yeongjong_20261202"
ROAD = {"primary", "secondary", "tertiary", "residential", "unclassified", "living_street"}
HEAD = dict(east=0, north=90, west=180, south=270)
LENGTH = 50
SCHOOL = 11319


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


def freeze_sources(library, output):
    """Only source layouts, never a target result or a source mask."""
    records = []
    for topology in ("cross", "t_junction"):
        for width in (8, 12, 16):
            path = library / f"a_{topology}_l100_w{width}" / "layouts.json"
            data = json.loads(path.read_text())
            frontier = next(v for v in data["profiles"]["union"]["frontier"] if v["budget_k"] == 2)
            alternatives = [frontier] + frontier["alternatives"]
            ids = dict.fromkeys(i for row in alternatives if len(row["selected_ids"] or []) == 2
                                for i in row["selected_ids"])
            records.append(dict(source=data["descriptor"], layouts_sha256=digest(path),
                                canonical=[data["canonical"][i] for i in ids]))
    dump(output, records)


def road_graph(path):
    with gzip.open(path, "rb") as stream:
        doc = ET.parse(stream).getroot()
    project = Transformer.from_crs(4326, 32652, always_xy=True).transform
    nodes = {n.get("id"): np.array(project(float(n.get("lon")), float(n.get("lat"))))
             for n in doc.findall("node")}
    adj, buildings = defaultdict(set), []
    for way in doc.findall("way"):
        tags = {e.get("k"): e.get("v") for e in way.findall("tag")}
        ids = [n.get("ref") for n in way.findall("nd")]
        if tags.get("highway") in ROAD:
            for a, b in zip(ids, ids[1:]):
                if a != b:
                    adj[a].add(b)
                    adj[b].add(a)
        if tags.get("building") not in (None, "no") and ids[0] == ids[-1]:
            poly = Polygon([nodes[i] for i in ids])
            if not poly.is_valid:
                raise ValueError(f"Invalid building {way.get('id')}")
            buildings.append(poly)
    return nodes, adj, buildings


def approaches(center, graph):
    nodes, adj, buildings = graph
    root = min((n for n in adj if len(adj[n]) in (3, 4)),
               key=lambda n: (np.linalg.norm(nodes[n]-center), n))
    origin = nodes[root]
    if np.linalg.norm(origin-center) > 25:
        raise ValueError("No matched junction within 25 m")
    arms = []
    for first in sorted(adj[root]):
        seq = [root, first]
        while True:
            line = LineString([nodes[n]-origin for n in seq])
            if line.length >= LENGTH:
                arms.append(substring(line, 0, LENGTH))
                break
            choices = sorted(adj[seq[-1]] - set(seq))
            if not choices:
                raise ValueError("Incomplete 50 m approach")
            vec = nodes[seq[-1]] - nodes[seq[-2]]
            def alignment(n):
                outgoing = nodes[n]-nodes[seq[-1]]
                return outgoing @ vec / np.linalg.norm(outgoing)
            seq.append(max(choices, key=alignment))
    from shapely.affinity import translate
    blocks = [translate(poly, -origin[0], -origin[1]) for poly in buildings
              if poly.distance(Point(origin)) <= 110]
    return origin, root, arms, blocks


def heading(line):
    return math.degrees(math.atan2(*line.interpolate(12).coords[0][::-1])) % 360


def branch_map(angles):
    names = ["east", "west", "south"] + (["north"] if len(angles) == 4 else [])
    def fit(order):
        diffs = np.radians([angles[i]-HEAD[n] for n, i in zip(names, order)])
        shift = np.angle(np.exp(1j*diffs).mean())
        err = np.angle(np.exp(1j*(diffs-shift)))
        return round(sum(err**2), 9), abs(shift), order
    return dict(zip(names, min(itertools.permutations(range(len(angles))), key=fit)))


def make_site(center, frame, graph):
    origin, osm_id, arms, blocks = approaches(center, graph)
    lamps, critical = [], []
    for r in frame.to_dict("records"):
        xy = np.array([r["X좌표"], r["Y좌표"]])-origin
        if r["시설물명칭"] == "횡단보도" and r["center_distance_m"] <= 35:
            critical.append(xy)
        if (r["시설물명칭"] == "가로등" and np.linalg.norm(xy) <= 60
                and not any(b.covers(Point(xy)) for b in blocks)):
            lamps.append((r["시설물ID"], xy, r["도로명"]))
    if not critical or len(lamps) < 2:
        raise ValueError("Insufficient mapped facilities")
    lamps.sort(key=lambda v: v[0])
    angles = [heading(line) for line in arms]
    def frame_at(xy):
        p = Point(xy)
        i = min(range(len(arms)), key=lambda j: arms[j].distance(p))
        arm = arms[i]
        s = arm.project(p)
        a = np.array(arm.interpolate(max(0, s-.5)).coords[0])
        b = np.array(arm.interpolate(min(LENGTH, s+.5)).coords[0])
        vx, vy = b-a
        dx, dy = xy-np.array(arm.interpolate(s).coords[0])
        side = 1 if vx*dy-vy*dx >= 0 else -1
        return i, s, side
    groups = defaultdict(list)
    for lid, xy, road in lamps:
        i, s, side = frame_at(xy)
        groups[(i, side, road)].append((s, lid, xy))
    new = []
    for group in groups.values():
        ordered = sorted(group, key=lambda v: (v[0], v[1]))
        for (_, a, u), (_, b, v) in zip(ordered, ordered[1:]):
            xy = (u+v)/2
            if (12 <= np.linalg.norm(u-v) <= 55 and
                    min(np.linalg.norm(xy-l[1]) for l in lamps) >= 4 and
                    min(arm.distance(Point(xy)) for arm in arms) >= 3 and
                    not any(poly.covers(Point(xy)) for poly in blocks)):
                new.append((a+"+"+b, xy, "midpoint"))
    poles = lamps + sorted(new, key=lambda v: v[0])
    if not new:
        raise ValueError("No hypothetical infill candidate")
    targets = np.array([arm.interpolate(j+.5).coords[0] for arm in arms for j in range(LENGTH)]
                       + [tuple(v) for v in critical])
    poses = np.array([[*xy, 4., yaw, -10.] for _, xy, _ in poles for yaw in range(0, 360, 45)])
    return dict(poses=poses, targets=targets, poles=poles, existing=len(lamps)*8,
                arms=arms, angles=angles, frame=[frame_at(xy) for _, xy, _ in poles],
                origin=origin, osm_id=osm_id, blocks=blocks, nroad=len(arms)*LENGTH)


def geometric_order(poses):
    ang = np.radians(poses[:, 3])
    features = np.column_stack((poses[:, :2], 14*np.cos(ang), 14*np.sin(ang)))
    first = np.argmin(np.linalg.norm(poses[:, :2], axis=1) + .01*np.abs(
        (poses[:, 3]-np.degrees(np.arctan2(-poses[:, 1], -poses[:, 0]))+180)%360-180))
    chosen = []
    distances = np.full(len(poses), np.inf)
    idx = first
    for _ in poses:
        chosen.append(int(idx))
        distances = np.minimum(distances, ((features-features[idx])**2).sum(axis=1))
        distances[chosen] = -1
        idx = np.argmax(distances)
    return chosen


def proposals(site, frozen, ids, q):
    poses = site["poses"][ids]
    geometry = [ids[j] for j in geometric_order(poses)]
    q = min(q, len(ids))
    mapping = branch_map(site["angles"])
    sources = [s["canonical"] for s in frozen if s["source"]["topology"] ==
               ("CROSS" if len(mapping) == 4 else "T_JUNCTION")]
    # Transfer normalized arm station, side and yaw. Target masks are unavailable here.
    transferred = []
    for batch in itertools.zip_longest(*sources):
        for src in filter(None, batch):
            i = mapping[src["branch_id"]]
            want_side = 1 if src["installation_line_id"] == "left" else -1
            s = float(src["u"])*LENGTH
            yaw = site["angles"][i]+src["relative_yaw_deg"]
            eligible = [j for j in ids if site["frame"][j//8][::2] == (i, want_side)]
            if eligible:
                transferred.append(min(eligible, key=lambda j: (
                    ((site["frame"][j//8][1]-s)/LENGTH)**2
                    + (((site["poses"][j, 3]-yaw+180)%360-180)/180)**2, j)))
    hybrid = list(dict.fromkeys(transferred))[:q//2]
    hybrid = list(dict.fromkeys(hybrid + geometry))[:q]
    return {"library": hybrid, "geometry": geometry[:q]}


def visibility(site, ids):
    # All endpoints lie between 1.5 and 4 m; opaque 9 m extrusions thus reduce
    # exactly to segment/footprint intersection on this flat-ground model.
    targets = np.column_stack((site["targets"], np.full(len(site["targets"]), 1.5)))
    los, masks = {}, {}
    for j in ids:
        pose = site["poses"][j]
        pid = j//8
        if pid not in los:
            los[pid] = np.array([not any(b.intersects(LineString([pose[:2], t[:2]]))
                                         for b in site["blocks"]) for t in targets])
        az, el, _, dist = compute_view_angles_numpy(*(targets-pose[:3]).T, *pose[3:])
        mask = los[pid] & angular_visibility_mask(az, el, dist, np.pi, np.deg2rad(26.9/2), 30.)
        masks[j] = int.from_bytes(np.packbits(mask, bitorder="little").tobytes(), "little")
    return masks


def evaluate(site, masks, ids, limit, solver):
    road = (1 << site["nroad"])-1
    floor = math.ceil(.6*(len(site["targets"])-site["nroad"]))
    def allowed(p):
        return (sum(j >= site["existing"] for j in p) <= limit and
                (len(p) < 2 or np.linalg.norm(site["poses"][p[0], :2]-site["poses"][p[1], :2]) >= 4))
    def score(p):
        mask = masks[p[0]] if len(p)==1 else masks[p[0]] | masks[p[1]]
        return (min(floor, (mask >> site["nroad"]).bit_count()), (mask & road).bit_count(),
                -sum(j >= site["existing"] for j in p), *[-i for i in sorted(p)])
    if solver == "exact":
        pairs = (p for p in itertools.combinations(sorted(ids), 2) if allowed(p))
        pair = max(pairs, key=score, default=None)
    else:
        first = max(ids, key=lambda j: score((j,)))
        pair = max((tuple(sorted((first,j))) for j in ids if allowed((first,j))),
                   key=score, default=None)
        while pair is not None:
            better = max((tuple(sorted((i,j))) for i in pair for j in ids if allowed((i,j))), key=score)
            if score(better) <= score(pair):
                break
            pair = better
    return pair if pair is not None and score(pair)[0] == floor else None


def gaps(mask, narm):
    paths = mask[:narm*LENGTH].reshape(narm, LENGTH)
    return [max((len(list(run)) for visible, run in itertools.groupby(row) if not visible),
                default=0) for row in paths]


def run_site(site_id, site, frozen):
    all_ids = list(range(len(site["poses"])))
    old, new = all_ids[:site["existing"]], all_ids[site["existing"]:]
    pools = proposals(site, frozen, old, 24)
    additions = proposals(site, frozen, new, 8)
    rows, pictures = [], {}
    for limit in (0, 1):
        for method in ("geometry","library","full_swap","full_exact"):
            ids = (pools[method] + (additions[method] if limit else []) if method in pools
                   else old + (new if limit else []))
            start = time.perf_counter()
            masks = visibility(site, ids)
            pair = evaluate(site, masks, ids, limit, "swap" if method=="full_swap" else "exact")
            elapsed = time.perf_counter()-start
            row = dict(site=site_id, new_limit=limit, method=method, queries=len(ids),
                       solver_and_masks_sec=elapsed, feasible=pair is not None, selected=None,
                       new_used=None, approach_pct=None, worst_gap_m=None, critical_seen=None,
                       critical_total=len(site["targets"])-site["nroad"], gap_by_arm_m=None)
            seen = None
            if pair is not None:
                bits = masks[pair[0]] | masks[pair[1]]
                seen = np.array([bool((bits>>i)&1) for i in range(len(site["targets"]))])
                lengths = gaps(seen, len(site["arms"]))
                row.update(selected=list(pair), new_used=sum(j >= site["existing"] for j in pair),
                           approach_pct=100*seen[:site["nroad"]].mean(), worst_gap_m=max(lengths),
                           critical_seen=int(seen[site["nroad"]:].sum()), gap_by_arm_m=lengths)
            pictures[method,limit] = (pair,seen)
            rows.append(row)
    return rows, pictures


def plot(site, pictures, path):
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    fig, axes = plt.subplots(2, 2, figsize=(8, 7.4), sharex=True, sharey=True)
    for ax, (method,limit) in zip(axes.flat, itertools.product(("geometry","library"), (0,1))):
        pair, seen = pictures[method,limit]
        for b in site["blocks"]:
            ax.fill(*b.exterior.xy, color=".87")
        for k, arm in enumerate(site["arms"]):
            ax.plot(*arm.xy, color=".65", linewidth=2)
            if seen is not None:
                for b in range(LENGTH):
                    segment = substring(arm, b, b+1)
                    ax.plot(*segment.xy,color=("#16786b" if seen[k*LENGTH+b] else "#bc452b"),
                            lw=3,solid_capstyle="butt")
        xy = np.array([l[1] for l in site["poles"]])
        n = site["existing"]//8
        ax.scatter(*xy[:n].T,s=13,color=".45",marker=".")
        if limit:
            ax.scatter(*xy[n:].T,s=14,facecolors="none",edgecolors="#985800",marker="s")
        ax.scatter(*site["targets"][site["nroad"]:].T,s=21,color="#463971",marker="x")
        if pair:
            for j in pair:
                x,y = site["poses"][j,:2]
                ax.scatter(x,y,s=110,marker="*",color="#f9bf36",edgecolor="black",zorder=5)
                a = np.deg2rad(site["poses"][j,3])
                ax.arrow(x,y,5*np.cos(a),5*np.sin(a),width=.3,color="black")
        gap = f"{max(gaps(seen,len(site['arms'])))} m gap" if pair else "not feasible"
        ax.set(title=f"{method.title()} | new sites <= {limit} | {gap}",
               aspect="equal",xlim=(-65,65),ylim=(-65,65))
    fig.supylabel("North of junction (m)")
    fig.supxlabel("East of junction (m)",y=.078)
    styles = [("Observed","#16786b","_"),("Unobserved","#bc452b","_"),
              ("Crosswalk POI","#463971","x"),("Lamp",".45","."),
              ("Infill option","#985800","s"),("Selected","black","*")]
    fig.legend([Line2D([],[],ls="",marker=m,color=c) for _,c,m in styles],
               [s[0] for s in styles],loc="lower center",ncol=3,frameon=False)
    fig.subplots_adjust(bottom=.16,top=.96,hspace=.19,wspace=.13)
    fig.savefig(path,bbox_inches="tight")
    plt.close(fig)


def run(output, sources):
    output.mkdir(parents=True, exist_ok=False)
    graph = road_graph(DATA/"map.osm.gz")
    frozen = json.loads(sources.read_text())
    poi = pd.read_csv(DATA/"four_sites_100m_poi.csv")
    centers = pd.read_csv(DATA/"four_sites_100m_counts.csv")
    project = Transformer.from_crs(4326,32652,always_xy=True).transform
    rows, domain = [], {}
    for r in centers.to_dict("records"):
        i = int(r["교차로번호"])
        site = make_site(np.array(project(r["경도"],r["위도"])),poi[poi["교차로번호"]==i],graph)
        chunk, pics = run_site(i,site,frozen)
        rows += chunk
        domain[i] = dict(osm_node=site["osm_id"], origin_utm=site["origin"].tolist(),
                         arms_local=[list(a.coords) for a in site["arms"]], nroad=site["nroad"],
                         blocks=len(site["blocks"]), targets_local=site["targets"].tolist(),
                         poles=[dict(id=n,xy=xy.tolist(),source=road) for n,xy,road in site["poles"]],
                         existing_poses=site["existing"], headings=list(range(0,360,45)))
        if i == SCHOOL:
            plot(site,pics,output/"yeongjong_school.pdf")
    with (output/"decisions.csv").open("w",newline="") as f:
        w = csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    dump(output/"domains.json",domain)
    dump(output/"manifest.json",dict(status="complete",rows=len(rows),
         source_sha256={p.name:digest(p) for p in (sources,DATA/"map.osm.gz",
         DATA/"four_sites_100m_poi.csv",DATA/"four_sites_100m_counts.csv",Path(__file__))}))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-library",type=Path)
    parser.add_argument("--sources",type=Path,default=DATA/"source_k2.json")
    parser.add_argument("--output",type=Path)
    args = parser.parse_args()
    if args.freeze_library:
        if args.sources.exists():
            raise FileExistsError(args.sources)
        freeze_sources(args.freeze_library,args.sources)
    if args.output:
        run(args.output,args.sources)
