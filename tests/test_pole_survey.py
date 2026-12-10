from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import trc_pole_survey as survey


class PoleSurveyTests(unittest.TestCase):
    def evidence(self):
        return {"checks":{k:dict(status="yes",date="2026-12-06",ref="fixture") for k in survey.CHECKS},
                "allowed_poses":[3],"mask_evidence":dict(ref="fixture",date="2026-12-06",
                   basis="surveyed_occlusion",all_targets_assessed=True),"observed":{"3":[0,2]}}

    def test_unknown_is_not_zero_or_denial(self):
        e=self.evidence();e["observed"]=None
        self.assertEqual(survey.adjudicate(e,[3,4],3),("unknown",{}))
        e["checks"]["mount_and_permission"]["status"]="no"
        self.assertEqual(survey.adjudicate(e,[3,4],3),("excluded",{}))

    def test_observed_masks_must_be_complete_and_independent(self):
        e=self.evidence()
        self.assertEqual(survey.adjudicate(e,[3,4],3),("cleared",{3:5}))
        e["observed"]={"3":[4]}
        with self.assertRaises(ValueError):
            survey.adjudicate(e,[3,4],3)
        e=self.evidence();e["mask_evidence"]["basis"]="same_planning_map"
        with self.assertRaises(ValueError):
            survey.adjudicate(e,[3,4],3)
        e=self.evidence();e["allowed_poses"].append(4)
        with self.assertRaises(ValueError):
            survey.adjudicate(e,[3,4],3)

    def test_service_priority_supplements_only_until_budget(self):
        xy=np.c_[np.arange(10)*10,np.zeros(10)]
        g=SimpleNamespace(xy=xy,targets=np.c_[xy[:4],np.ones(4)],cost=np.ones(10),
                          mounts=[(str(i),) for i in range(10)])
        order=survey.proximity_order(g,list(range(10)),[(1,"arm",0),(1,"crosswalk",0)],[[0,1],[2,3]],[9])
        self.assertEqual(order[0],9);self.assertEqual(len(set(order)),8)

    def test_no_second_pose_on_same_pole_or_nearby(self):
        g=SimpleNamespace(xy=np.array([[0,0],[3,0],[8,0]]),targets=np.zeros((2,3)),
                          mounts=[(str(i),"가로등") for i in range(3)])
        routes={s:(0,0.,{}) for s in range(3)}
        inputs=(g,[(1,"arm",0),(1,"crosswalk",0)],[[0],[1]],[2.,0.],routes)
        n=survey.d.GRID;masks={0:1,1:2,n:2,2*n:2}
        self.assertFalse(survey.solve(*inputs,masks,[0,1,n])["feasible"])
        result=survey.solve(*inputs,masks,list(masks))
        self.assertEqual(result["pose_ids"],(0,2*n));self.assertTrue(result["feasible"])


if __name__=="__main__":
    unittest.main()
