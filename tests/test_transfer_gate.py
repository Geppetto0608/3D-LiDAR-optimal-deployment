import unittest

import numpy as np
from src.methods import transfer_gate as gate


class GateTest(unittest.TestCase):
    def test_window_weighting_and_sign(self):
        x = [0.] * len(gate.FEATURES)
        rows = [dict(window=w,features=[z,*x[1:]],label=y) for w,z,y in
                (("a",0.,-.8),("b",1.,.8))]
        m = gate.fit(rows)
        m2 = gate.fit(rows+rows[:1]*8)
        self.assertTrue(np.allclose(m["coefficients"],m2["coefficients"]))
        self.assertLess(gate.predict(m,rows[0]["features"]),0.)
        self.assertGreater(gate.predict(m,rows[1]["features"]),0.)
        with self.assertRaises(ValueError):
            gate.fit(rows[:1])

    def test_budget_fallback_and_prefix(self):
        b = dict(source=[dict(ids=[0,2]),dict(ids=[2,3])],local=[dict(ids=[4,5])],
                 features=[0.]*len(gate.FEATURES))
        for arm in ("local","source","alternating","rule"):
            ids,log=gate.shortlist([b],[0,1],list(range(8)),None,arm,7)
            self.assertEqual(ids[:2],[0,1])
            self.assertEqual(len(set(ids)),7)
            self.assertEqual(ids[2:],[p for r in log for p in r["added"]])
            for q in range(2,7):
                self.assertEqual(gate.shortlist([b],[0,1],list(range(8)),None,arm,q)[0],ids[:q])
        self.assertNotEqual(gate.shortlist([b],[0,1],range(8),None,"local",3)[0],
                            gate.shortlist([b],[0,1],range(8),None,"source",3)[0])

    def test_empty_bins(self):
        b=dict(source=[],local=[],features=None)
        self.assertEqual(gate.shortlist([b],[0],range(8),None,"learned",3)[0],[0,1,2])
        with self.assertRaises(ValueError):
            gate.shortlist([b],[0],range(1),None,"learned",3)
