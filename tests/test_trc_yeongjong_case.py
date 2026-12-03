"""Replay the published planning pilot, including all finite pose masks."""
import csv
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
from pyproj import Transformer

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import trc_yeongjong_case as case
from src.core.visibility import MeshVisibility


def direct_masks(site):
    import open3d as o3d
    xyz = [[-150, -150, 0], [150, -150, 0], [150, 150, 0], [-150, 150, 0]]
    faces = [[0, 1, 2], [0, 2, 3]]
    for block in site["blocks"]:
        edge = list(block.exterior.coords)
        for a, b in zip(edge, edge[1:]):
            k = len(xyz)
            xyz.extend([[*a, 0], [*b, 0], [*b, 9], [*a, 9]])
            faces.extend([[k, k+1, k+2], [k, k+2, k+3]])
    mesh = o3d.geometry.TriangleMesh(o3d.utility.Vector3dVector(xyz),
                                     o3d.utility.Vector3iVector(faces))
    targets = np.column_stack((site["targets"], np.full(len(site["targets"]), 1.5)))
    optics = SimpleNamespace(h_fov_deg=360, v_fov_deg=26.9, max_range_m=30)
    scene = MeshVisibility(mesh, targets, optics)
    return np.array([scene.mask(pose) for pose in site["poses"]])


class PublicGeometryPilot(unittest.TestCase):
    def test_all_published_rows(self):
        out = case.DATA / "decision_pilot_v1"
        manifest = json.loads((out / "manifest.json").read_text())
        for name, sha in manifest["source_sha256"].items():
            path = Path(case.__file__) if name == Path(case.__file__).name else case.DATA / name
            self.assertEqual(case.digest(path), sha, name)
        with (out / "decisions.csv").open() as f:
            rows = list(csv.DictReader(f))
        expected = {(str(i), str(l), m) for i in (11305, 11313, 11319, 11343) for l in (0, 1)
                    for m in ("geometry", "library", "full_swap", "full_exact")}
        self.assertEqual({(r["site"], r["new_limit"], r["method"]) for r in rows}, expected)
        self.assertEqual(len(rows), len(expected))
        frozen = json.loads((case.DATA / "source_k2.json").read_text())
        poi = pd.read_csv(case.DATA / "four_sites_100m_poi.csv")
        graph = case.road_graph(case.DATA / "map.osm.gz")
        proj = Transformer.from_crs(4326, 32652, always_xy=True)
        domains = json.loads((out / "domains.json").read_text())
        for item in pd.read_csv(case.DATA / "four_sites_100m_counts.csv").to_dict("records"):
            sid = item["교차로번호"]
            site = case.make_site(np.array(proj.transform(item["경도"], item["위도"])),
                                  poi[poi["교차로번호"] == sid], graph)
            dom = domains[str(sid)]
            np.testing.assert_allclose(site["targets"], dom["targets_local"])
            np.testing.assert_allclose(site["poses"][::8, :2], [p["xy"] for p in dom["poles"]])
            self.assertEqual([p[0] for p in site["poles"]], [p["id"] for p in dom["poles"]])
            nr, existing = site["nroad"], site["existing"]
            ids = list(range(len(site["poses"])))
            direct = direct_masks(site)
            packed = case.visibility(site, ids)
            clear = case.visibility(dict(site, blocks=[]), ids)
            self.assertEqual(packed, clear, "Revisit the paper's zero mapped occlusion claim")
            for j, flags in enumerate(direct):
                self.assertEqual(packed[j], sum(1 << int(i) for i in np.flatnonzero(flags)),
                                 (sid, j))
            old = case.proposals(site, frozen, ids[:existing], 24)
            new = case.proposals(site, frozen, ids[existing:], 8)
            for row in (r for r in rows if r["site"] == str(sid)):
                method, limit = row["method"], int(row["new_limit"])
                pool = (old[method] + (new[method] if limit else []) if method in old else
                        ids[:len(ids) if limit else existing])
                self.assertEqual(len(set(pool)), int(row["queries"]))
                ai, bi = np.triu_indices(len(pool), 1)
                a, b = np.array(pool)[ai], np.array(pool)[bi]
                union = direct[a] | direct[b]
                valid = ((np.linalg.norm(site["poses"][a,:2]-site["poses"][b,:2], axis=1) >= 4)
                         & ((a >= existing).astype(int) + (b >= existing) <= limit)
                         & (union[:, nr:].sum(axis=1) >= np.ceil(.6*(direct.shape[1]-nr))))
                self.assertTrue(valid.any() and row["feasible"] == "True")
                p, q = json.loads(row["selected"])
                self.assertTrue(np.any(valid & (((a==p)&(b==q)) | ((a==q)&(b==p)))))
                seen = direct[p] | direct[q]
                if method != "full_swap":
                    self.assertEqual(seen[:nr].sum(), union[valid,:nr].sum(axis=1).max())
                self.assertAlmostEqual(100*seen[:nr].mean(), float(row["approach_pct"]))
                self.assertEqual(seen[nr:].sum(), int(row["critical_seen"]))
                self.assertEqual(len(seen)-nr, int(row["critical_total"]))
                self.assertEqual(sum(j>=existing for j in (p,q)), int(row["new_used"]))
                gaps = [int(np.diff(np.flatnonzero(np.r_[True, arm, True])).max()-1)
                        for arm in seen[:nr].reshape(-1,50)]
                self.assertEqual(gaps, json.loads(row["gap_by_arm_m"]))
                self.assertEqual(max(gaps), int(row["worst_gap_m"]))


if __name__ == "__main__":
    unittest.main()
