import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from scripts.acquire_spatial_windows import WINDOWS
from scripts.report_spatial_transfer import first_quality, paired
from trc_cold_transfer import permute_poses_at_sites, district


class SpatialTransferTests(unittest.TestCase):
    def test_independent_windows(self):
        previous = [(126.5535,37.4875,126.5680,37.5001),(126.641,37.528,126.6555,37.5406),
                    (126.5690,37.4875,126.5835,37.5001)]
        for box in WINDOWS.values():
            x,y,u,v = map(float,box.split(","))
            self.assertAlmostEqual(u-x,.0145)
            self.assertAlmostEqual(v-y,.0126)
            for a,b,c,d in previous:
                self.assertTrue(u<a or c<x or v<b or d<y)
            previous.append((x,y,u,v))

    def test_poles_preserved_at_every_checkpoint(self):
        source=[1,45,2,91,46,47,0]
        for seed in (0,1,2):
            control=permute_poses_at_sites(source,seed)
            self.assertEqual(control,permute_poses_at_sites(source,seed))
            self.assertEqual(len(set(control)),len(source))
            self.assertNotEqual(control,source)
            self.assertEqual([i//district.GRID for i in source],[i//district.GRID for i in control])

    def test_joint_seed_rule(self):
        def metric(pct,ok=True):
            return {"road_pct":pct,"feasible":ok}
        self.assertEqual(paired(metric(45),[metric(i) for i in (30,40,50)]),5)
        self.assertIsNone(paired(metric(45),[metric(10,False),metric(40),metric(50)]))
        self.assertIsNone(paired(metric(45,False),[metric(40)]))

    def test_threshold_uses_feasible_returns(self):
        def met(n,ok):
            return dict(road_seen=n,feasible=ok)
        trace=dict(trace=[dict(sec=t,plan=dict(metrics=met(n,ok))) for t,n,ok in
                          [(1,98,False),(2,94,True),(4,95,True)]])
        self.assertEqual(first_quality(trace,met(100,True)),4)
        self.assertIsNone(first_quality(trace,met(110,True)))
        self.assertIsNone(first_quality(trace,met(100,False)))


if __name__=="__main__":
    unittest.main()
