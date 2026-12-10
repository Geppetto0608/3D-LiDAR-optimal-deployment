import tempfile
import unittest
from pathlib import Path

import numpy as np
from scripts.carla_g1_cost import order, roi, read
from scripts.carla_g1_select import Reader, compatible, forward


class G1Test(unittest.TestCase):
    def setUp(self):
        self.poses=[dict(site=i//2,pose=[i//2*4,0,5,i%2*5,-10]) for i in range(10)]

    def test_full_order_and_calibration_prefix(self):
        ids=order(self.poses)
        self.assertEqual(ids,order(self.poses))
        self.assertEqual(sorted(ids),list(range(len(self.poses))))
        self.assertEqual(len({self.poses[i]["site"] for i in ids[:4]}),4)

    def test_selector_recomputes_fused_layout(self):
        seen=[]
        def score(ids):
            seen.append(tuple(ids))
            return {"ap":20 if ids==[1] else 30 if ids==[1,6] else 5}
        self.assertEqual(forward(self.poses,score,lambda *args:None),([1,6],30))
        self.assertEqual(len(seen),18)
        self.assertNotIn((1,0),seen)
        self.assertFalse(compatible(self.poses[1],dict(site=100,pose=[3.99,0,5,0,0])))

    def test_roi_union_overlapping_and_separate_lanes(self):
        square=lambda x:[[x,0],[x+2,0],[x+2,2],[x,2]]
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            roi(root,{"polygons":[square(0),square(1),square(10)]})
            parts=read(root/"roi.json")
            self.assertEqual(len(parts),2)
            self.assertTrue(all(not p["holes"] for p in parts))

    def test_stream_offsets_and_byte_count(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            pts=np.arange(12,dtype="<f4").reshape(3,4)
            (root/"p7.bin").write_bytes(pts.tobytes())
            rec={"counts":{"7":[1,0,2]+[0]*197}}
            r=Reader(root,7,rec)
            np.testing.assert_array_equal(r[2],pts[1:])
            self.assertEqual(len(r[1]),0)
            rec["counts"]["7"][0]=0
            with self.assertRaises(ValueError):
                Reader(root,7,rec)
