import sys
import unittest
from collections import Counter
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trc_district_study as study


class DistrictTests(unittest.TestCase):
    def test_conditional_control(self):
        ids=[6,7,8,91,96]
        alt=study.site_conditioned(ids,1)
        self.assertEqual(Counter(i//20 for i in ids),Counter(i//20 for i in alt))
        self.assertEqual(len(alt),len(set(alt)))

    def test_shared_works_vs_enumeration(self):
        g=SimpleNamespace(xy=np.array([[0,0],[12,0],[24,0]]),mounts=[('a','가로등')]*3)
        edge={('a','b'):20.}
        routes={0:(0,25.,edge),1:(0,28.,edge),2:(1,20.,{})}
        ids=[0,1,20,40]
        mat=csr_matrix([[1,0,0],[0,0,0],[0,1,1],[0,1,0]])
        args=(routes,[[0],[1,2]],[('j','arm',0),('j','crosswalk',0)],[2,0],.4)
        opts=[]
        for n in range(4):
            for ix in combinations(range(4),n):
                m=study.evaluate(g,np.asarray(mat[list(ix)].sum(axis=0)).ravel(),[ids[i] for i in ix],*args)
                if m['feasible']:
                    opts.append(m['cost'])
        r=study.solve(g,ids,mat,dict(zip(ids,range(4))),*args)
        self.assertEqual(r['status'],'optimal')
        self.assertAlmostEqual(min(opts),r['metrics']['cost'])
        self.assertEqual(r['metrics']['shared_works_m'],20)
        self.assertEqual(r['metrics']['hubs'],1)
        self.assertAlmostEqual(r['metrics']['cost'],28+53*.02)
        r=study.solve(g,[0,40],mat,dict(zip(ids,range(4))),*args)
        self.assertEqual(r['status'],'infeasible')

    def test_hub_capacity_and_clearance(self):
        g=SimpleNamespace(xy=np.array([[i*10,0] for i in range(5)]),mounts=[('a','가로등')]*5)
        routes={i:(0,0.,{}) for i in range(5)}
        args=(routes,[[i] for i in range(5)],[('j','arm',i) for i in range(5)],[2]*5,.4)
        ids=[20*i for i in range(5)]
        mat=csr_matrix(np.eye(5))
        self.assertEqual(study.solve(g,ids,mat,dict(zip(ids,range(5))),*args)['status'],'infeasible')
        self.assertFalse(study.evaluate(g,np.ones(5),ids,*args)['feasible'])
        g.xy[1]=[2,0];routes[4]=(1,0.,{})
        self.assertEqual(study.solve(g,ids,mat,dict(zip(ids,range(5))),*args)['status'],'infeasible')


if __name__=='__main__':
    unittest.main()
