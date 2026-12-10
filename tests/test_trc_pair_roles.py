import unittest

import numpy as np

from src.methods.pair_roles import descriptor, estimate, source_cells, station_bin


class RoleTest(unittest.TestCase):
    def test_service_bins_and_boundaries(self):
        np.testing.assert_array_equal(station_bin([4.9,5,9.9,10,24.9,25,30,30.1]),[-1,0,0,1,3,4,4,-1])
        center=np.array([50.,50.])
        targets=np.array([[50,40,1.5],[60,51,1.5],[50,60,1.5],[50,40,2],[56,40,1.5]])
        cells,branches=source_cells(targets,center,False)
        self.assertEqual(branches,["east","west","south"])
        np.testing.assert_array_equal(cells,[11,1,-1,-1,-1])

    def test_joint_and_directional_are_distinct(self):
        poses=np.array([[-5.,0.],[5.,0.]])
        targets=np.array([[0.,0.,1.5],[12.,0.,1.5],[13.,0.,1.5],[14.,0.,1.5]])
        cells=np.array([0,0,1,1])
        r=descriptor(poses,targets,cells,2,0,1,np.array([1,1,1,0],bool),np.array([1,1,0,1],bool))
        self.assertEqual(r,dict(a_only=[0,1],b_only=[0,1],both=[2,0],directional=[1,0]))

    def test_score_uses_named_pair_and_empty_not_zero(self):
        book=dict(branches=["south"],denominator=[10,10,10,0,10],
                  pairs={"2:7":dict(directional=[10,0,5,0,0])})
        score,info=estimate(book,[7,2],"south",[1,3,2,4,0])
        self.assertEqual(score,6.)
        self.assertEqual(info["empty_bin_fallback"],[3])
        with self.assertRaises(KeyError):
            estimate(book,[1,2],"south",[1]*5)


if __name__=="__main__":
    unittest.main()
