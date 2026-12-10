import itertools
import math
import unittest

import numpy as np

from src.methods import condition_siting as cs
from trc_condition_transfer import frame, project, GRID
from shapely.geometry import LineString
from types import SimpleNamespace
from trc_yeongjong_network import GRID as POSES


class ConditionDecisionTest(unittest.TestCase):
    def test_angle_and_packing(self):
        xy=np.array([[10.,0.],[20.,0.],[-10.,0.],[5.,5.*math.sqrt(3)]])
        targets=np.array([[0.,0.,1.5],[0.,5.,1.5]])
        _,angles=cs.opportunity(xy,range(4),targets,np.array([True,False]))
        self.assertEqual([angles[0,j] for j in (1,2,3)],[0,1,1])
        self.assertEqual(cs.bits([0,1,0,0,0,0,0,0,1]),258)

    def test_bruteforce_oracle(self):
        rng=np.random.default_rng(94)
        xy=np.array([[-12.,0.],[0.,8.],[0.,10.],[15.,0.],[2.,-12.]])
        costs=np.array([1.0,1.2,1.3,1.1,1.8])
        t=np.c_[rng.uniform(-7.,7.,(13,2)),np.ones(13)]
        pri=np.arange(13)<7
        _,ang=cs.opportunity(xy,range(len(xy)),t,pri)
        for step in range(6):
            masks=rng.random((10,len(t)))<.60
            ids=list(range(step%3,10))
            for double in (False,True):
                opts=[]
                for k in (1,2):
                    for plan in itertools.combinations(ids,k):
                        sites=[p//2 for p in plan]; cost=sum(costs[sites])
                        if cost>2.7+1e-9 or (k==2 and np.linalg.norm(xy[sites[0]]-xy[sites[1]])<4):
                            continue
                        union=masks[list(plan)].any(axis=0); n=union.sum()
                        eligible=0
                        for j in np.flatnonzero(pri):
                            if not double:
                                eligible+=int(union[j])
                            elif k==2 and masks[list(plan),j].all():
                                a,b=xy[sites]-t[j,:2]
                                deg=abs(math.degrees(math.atan2(a[0]*b[1]-a[1]*b[0],a@b)))
                                eligible+=int(deg>=60.)
                        if n>=3 and eligible>=4:
                            opts.append((round(float(cost),9),-n,-eligible,k,plan))
                r=cs.solve(ids,{i:cs.bits(masks[i]) for i in ids},costs,xy,2,cs.bits(pri),ang,13,double)
                self.assertEqual(len(opts),r["feasible_plans"])
                self.assertEqual(list(min(opts)[-1]) if opts else None,
                                 r["plan"]["ids"] if r["plan"] else None)

    def test_projection_respects_closed_side(self):
        lines=[LineString([(80,90),(100,90)])]
        self.assertEqual(frame(lines,{0:"east"},[85,92])[:2],("east","left"))
        sites={0:("east","left",.30),1:("east","right",.28),2:("east","left",.75)}
        poses=np.array([[0,0,z,y,p] for _ in sites for z,y,p in POSES])
        layout={"ids":[17],"poses":[dict(branch_id="east",installation_line_id="left",u=.3,
                              z_m=3.,pitch_deg=-20.,relative_yaw_deg=15.)]}
        def proj(allowed):
            return project(SimpleNamespace(poses=poses),{"sites":sites,"bearings":{"east":0.}},layout,allowed)
        self.assertEqual(proj([1]),[])
        self.assertEqual(proj([1,2])[0]["pose"]//GRID,2)


if __name__=="__main__":
    unittest.main()
