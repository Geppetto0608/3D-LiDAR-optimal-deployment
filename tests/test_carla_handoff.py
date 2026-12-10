import tempfile
from pathlib import Path
import unittest

import numpy as np

from scripts.carla_handoff import metrics, Observer, plan, local_learning, optical


class HandoffTest(unittest.TestCase):
    def test_same_recall_different_gaps(self):
        valid=np.ones((12,1),bool)
        j=valid.copy()
        j[:6]=False
        hit=valid.copy()
        hit[[2,5,8]]=False
        first=metrics(valid,j,hit,hit,hit)
        hit[:]=True
        hit[4:7]=False
        second=metrics(valid,j,hit,hit,hit)
        self.assertEqual(first["fused_hits"],second["fused_hits"])
        self.assertEqual((first["long_gap_visit_fraction"],second["long_gap_visit_fraction"]),(0.,1.))
        self.assertEqual(second["p95_longest_gap_seconds"],.3)
        self.assertEqual(second["unbroken_fraction"],0.)

    def test_switches_zero_overlap_and_fused_only(self):
        valid=np.ones((15,1),bool)
        j=valid.copy()
        j[:7]=False
        a,b=~j,j.copy()
        b[7:9]=False
        result=metrics(valid,j,valid,a,b)
        event,=result["events"]
        switch,=result["sensor_switches"]
        self.assertEqual((event["dual_single_hits"],event["fused_only_hits"]),(0,2))
        self.assertTrue(switch["unbroken"])
        self.assertEqual((switch["first"],switch["last"],switch["neither_ticks"]),(6,9,2))

    def test_roi_exit_and_reentry_never_bridged(self):
        valid=np.ones((12,1),bool)
        valid[4:8]=False
        j=valid.copy()
        j[:3]=False
        hit=np.zeros_like(valid)
        r=metrics(valid,j,hit,hit,hit)
        self.assertEqual(len(r["visits"]),2)
        self.assertEqual(r["long_gap_visit_fraction"],1)
        self.assertEqual(r["censored_events"],1)
        self.assertIsNone(r["unbroken_fraction"])

    def test_roi_index_maps_back_to_fixed_fleet(self):
        geo={"polygons":[[[-1,-1],[-1,1],[1,1],[1,-1]]]}
        with tempfile.TemporaryDirectory() as t:
            o=Observer(geo,{},Path(t))
            o.labels(0,0,np.array([[90,90],[0,0],[5,5]]),np.array([False,True,True]),3)
            o.hits={0:np.zeros((200,3),bool)}
            o.fp,o.frames={0:0},{0:0}
            o.frame(0,0,[1],2)
            self.assertEqual(o.hits[0][0].tolist(),[False,False,True])
            self.assertEqual(o.fp[0],1)

    def test_geometry_determinism_and_ue_pitch(self):
        self.assertEqual(optical([0,0,5,0,-10],np.array([[20,0,0],[20,0,15],[120,0,0]])).tolist(),
                         [True,False,False])
        geo=dict(junction=1,town="dev",sites=list(range(4)),origin=[0,0,0],
                 poses=[dict(site=i,pose=[i*10,10,3,0,-10]) for i in range(4)],
                 polygons=[[[-5,-5],[5,-5],[5,5],[-5,5]],[[5,0],[5,2],[7,2],[7,0]]])
        self.assertEqual(plan(geo),plan(geo))
        self.assertEqual(plan(geo)["sampled_pairs"],6)

    def test_test_drive_does_not_affect_ranker(self):
        rows=[dict(pair=dict(ids=[i,99],route_union=.7,route_double=i/13,boundary_double=i/14,pole_gap_m=10+i),
                   drives={str(d):dict(long_gap_visit_fraction=i/20,unbroken_fraction=.8) for d in range(3)})
              for i in range(12)]
        a=local_learning(rows)
        for row in rows:
            row["drives"]["2"]["unbroken_fraction"]=None
        b=local_learning(rows)
        self.assertEqual(a["status"],"fit")
        self.assertEqual(a["predictions"],b["predictions"])
        self.assertEqual(a["choices"]["learned"]["ids"],b["choices"]["learned"]["ids"])
        self.assertIsNone(b["choices"]["learned"]["test_risk"])
        for row in rows:
            row["drives"]["1"]["unbroken_fraction"]=None
        self.assertEqual(local_learning(rows)["status"],"insufficient_support")
