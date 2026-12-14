"""Road-only CARLA sites built from a road description: a parametric junction or an OSM extract.

Nothing but the road, its signals, roadside poles (as sensor candidates) and vehicles exists in
these worlds: no buildings, trees or street scenery. Both kinds go through the same path,
OSM XML -> carla.Osm2Odr -> OpenDRIVE -> client.generate_opendrive_world, so a parametric junction
is written as a tiny synthetic OSM file. No server is needed to build a site.

  parametric:  python scripts/carla_generated_site.py OUT_DIR parametric --name cross4 --angles 0 90 180 270 --lanes 4
  OSM:         python scripts/carla_generated_site.py OUT_DIR osm --name yj11319 --osm data/public/yeongjong_20261202/map.osm.gz \
                   --centre 37.495558 126.565524 --poles data/public/yeongjong_20261202/four_sites_100m_poi.csv --pole-site 11319
  OSM route:   python scripts/carla_generated_site.py OUT_DIR osm --name haneulbyeolbit --osm data/public/yeongjong_20261202/map.osm.gz \
                   --route 37.4948457 126.5559063 37.4914033 126.5611094 --poles POLES.csv
               (a straight road between two junctions; the whole map is turned about the first junction so that the
                road runs along +x, which lets the corridor tools treat it like a generated corridor)

Writes OUT_DIR/NAME.xodr and OUT_DIR/NAME.site.json (centre, pole candidates, provenance).
Run with the CARLA client interpreter (needs the carla module for the conversion).
"""
import argparse
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

# Lane totals written into OSM ways that carry no `lanes` tag. An assumption, not a survey.
DEFAULT_LANES = {"trunk": 6, "primary": 6, "secondary": 6, "tertiary": 4, "residential": 2, "unclassified": 2}
POLE_KINDS = ("가로등", "도로신호등", "보행자신호등")
LANE_WIDTH = 3.5


def proj(lat0, lon0):
    return f"+proj=tmerc +lat_0={lat0} +lon_0={lon0} +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"


def to_local(lat, lon, lat0, lon0):
    """Transverse Mercator on WGS84 about (lat0, lon0), k=1: east and north in metres (Snyder 1987, eq. 8-9..8-13)."""
    a, f = 6378137., 1 / 298.257223563
    e2 = f * (2 - f)
    ep2 = e2 / (1 - e2)

    def meridian(phi):
        return a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * phi
                    - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * math.sin(2 * phi)
                    + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * math.sin(4 * phi)
                    - (35 * e2 ** 3 / 3072) * math.sin(6 * phi))
    phi, phi0 = math.radians(lat), math.radians(lat0)
    n = a / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    t, c = math.tan(phi) ** 2, ep2 * math.cos(phi) ** 2
    A = math.radians(lon - lon0) * math.cos(phi)
    east = n * (A + (1 - t + c) * A ** 3 / 6 + (5 - 18 * t + t * t + 72 * c - 58 * ep2) * A ** 5 / 120)
    north = meridian(phi) - meridian(phi0) + n * math.tan(phi) * (
        A * A / 2 + (5 - t + 9 * c + 4 * c * c) * A ** 4 / 24 + (61 - 58 * t + t * t + 600 * c - 330 * ep2) * A ** 6 / 720)
    return east, north


def to_latlon(east, north, lat0, lon0):
    """Inverse of to_local by fixed-point iteration (sub-millimetre after a few steps)."""
    lat, lon = lat0, lon0
    for _ in range(6):
        e, n = to_local(lat, lon, lat0, lon0)
        lat += (north - n) / 110950.
        lon += (east - e) / (111320. * math.cos(math.radians(lat)))
    return lat, lon


def osm_xml(nodes, ways, lat0, lon0):
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6" generator="parametric">']
    for i, (east, north) in enumerate(nodes, 1):
        lat, lon = to_latlon(east, north, lat0, lon0)
        xml.append(f'<node id="{i}" lat="{lat:.10f}" lon="{lon:.10f}" version="1"/>')
    for w, (a, b, n) in enumerate(ways, 101):
        xml.append(f'<way id="{w}" version="1"><nd ref="{a + 1}"/><nd ref="{b + 1}"/>'
                   f'<tag k="highway" v="secondary"/><tag k="lanes" v="{n}"/></way>')
    xml.append("</osm>")
    return "\n".join(xml)


