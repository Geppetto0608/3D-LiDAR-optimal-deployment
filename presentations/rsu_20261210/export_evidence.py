"""Export small presentation tables from completed runs; no simulation or inference."""
import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path


def export(archive, workspace_results, out):
    out.mkdir(parents=True, exist_ok=True)
    hashes = {}

    def register(path):
        path = Path(path)
        key = path.relative_to(archive) if path.is_relative_to(archive) else path.relative_to(workspace_results)
        hashes[str(key)] = hashlib.sha256(path.read_bytes()).hexdigest()
        return path

    def read(path):
        return json.loads(register(path).read_bytes())

    def table(name, rows):
        with (out/name).open("w", newline="", encoding="utf8") as f:
            w = csv.DictWriter(f, rows[0], lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

    full = archive/"trc_carla_g1_20261208_r1"
    hand = archive/"trc_carla_handoff_20261208_r1"
    lib = archive/"trc_carla_library_k10_20261208_r1"
    m = read(full/"manifest.json")
    assert m["status"] == "complete" and m["completed_full_pose_drives"] == 3240
    assert read(hand/"state.json")["stage"] == read(lib/"state.json")["stage"] == "complete"
    cap = sum(v for k,v in m["timing"].items() if re.fullmatch(r"d\d+b\d+", k))
    pieces = {"prepare": m["timing"]["prepare"],
              "record_drives": sum(v for k,v in m["timing"].items() if k.startswith("record")),
              "pointcloud_capture": cap, "greedy_selection": m["timing"]["full"]}
    assert math.isclose(sum(pieces.values()), m["full_total_seconds"])
    table("g1_time.csv", [dict(stage=k, seconds=v) for k,v in
                           dict(**pieces, total=m["full_total_seconds"]).items()])
    lines = [json.loads(l) for l in register(full/"selection.jsonl").read_text().splitlines()]
    table("greedy.csv", [dict(k=k, candidate_evaluations=len(rows),
                              best_added_pose=max(rows,key=lambda x:x["ap"])["candidate"],
                              selection_ap50=max(x["ap"] for x in rows),
                              summed_candidate_seconds=sum(x["seconds"] for x in rows))
                         for k in (1,2) for rows in [[r for r in lines if r["k"]==k]]])
    rows = []
    choices = read(hand/"results/layout_learning.json")["choices"]
    for name, row in choices.items():
        p = read(hand/"results"/("pair-%d-%d.json" % tuple(row["ids"])))
        d = p["drives"]["2"]
        rows.append(dict(rule=name, pose_ids=";".join(map(str,row["ids"])), pooled_3drive_ap50=p["ap50"],
                         check_risk=row["test_risk"], visits=len(d["visits"]),
                         long_gap_visits=sum(v["longest_miss_ticks"]>=3 for v in d["visits"]),
                         unbroken=sum(e["unbroken"] for e in d["events"]), events=d["boundary_events"]))
    table("handoff.csv", rows)
    base = lib/"results"
    summary = read(base/"summary.json")
    frozen = read(base/"frozen_choices.json")
    rows = []
    prev = {phase:(base/phase/"vehicles.json").stat().st_mtime_ns for phase in ("selection","check")}
    for k in range(1,11):
        fields = {}
        for phase in prev:
            p = base/phase/f"k{k}.json"
            r = read(p)
            assert r["ids"] == summary["exact_k"][phase][str(k)]["ids"] and len(r["ids"]) == k
            fields[phase+"_ap50"] = r["ap50"]
            fields[phase+"_risk"] = r["risk"]
            end = p.stat().st_mtime_ns
            fields[phase+"_artifact_interval_s"] = (end-prev[phase])/1e9
            assert end >= prev[phase]
            prev[phase] = end
        d = r["drives"]["2"]
        visits = d["visits"]
        n = len(visits)
        total = d["boundary_events"]
        ok = sum(e["unbroken"] for e in d["events"])
        gaps = sum(v["longest_miss_ticks"]>=3 for v in visits)
        assert math.isclose(r["risk"], .5*(gaps/n + 1 - ok/total))
        rows.append(dict(k=k, pose_ids=";".join(map(str,r["ids"])), chosen_at_cap=frozen[str(k)],
                         **fields, visits=n, long_gap=gaps, never_seen=sum(v["hits"]==0 for v in visits),
                         boundary_events=total, unbroken=ok, gt_vehicle_frames=d["gt_vehicle_frames"],
                         fused_hits=d["fused_hits"], false_positives=d["false_positives"]))
    table("library_k.csv", rows)
    geo = read(full/"domain.json")
    ox,oy,_ = geo["origin"]
    configs = {result["k"]:set(map(int,result["pose_ids"].split(";"))) for result in rows}
    mounts = []
    for i,p in enumerate(geo["poses"]):
        x,y,z,yaw,pitch = p["pose"]
        mounts.append(dict(pose=i,site=p["site"],dx=x-ox,dy=y-oy,z=z,yaw=yaw,pitch=pitch,
                           k7=int(i in configs[7]),k9=int(i in configs[9])))
    table("junction_189_poses.csv",mounts)
    # G1 stores polygons in detector XY (CARLA local Y reflected).
    polygons = [[[x,-y] for x,y in poly] for poly in geo["polygons"]]
    (out/"junction_polygons.json").write_text(json.dumps(polygons)+"\n")
    for directory, names in {
        "prototype_full_grid_20261012": ["summary.csv","comparison_report/comparison.csv"],
        "trc_factorial_analysis_20261204_v1": ["effects.csv","feasibility.csv","phase_medians.csv","references.csv"]
    }.items():
        for name in names:
            src = register(workspace_results/directory/name)
            (out/(directory.split("_2026")[0]+"_"+src.name)).write_bytes(
                src.read_bytes().replace(b"\r\n", b"\n"))
    (out/"source_sha256.json").write_text(json.dumps(hashes, indent=2, sort_keys=True)+"\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("workspace_results", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    export(args.archive, args.workspace_results, args.out)
