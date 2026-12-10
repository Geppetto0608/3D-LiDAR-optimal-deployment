import tempfile
import unittest
from pathlib import Path

import numpy as np

from scripts.carla_library_k10 import FleetObserver, at_most, project_layout, read, vehicle_ids
from scripts.carla_handoff import metrics


class K10Test(unittest.TestCase):
    def test_no_forced_extra_sensor(self):
        rows={1:dict(k=1,ap50=65.,risk=.1),2:dict(k=2,ap50=65.7,risk=.2),
              3:dict(k=3,ap50=72.,risk=None)}
        self.assertEqual(at_most(rows,3),1)
        self.assertIsNone(at_most({3:rows[3]},3))
        rows[2]["ap50"]=67.
        self.assertEqual(at_most(rows,2),2)

    def test_projection_handedness_and_side(self):
        geo=dict(poses=[dict(site=0,pose=[0,4,3,45,-10]),dict(site=0,pose=[0,4,3,-45,-10])])
        src=[dict(branch_id="east",installation_line_id="left",u=.5,z_m=3,pitch_deg=-10,relative_yaw_deg=45.)]
        args=geo,{"east":[1,0]},{("east","left"):[(.5,0)]},{0:[0,1]},[0],src
        self.assertEqual(project_layout(*args)[0]["id"],1)
        src[0]["installation_line_id"]="right"
        self.assertIsNone(project_layout(*args))

    def test_multisensor_handoff_and_id(self):
        yes=np.ones((12,1),bool)
        j=yes.copy()
        j[:6]=False
        views=np.zeros((10,12,1),bool)
        views[8,:7]=True
        views[9,6:]=True
        r=metrics(yes,j,yes,*views)
        switch,=r["sensor_switches"]
        self.assertEqual((switch["from_index"],switch["to_index"],switch["dual_ticks"]),(8,9,1))
        self.assertEqual(r["events"][0]["dual_single_hits"],1)
        self.assertNotEqual(vehicle_ids("a",1),vehicle_ids("b",1))

    def test_ten_channel_outputs_and_zero_hit_vehicle(self):
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t)
            ids=list(range(10))
            obs=FleetObserver({"polygons":[[[-1,-1],[-1,1],[1,1],[1,-1]]]},
                              [dict(k=10,ids=ids)],folder,[{"log_sha256":"record"}])
            for tick in range(200):
                boxes=np.array([[0 if tick>=50 else 2,0],[2,0]])
                obs.labels(0,tick,boxes,np.ones(2,bool),2)
            def score(layout):
                for tick in range(200):
                    obs.frame(0,tick,[0],1)
                return dict(ap=50.)
            r=obs.evaluate(score)
            self.assertEqual(r[10]["ap50"],50.)
            with np.load(folder/"k10-d0.npz",allow_pickle=False) as f:
                self.assertEqual(f["single"].shape,(10,200,2))
                self.assertEqual(f["vehicle_ids"].tolist(),["record:v000","record:v001"])
                self.assertFalse(f["fused"][:,1].any())
            rows=read(folder/"k10.json")["drives"]["0"]["visits"]
            self.assertEqual(rows[1]["longest_miss_ticks"],200)
            self.assertEqual(rows[1]["vehicle_id"],"record:v001")