def corridor(count, gap, lanes, arm, spacing, setback):
    """`count` four-arm junctions in a row, `gap` metres apart on one main road, closed by a two-lane ring.

    Poles stand on both sides of the main road along its whole length and on the cross arms within 55 m."""
    lat0, lon0 = 37.49, 126.56
    centres = [(i * gap, 0.) for i in range(count)]
    north = [(x, arm) for x, _ in centres]
    south = [(x, -arm) for x, _ in centres]
    west, east = (-arm, 0.), ((count - 1) * gap + arm, 0.)
    nodes = centres + north + south + [west, east]
    C, N, S, W, E = (lambda i: i), (lambda i: count + i), (lambda i: 2 * count + i), 3 * count, 3 * count + 1
    ways = [(W, C(0), lanes), (C(count - 1), E, lanes)]
    ways += [(C(i), C(i + 1), lanes) for i in range(count - 1)]
    ways += [(C(i), N(i), lanes) for i in range(count)] + [(C(i), S(i), lanes) for i in range(count)]
    ways += [(W, N(0), 2), (N(count - 1), E, 2), (E, S(count - 1), 2), (S(0), W, 2)]
    ways += [(N(i), N(i + 1), 2) for i in range(count - 1)] + [(S(i + 1), S(i), 2) for i in range(count - 1)]
    half = lanes * LANE_WIDTH / 2 + setback
    poles = []
    x = -50.
    while x <= (count - 1) * gap + 50.:
        if all(abs(x - cx) >= half + 2. for cx, _ in centres):
            for side in (-1, 1):
                poles.append(dict(x=x, y=-side * half, kind="generated", road="main", side=side))
        x += spacing
    for cx, _ in centres:  # the pole next to each junction corner on the main road, as on a single junction
        for direction in (-1, 1):
            for side in (-1, 1):
                poles.append(dict(x=cx + direction * (half + 2.), y=-side * half, kind="generated", road="main", side=side))
    for i, (cx, _) in enumerate(centres):
        for s in (half + 2., 25., 50.):
            for direction in (-1, 1):
                for side in (-1, 1):
                    poles.append(dict(x=cx + side * half, y=-direction * s, kind="generated", road=f"cross{i}", side=side))
    return osm_xml(nodes, ways, lat0, lon0), lat0, lon0, [(cx, -cy) for cx, cy in centres], poles


def unique_signal_ids(xodr):
    """CARLA 1.0's converter numbers signals per road (0, 1, ...); the map generator needs unique ids.

    Traffic lights keep the number in their name, which is what the controllers refer to."""
    counter = [9999]

    def fix(match):
        tag = match.group(0)
        name = re.search(r'name="signal_(\d+)"', tag)
        if 'dynamic="yes"' in tag and name:
            new = name.group(1)
        else:
            counter[0] += 1
            new = str(counter[0])
        return re.sub(r' id="[^"]*"', f' id="{new}"', tag, count=1)
    return re.sub(r"<signal [^>]*>", fix, xodr)


def convert(osm, lat0, lon0):
    import carla
    settings = carla.Osm2OdrSettings()
    settings.proj_string = proj(lat0, lon0)
    settings.generate_traffic_lights = True
    settings.all_junctions_with_traffic_lights = True
    return unique_signal_ids(carla.Osm2Odr.convert(osm, settings))


