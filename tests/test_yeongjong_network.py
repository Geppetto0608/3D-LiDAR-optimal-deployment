"""Focused regressions for network-level placement, not performance claims."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trc_yeongjong_network as net


class NetworkCase(unittest.TestCase):
    def setUp(self):
        self.g=SimpleNamespace(xy=np.array([[0.,0.],[3.,0.],[12.,0.]]),cost=np.array([1.,1.,1.5]),
                               nr=4,nc=2,weights=np.ones(4))
        self.ids=[0,20,40]
        self.mat=csr_matrix([[1,1,0,0,1,0],[0,1,1,0,1,0],[0,0,0,1,0,1]],dtype=np.int32)

    def test_cost_and_service(self):
        ids,v=net.select(self.g,self.ids,self.mat,2,True,1.)
        self.assertEqual(len(ids),2)
        self.assertEqual(v['critical_seen'],2)
        self.assertEqual(v['relative_cost'],2.5)
        self.assertGreaterEqual(v['min_gap_m'],4.)
        self.assertTrue(v['feasible'])
        _,v=net.select(self.g,self.ids,self.mat,1,True,1.)
        self.assertFalse(v['feasible'])
        self.assertEqual(v['critical_seen'],1)

    def test_no_coincident_or_close_sites(self):
        for ids in ([0,1],[0,20]):
            with self.assertRaises(ValueError):
                net.evaluate(self.g,ids,np.zeros(6),2,None,0)

    def test_spatial_control(self):
        sites=np.array([0,4,7])
        order=net.spread(sites)
        self.assertEqual(set(np.array(order[:3])//len(net.GRID)),set(sites))
        self.assertEqual(len(order),len(set(order)))

    def test_public_geometry_masks(self):
        g=net.geometry()
        # Two orientations at the same site/height share LOS, not orientation rows.
        session=net.VisibilitySession(g)
        a,wa=session.query([0])
        b,wb=session.query([1])
        together,batch=net.visibility(g,[0,1])
        np.testing.assert_array_equal(np.vstack([a.toarray(),b.toarray()]),together.toarray())
        self.assertEqual((wa['xyz'],wb['xyz'],wb['segments_checked']),(1,0,0))
        self.assertEqual(wa['segments_checked'],batch['segments_checked'])
        ids=np.linspace(0,len(g.poses)-1,num=51,dtype=int)
        masks,_=net.visibility(g,ids)
        direct=net.independent(g)
        for j,i in enumerate(ids):
            self.assertTrue(np.array_equal(np.flatnonzero(direct.mask(g.poses[i])),
                                           masks.indices[masks.indptr[j]:masks.indptr[j+1]]))
        for sites in (np.array([i for i,s in enumerate(g.mounts) if s[1]=='가로등']),np.arange(len(g.mounts))):
            proposals=net.transfer(g,sites,net.sources()[0])
            self.assertGreater(len(proposals),0)
            self.assertEqual(len(set(proposals)),len(proposals))
            self.assertTrue(set(np.array(proposals)//len(net.GRID)).issubset(sites))


if __name__=='__main__':
    unittest.main()
