import unittest

import numpy as np

from src.methods.adaptive_pose_query import feedback_batch, geometry_seed, initial_prefix
from trc_adaptive_query import first


class ProposalTest(unittest.TestCase):
    grid = [(3., 0., -10.), (5., 0., -20.)]
    xy = np.array([[0., 0.], [100., 0.], [200., 0.]])
    targets = np.array([[0., 0., 1.5], [200., 0., 1.5], [100., 0., 1.5]])

    def test_geometry_and_fill(self):
        ids = geometry_seed(self.xy, self.grid, 6)
        self.assertEqual(len(set(ids)), 6)
        self.assertEqual([p//2 for p in ids[:3]], [1, 0, 2])
        self.assertEqual(geometry_seed(self.xy,self.grid,3), ids[:3])
        seeds, n = initial_prefix([5,5,1], ids, 4)
        self.assertEqual((n,seeds[:2],len(set(seeds))), (2,[5,1],4))

    def test_feedback_obeys_observed_demand(self):
        def choose(seen, queried, floor, n):
            return feedback_batch(self.xy,np.ones(3),self.grid,self.targets,2,
                                  np.asarray(seen,dtype=bool),queried,floor,n)
        self.assertEqual(choose([0,0,0],[],1,1)[0]//2,1)
        self.assertEqual(choose([1,0,1],[0,2],1,1)[0]//2,2)
        self.assertEqual(set(choose([0,0,0],[0,1,2,4],1,2)), {3,5})

    def test_hits_are_feasible_and_checkpointed(self):
        def row(q, feasible, pct):
            return dict(q=q,plan=dict(metrics=dict(feasible=feasible,road_pct=pct)))
        trace = [row(32,False,25), row(64,True,15), row(96,True,20)]
        self.assertEqual(first(trace,20)["q"],96)
        self.assertIsNone(first(trace,25))


if __name__ == "__main__":
    unittest.main()
