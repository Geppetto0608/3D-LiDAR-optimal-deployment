import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from trc_fill_replay import pools, summarize, validate


class MatchedFill(unittest.TestCase):
    def test_same_fill_and_budget(self):
        plan = dict(library_ids=list(range(157)), geometry_fill_ids=list(range(157,256)),
                    selected_ids=list(range(256)))
        arms = pools(plan, 1000, 93)["arms"]
        self.assertEqual(arms, pools(plan,1000,93)["arms"])
        self.assertNotEqual(arms["replace_0"],arms["replace_2"])
        for s in range(3):
            ids = set(arms[f"replace_{s}"])
            self.assertEqual(len(ids),256)
            self.assertEqual(ids.intersection(arms["transfer"]),set(plan["geometry_fill_ids"]))
        with self.assertRaises(ValueError):
            pools(dict(plan,library_ids=[157]+plan["library_ids"][1:]),1000,93)

    def test_equal_map_weight_no_zero_imputation(self):
        rows = []
        def add(road, k, vals):
            for arm,v in zip(("transfer","replace_0","replace_1","replace_2"),vals):
                rows.append(dict(road=road,scene="mixed",profile="any",k=k,arm=arm,coverage_pct=v,
                                 termination="search_finished"))
        add("a",2,[10,6,8,None]); add("a",3,[30,30,30,30]); add("b",2,[20,5,5,5])
        add("b",3,[None,None,8,7])
        result = summarize(rows)
        self.assertEqual(result["map_macro_pp"],8.25)
        self.assertEqual(result["complete_seed_macro_pp"],7.5)
        self.assertEqual(result["feasibility"],dict(both=8,transfer_only=1,replacement_only=2,neither=1))

    def test_independent_replay(self):
        poses=np.zeros((2,5)); poses[1,0]=4
        bits=np.packbits([[1,0,1],[0,1,0]],axis=1)
        costs=np.ones(2); critical=np.array([False,True,True])
        m=dict(installation_cost=2,covered_count=3,critical_covered_count=2)
        self.assertEqual(validate(poses,bits,costs,critical,[0,1],2,2,.6,m),100)
        poses[1,0]=3
        with self.assertRaises(ValueError):
            validate(poses,bits,costs,critical,[0,1],2,2,.6,m)


if __name__ == "__main__":
    unittest.main()
