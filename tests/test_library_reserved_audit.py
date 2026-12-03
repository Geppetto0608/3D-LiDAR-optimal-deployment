"""Independent audit guards, aggregation and exhaustive constrained objectives."""
from itertools import combinations
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from library_reserved_audit import check_summary, prepare_output
from library_budget_report import metrics
from src.methods.rsu_coverage_milp import solve_frontier


class AuditTests(unittest.TestCase):
    def test_outputs_cannot_mutate_experiment_or_reuse_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / 'experiment'
            root.mkdir()
            for output in (root, root / 'audit', base):
                with self.assertRaises(ValueError):
                    prepare_output(root, output)
            link = base / 'linked'
            link.symlink_to(root, target_is_directory=True)
            with self.assertRaises(ValueError):
                prepare_output(root, link / 'audit')
            self.assertTrue(prepare_output(root, base / 'new')[1].is_dir())

    def test_summary_seed_first_equal_map_and_frontier_not_repeated(self):
        rows = []
        for case, ks in [('g1_dense', [1, 2]), ('g2_dense', [1])]:
            for k in ks:
                for method, seeds in [('a', [0]), ('b', [0, 1, 2])]:
                    for seed in seeds:
                        c = (50 if case == 'g1_dense' else 80) + (seed if method == 'b' else 0)
                        rows.append(dict(case=case, profile='base', budget_k=k, method=method, seed=seed,
                            status='feasible', coverage_pct=c, critical_coverage_pct=c, overlap_pct=c,
                            installation_cost=c, loss_lower_pp=c, loss_upper_pp=c,
                            online_all_k_sec=10 if case == 'g1_dense' else 30,
                            rays_submitted=100, planning_sec=1, visibility_sec=2, geometry_fill_count=0))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pd.DataFrame(rows).to_csv(root / 'comparison.csv', index=False)
            summaries = []
            for method, c in [('a', 65), ('b', 66)]:
                summaries.append(dict(method=method, common_feasible_conditions=3, coverage_pct=c,
                    critical_coverage_pct=c, overlap_pct=c, installation_cost=c, loss_lower_pp=c, loss_upper_pp=c,
                    mean_online_all_k_sec=20, mean_rays_submitted=100, mean_planning_sec=1,
                    mean_visibility_sec=2, mean_geometry_fill_count=0))
            pd.DataFrame(summaries).to_csv(root / 'method_summary.csv', index=False)
            pairs = [dict(case=case, profile='base', budget_k=k, left='b', right='a',
                          left_all_seeds_feasible=True, right_all_seeds_feasible=True, coverage_difference_pp=1)
                     for case, ks in [('g1_dense', [1, 2]), ('g2_dense', [1])] for k in ks]
            pd.DataFrame(pairs).to_csv(root / 'paired_effects.csv', index=False)
            self.assertEqual(check_summary(root)['common_feasible_conditions'], 3)
            summaries[0]['coverage_pct'] = 60
            pd.DataFrame(summaries).to_csv(root / 'method_summary.csv', index=False)
            with self.assertRaises(ValueError):
                check_summary(root)

    def test_cost_critical_overlap_solver_against_independent_enumeration(self):
        poses = np.array([[x, 0., z, 0., -10.] for x, z in
                          [(0, 3), (0, 5), (2, 3), (4, 3), (8, 3), (12, 3), (16, 3)]])
        costs = np.array([1., 1.2, .9, 1.1, 1.2, .8, 1.3])
        critical = np.array([1, 1, 1, 1, 0, 0, 0, 0, 0], bool)
        for seed in range(5):
            masks = np.random.default_rng(seed).random((len(poses), len(critical))) < .5
            for overlap, floor in [(0., 0.), (0., .8), (.34, .6)]:
                req = dict(overlap_ratio=overlap, critical_overlap_ratio=overlap, min_separation_m=4.)
                ks = [1, 2, 3]
                result = solve_frontier(poses, masks, critical, ks, req, seconds=10., alternatives=3,
                    stop_gap=0., candidate_costs=costs, cost_limits={k: 1.1*k for k in ks}, critical_coverage_ratio=floor)
                for row in result['frontier']:
                    k = row['budget_k']
                    values = [metrics(poses, masks, critical, list(ids), k, req, costs, 1.1*k, floor)
                        for size in range(k+1) for ids in combinations(range(len(poses)), size)]
                    feasible = [v['covered_count'] for v in values if v['feasible']]
                    if feasible:
                        self.assertEqual(row['metrics']['covered_count'], max(feasible))
                        self.assertTrue(row['discrete_optimal'])
                        self.assertAlmostEqual(row['upper_bound_count'], max(feasible))
                    else:
                        self.assertEqual(row['status'], 'infeasible')


if __name__ == '__main__':
    unittest.main()