def parametric(angles, lanes, arm, spacing, setback):
    """A junction at the origin with one arm per angle (degrees, counter-clockwise from east).

    Arm ends are joined by a two-lane ring so that traffic recirculates through the junction.
    Poles stand on both sides of every arm, `setback` metres outside the carriageway."""
    lat0, lon0 = 37.49, 126.56
    nodes = [(0., 0.)] + [(arm * math.cos(math.radians(a)), arm * math.sin(math.radians(a))) for a in angles]
    ways = [(1, i + 2, lanes) for i in range(len(angles))]
    for i, a in enumerate(angles):
        # Ring segment to the next arm end. Across an opening of 150 degrees or more (the missing arm of a
        # T junction) it goes round through an extra node, or it would run back through the junction.
        opening = (angles[(i + 1) % len(angles)] - a) % 360. or 360.
        if opening >= 150.:
            middle = math.radians(a + opening / 2)
            nodes.append((arm * math.cos(middle), arm * math.sin(middle)))
            ways += [(i + 2, len(nodes), 2), (len(nodes), (i + 1) % len(angles) + 2, 2)]
        else:
            ways.append((i + 2, (i + 1) % len(angles) + 2, 2))
    xml = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6" generator="parametric">']
    for i, (east, north) in enumerate(nodes, 1):
        xml.append(f'<node id="{i}" lat="{lat0 + north / 110950.:.9f}" '
                   f'lon="{lon0 + east / (111320. * math.cos(math.radians(lat0))):.9f}" version="1"/>')
    for w, (a, b, n) in enumerate(ways, 101):
        xml.append(f'<way id="{w}" version="1"><nd ref="{a}"/><nd ref="{b}"/>'
                   f'<tag k="highway" v="secondary"/><tag k="lanes" v="{n}"/></way>')
    xml.append("</osm>")
    half = lanes * LANE_WIDTH / 2 + setback
    poles = []
    for a in angles:
        ux, uy = math.cos(math.radians(a)), math.sin(math.radians(a))
        for s in [half + 2.] + list(range(int(spacing), 56, int(spacing))):
            if s < half + 2.:
                continue
            for side in (-1, 1):
                east, north = s * ux - side * half * uy, s * uy + side * half * ux
                if math.hypot(east, north) <= 55:
                    poles.append(dict(x=east, y=-north, kind="generated", arm_deg=a, side=side, station_m=s))
    return "\n".join(xml), lat0, lon0, (0., 0.), poles


