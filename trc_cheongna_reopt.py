"""Re-optimize the frozen Cheongna cases after changing the served road layers."""
import argparse
import gzip
import shutil
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from statistics import mean

import numpy as np

import trc_district_study as study
from scripts.report_trc_district import replay

net = study.net
RULES = net.BASE / "docs/research/TRC_CHEONGNA_REOPT_PROTOCOL.md"
MODES = ("at_grade", "no_tunnel")


def excluded(tags, mode):
    if mode not in MODES:
        raise ValueError(mode)
    layer = float(tags.get("layer", "0"))
    if not np.isfinite(layer):
        raise ValueError("Non-finite road layer")
    underground = (tags.get("tunnel", "no") != "no" or layer < 0
                   or tags.get("location") in {"underground", "underwater"})
    return underground or (mode == "at_grade" and
                           (layer != 0 or tags.get("bridge", "no") != "no" or tags.get("location") == "elevated"))


def filtered_map(original, dest, mode):
    with gzip.open(original) as stream:
        tree = ET.parse(stream)
    removed = []
    for way in tree.findall("way"):
        tags = {t.get("k"): t.get("v") for t in way.findall("tag")}
        if tags.get("highway") in net.old.ROAD and excluded(tags, mode):
            removed.append({"way": way.get("id"), "tags": tags})
            # Keep nodes, buildings, extents and any non-road role of the same way.
            way.remove(way.find("tag[@k='highway']"))
    with dest.open("xb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as f:
        tree.write(f, encoding="utf-8", xml_declaration=True)
    return removed


def contrasts(rows):
    lookup = {(r["method"], r["k"], r["critical_ratio"]): r for r in rows}
    cells = [(k, t) for k in (16, 32) for t in (.3, .6)]
    out = {}
    for method in ("library", "same_sites", "source_null", "random", "geometry", "full"):
        names = [method] if method in {"library", "geometry", "full"} else [f"{method}_{s}" for s in study.SEEDS]
        diffs, fulfilled = [], 0
        for cell in cells:
            baseline = [lookup[n, *cell] for n in names]
            fulfilled += sum(r["feasible"] for r in baseline)
            lib = lookup["library", *cell]
            if lib["feasible"] and all(r["feasible"] for r in baseline):
                diffs.append(lib["road_pct"] - mean(r["road_pct"] for r in baseline))
        out[method] = dict(feasible=fulfilled, total=len(names)*len(cells), joint=len(diffs),
                           library_minus_pp=mean(diffs) if diffs else None)
    net.check(len(lookup) == len(rows) == 48, "Invalid factorial")
    return out


def weighted_targets(g):
    return Counter(map(tuple, np.column_stack((g.targets[:g.nr], g.weights))))


def run(original, previous, out):
    old_state = net.read(previous / "manifest.json")
    pair_path = previous / "cheongna/pair_domain.json"
    net.check(old_state["status"] == "complete" and net.old.digest(original) == study.EXT_SHA
              and net.old.digest(pair_path) == old_state["artifacts"]["cheongna/pair_domain.json"],
              "Unverified inputs")
    pair = net.read(pair_path)["pair"]
    sources, pins = net.sources()
    net.check(pins == old_state["sources"], "Source library changed")
    nulls = {s: study.source_null(s, pins) for s in study.SEEDS}
    base = net.geometry(original, study.EXT_SHA)
    base_rows = weighted_targets(base)
    out.mkdir(parents=True, exist_ok=False)
    snapshot = out / "source"
    snapshot.mkdir()
    files = [Path(__file__), Path(study.__file__), Path(net.__file__), Path(net.old.__file__),
             net.BASE / "scripts/report_trc_district.py", net.BASE / "src/core/visibility.py",
             net.BASE / "src/environment.py", RULES]
    for file in files:
        shutil.copyfile(file, snapshot / file.name)
    state = dict(status="running", started=net.now(), rules=net.old.digest(RULES),
                 inputs=base.hashes, source_library=pins, pair=pair, runs={},
                 baseline_manifest_sha256=net.old.digest(previous / "manifest.json"),
                 code={f.name: net.old.digest(f) for f in files})
    study.save(out / "manifest.json", state)
    try:
        for mode in MODES:
            dest = out / mode
            dest.mkdir()
            osm = dest / "cheongna.osm.gz"
            removed = filtered_map(original, osm, mode)
            g = net.geometry(osm, net.old.digest(osm))
            smaller = weighted_targets(g)
            net.check(0 < g.nr < base.nr and smaller <= base_rows, "Road domain not a proper subset")
            np.testing.assert_array_equal(g.targets[g.nr:], base.targets[base.nr:])
            actual_pair = study.pair_domain(g)[1]
            net.check(list(actual_pair) == pair, "Selected pair changed; no replacement allowed")
            study.save(dest / "sites.json", [dict(id=s[0], kind=s[1], xy=s[2].tolist(), yaw_base=s[3])
                                             for s in g.mounts])
            rows = study.mechanism(g, sources, nulls, dest)
            study.cost_study(g, sources, dest)
            costs = net.read(dest / "cost.json")
            dom = net.read(dest / "pair_domain.json")
            count = replay(g, dom, costs["rows"])
            state["runs"][mode] = dict(
                excluded=removed, derived_sha256=net.old.digest(osm), road=g.nr, critical=g.nc,
                sites=len(g.xy), length_m=float(g.weights.sum()), pool_contrasts=contrasts(rows),
                direct_network_pose_checks=net.read(dest / "mechanism.json")["verified_masks"],
                direct_pair_pose_checks=costs["verified_pose_masks"], replayed_cost_poses=count)
        state.update(status="complete", artifacts={str(f.relative_to(out)): net.old.digest(f)
                     for mode in MODES for f in sorted((out / mode).iterdir())})
    except Exception as error:
        state.update(status="failed", error=str(error))
        raise
    finally:
        state["finished"] = net.now()
        study.save(out / "manifest.json", state)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("original", "previous", "out"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    run(args.original, args.previous, args.out)
