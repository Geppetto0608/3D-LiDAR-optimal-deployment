import math
import unittest
from types import SimpleNamespace
import numpy as np

from scripts.carla_detector_collect import cloud_local, box_local, split_plan
from scripts.carla_pointpillars_train import ap_allpoints


class DetectorDataTest(unittest.TestCase):
    def test_reflect_point_and_heading_together(self):
        matrix=np.array([[0,-1,0,10],[1,0,0,20],[0,0,1,3],[0,0,0,1]],float)
        origin=np.array([8,19,2.])
        pts=cloud_local(np.array([[1,0,0,.25],[100,0,0,1]],np.float32),matrix,origin)
        box=box_local(matrix,SimpleNamespace(x=2,y=1,z=.8),origin)
        np.testing.assert_allclose(pts,[[2,-2,1,.25]])
        np.testing.assert_allclose(box,[2,-1,1,4,2,1.6,-math.pi/2])

    def test_junction_and_drive_split(self):
        plan=split_plan()
        a,b=({j for group,j,_ in plan if group==k} for k in ("train","val"))
        self.assertFalse(a&b)
        self.assertEqual(len(plan),len({s for _,_,s in plan}))

    def test_ap_is_pooled_and_counts_unseen_gt(self):
        self.assertEqual(ap_allpoints([(.8,True)],2),50.)
        self.assertEqual(ap_allpoints([(.9,False),(.8,True)],1),50.)
        self.assertEqual(ap_allpoints([],3),0.)