def from_osm(path, lat, lon, pole_csv, pole_site, route=None):
    """An OSM extract as it is, or (route = lat, lon of two junctions) turned so that the road between them is the x axis.

    Returns the OSM text, the projection origin, the site centre(s) in CARLA coordinates, the poles, the lane
    fills and the turn in degrees (0 without a route)."""
    opener = gzip.open if str(path).endswith(".gz") else open
    root = ET.parse(opener(path)).getroot()
    filled = {}
    for way in root.iter("way"):
        tags = {t.get("k"): t.get("v") for t in way.iter("tag")}
        if tags.get("highway") in DEFAULT_LANES and "lanes" not in tags:
            n = DEFAULT_LANES[tags["highway"]]
            if tags.get("oneway") == "yes":
                n = max(1, n // 2)
            ET.SubElement(way, "tag", k="lanes", v=str(n))
            filled[tags["highway"]] = filled.get(tags["highway"], 0) + 1
    bounds = root.find("bounds")
    if route is None:
        lat0 = (float(bounds.get("minlat")) + float(bounds.get("maxlat"))) / 2
        lon0 = (float(bounds.get("minlon")) + float(bounds.get("maxlon"))) / 2
        co, si = 1., 0.
    else:
        lat0, lon0 = route[0], route[1]
        e, n = to_local(route[2], route[3], lat0, lon0)
        length = math.hypot(e, n)
        co, si = e / length, n / length

    def local(la, lo):
        e, n = to_local(la, lo, lat0, lon0)
        return e * co + n * si, -e * si + n * co
    if route is not None:
        turned = []
        for node in root.iter("node"):
            la, lo = to_latlon(*local(float(node.get("lat")), float(node.get("lon"))), lat0, lon0)
            node.set("lat", f"{la:.10f}")
            node.set("lon", f"{lo:.10f}")
            turned.append((la, lo))
        if bounds is not None:
            for key, value in (("minlat", min(t[0] for t in turned)), ("maxlat", max(t[0] for t in turned)),
                               ("minlon", min(t[1] for t in turned)), ("maxlon", max(t[1] for t in turned))):
                bounds.set(key, f"{value:.7f}")
    poles = []
    if pole_csv:
        for row in csv.DictReader(open(pole_csv, encoding="utf-8")):
            if row["시설물명칭"] in POLE_KINDS and (pole_site is None or row["교차로번호"] == pole_site):
                e, n = local(float(row["poi_lat"]), float(row["poi_lon"]))
                poles.append(dict(x=e, y=-n, kind=row["시설물명칭"], facility_id=row["시설물ID"]))
    if route is None:
        east, north = local(lat, lon)
        centre = (east, -north)
    else:
        centre = [(0., 0.), (length, 0.)]
    return (ET.tostring(root, encoding="unicode"), lat0, lon0, centre, poles, filled,
            math.degrees(math.atan2(si, co)))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("out", type=Path)
    p.add_argument("kind", choices=("parametric", "corridor", "osm"))
    p.add_argument("--name", required=True)
    p.add_argument("--angles", type=float, nargs="+", default=[0, 90, 180, 270])
    p.add_argument("--lanes", type=int, default=4, help="lane total of each arm, both directions")
    p.add_argument("--arm", type=float, default=250., help="arm length in metres")
    p.add_argument("--pole-spacing", type=float, default=25.)
    p.add_argument("--pole-setback", type=float, default=1.5)
    p.add_argument("--count", type=int, default=2, help="corridor: junctions in a row")
    p.add_argument("--gap", type=float, default=250., help="corridor: distance between junction centres in metres")
    p.add_argument("--osm", type=Path)
    p.add_argument("--centre", type=float, nargs=2, metavar=("LAT", "LON"))
    p.add_argument("--route", type=float, nargs=4, metavar=("LAT_A", "LON_A", "LAT_B", "LON_B"),
                   help="osm: two junctions joined by a straight road; the site becomes a two-junction corridor")
    p.add_argument("--link-band", type=float, default=14.,
                   help="osm route: half-width in metres of the scored strip between the junction squares")
    p.add_argument("--poles", type=Path, help="CSV of inventoried facilities with poi_lat/poi_lon")
    p.add_argument("--pole-site", help="value of 교차로번호 to keep from the pole CSV")
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    site = dict(name=a.name, kind=a.kind, script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    if a.kind == "parametric":
        osm, lat0, lon0, centre, poles = parametric(a.angles, a.lanes, a.arm, a.pole_spacing, a.pole_setback)
        site.update(angles=a.angles, lanes=a.lanes, arm_m=a.arm, pole_spacing_m=a.pole_spacing,
                    pole_setback_m=a.pole_setback)
    elif a.kind == "corridor":
        osm, lat0, lon0, centres, poles = corridor(a.count, a.gap, a.lanes, a.arm, a.pole_spacing, a.pole_setback)
        centre = centres[0]
        site.update(count=a.count, gap_m=a.gap, lanes=a.lanes, arm_m=a.arm, pole_spacing_m=a.pole_spacing,
                    pole_setback_m=a.pole_setback, centres=[list(c) for c in centres])
    else:
        if (a.centre is None) == (a.route is None):
            p.error("osm needs exactly one of --centre and --route")
        osm, lat0, lon0, centre, poles, filled, turn = from_osm(
            a.osm, *(a.centre or (None, None)), a.poles, a.pole_site, a.route)
        site.update(osm=str(a.osm), osm_sha256=hashlib.sha256(a.osm.read_bytes()).hexdigest(), centre_latlon=a.centre,
                    lanes_filled=filled, default_lanes=DEFAULT_LANES,
                    poles_source=str(a.poles) if a.poles else None, pole_site=a.pole_site)
        if a.route is not None:
            # x of the site = distance along the road from the first junction; the real bearing is kept here.
            site.update(route_latlon=a.route, turned_deg=turn, centres=[list(c) for c in centre],
                        gap_m=centre[1][0], link_band_m=a.link_band)
            centre = centre[0]
    xodr = convert(osm, lat0, lon0)
    (a.out / f"{a.name}.xodr").write_text(xodr)
    site.update(xodr=f"{a.name}.xodr", xodr_sha256=hashlib.sha256(xodr.encode()).hexdigest(), origin_latlon=[lat0, lon0],
                centre=list(centre), poles=poles)
    (a.out / f"{a.name}.site.json").write_text(json.dumps(site, indent=1, ensure_ascii=False) + "\n")
    print(a.name, "roads", xodr.count("<road "), "junctions", xodr.count("<junction "), "poles", len(poles),
          "centre", [round(v, 1) for v in centre])
