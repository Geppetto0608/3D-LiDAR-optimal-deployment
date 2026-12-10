import gzip
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trc_cheongna_reopt import contrasts, excluded, filtered_map


class SurfaceTests(unittest.TestCase):
    def test_filter(self):
        for tags, a, b in [({}, False, False), ({"layer": "0", "tunnel": "no"}, False, False),
                           ({"layer": "-1"}, True, True), ({"tunnel": "yes"}, True, True),
                           ({"bridge": "yes"}, True, False), ({"layer": "1"}, True, False)]:
            self.assertEqual((excluded(tags, "at_grade"), excluded(tags, "no_tunnel")), (a, b))

    def test_keep_other_way_roles(self):
        xml = b'<osm><way id="3"><tag k="highway" v="primary"/><tag k="building" v="yes"/><tag k="tunnel" v="yes"/></way></osm>'
        with tempfile.TemporaryDirectory() as d:
            src, dest = (Path(d) / f for f in ["raw.gz", "derived.gz"])
            src.write_bytes(gzip.compress(xml))
            self.assertEqual(filtered_map(src, dest, "at_grade")[0]["way"], "3")
            self.assertEqual(gzip.decompress(src.read_bytes()), xml)
            with gzip.open(dest) as f:
                way = ET.parse(f).find("way")
            self.assertIsNone(way.find("tag[@k='highway']"))
            self.assertIsNotNone(way.find("tag[@k='building']"))

    def test_joint_seed_rule(self):
        methods = ["library", "full", "geometry"] + [f"{name}_{s}" for name in ("same_sites","source_null","random") for s in range(3)]
        rows = [dict(method=m, k=k, critical_ratio=t, road_pct=95 if m=="library" else 90,
                     feasible=not (t==.6 and m=="random_2")) for k in (16,32) for t in (.3,.6) for m in methods]
        self.assertEqual(contrasts(rows)["random"], dict(feasible=10,total=12,joint=2,library_minus_pp=5))


if __name__ == "__main__":
    unittest.main()
