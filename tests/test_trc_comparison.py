"""Independent feasibility and reporting checks for the new comparison path."""
from itertools import combinations
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.methods.rsu_coverage_greedy import _ranked_seeds, select
from src.methods.rsu_coverage_milp import assess
import src.methods.rsu_coverage_greedy as greedy
import trc_comparison as study


class GreedyTests(unittest.TestCase):
    def test_greedy_assesses_in_the_canonical_saved_order(self):
        poses = np.array([[10*i, 0, 3, 0, -10] for i in range(4)], float)
        masks = np.eye(4, dtype=bool)
        critical = np.array([True, False, True, False])
        req = dict(min_separation_m=1., overlap_ratio=0., critical_overlap_ratio=0.)
        for dtype in (np.float32, np.float64):
            costs = np.array([.1, .2, .3, .4], dtype=dtype)
            for cap in (1., .95):
                with self.subTest(dtype=dtype, cap=cap), \
                     patch.object(greedy, 'assess', wraps=assess) as checked:
                    result = select(poses, masks, critical, 4, req, costs=costs,
                                    cost_budget=cap, seconds=5., starts=4)
                    self.assertGreater(checked.call_count, 1)
                    for call in checked.call_args_list:
                        self.assertEqual(call.args[2], sorted(call.args[2]))
                    for saved in (result, result['best_attempt']):
                        self.assertEqual(saved['metrics'], assess(poses, masks,
                            saved['selected_ids'], critical, req, 4,
                            candidate_costs=costs, cost_budget=cap))
            duplicate = assess(poses, masks, [1, 0, 1], critical, req, 4,
                               candidate_costs=costs)
            self.assertIn('budget_or_duplicate', duplicate['violations'])

    def test_saved_greedy_metrics_replay_exactly_with_fractional_costs(self):
        poses = np.array([[10*i, 0, 3, 0, -10] for i in range(4)], float)
        masks = np.zeros((4, 10), bool)
        for i, (start, end) in enumerate([(0, 1), (1, 3), (3, 6), (6, 10)]):
            masks[i, start:end] = True
        critical = np.zeros(10, bool)
        req = dict(min_separation_m=1., overlap_ratio=0., critical_overlap_ratio=0.)
        costs = np.array([.1, .2, .3, .4])
        for method in ('greedy', 'greedy_repair_swap'):
            with self.subTest(method=method):
                result = select(poses, masks, critical, 4, req, costs=costs,
                                cost_budget=1., method=method, seconds=5., starts=4)
                for saved in (result, result['best_attempt']):
                    ids = saved['selected_ids']
                    self.assertEqual(ids, sorted(ids))
                    self.assertEqual(saved['metrics'], assess(poses, masks, ids, critical, req, 4,
                        candidate_costs=costs, cost_budget=1.))
                self.assertEqual(result['selected_ids'], list(range(4)))
                self.assertEqual(result['metrics']['installation_cost'], 1.)
                self.assertTrue(result['metrics']['feasible'])
                self.assertEqual(result['termination_reason'], 'search_finished')

    def test_multistarts_include_critical_ranking(self):
        self.assertEqual(_ranked_seeds(np.array([9, 8, 1]), np.array([0, 1, 5]), 2), [0, 2])
        self.assertEqual(_ranked_seeds(np.array([9, 8, 1]), np.array([9, 8, 1]), 3), [0, 1, 2])

    def setUp(self):
        self.poses = np.array([[x, 0, 3, 0, -10] for x in [0, 0, 2, 4, 8, 12]], float)
        self.poses[1, 3] = 5
        self.req = dict(min_separation_m=3., overlap_ratio=.1, critical_overlap_ratio=0.)
        self.critical = np.array([True]*4 + [False]*5)
        self.costs = np.array([1.1, 1.4, 1., 1.2, 1.1, 1.])

    def test_feasible_results_against_independent_enumeration(self):
        for seed in range(5):
            masks = np.random.default_rng(seed).random((6, 9)) < .5
            for k in (1, 2, 3):
                feasible = []
                for size in range(k+1):
                    for ids in combinations(range(6), size):
                        if any(np.linalg.norm(self.poses[a, :2]-self.poses[b, :2]) < 3.-1e-7
                               for a, b in combinations(ids, 2)):
                            continue
                        if self.costs[list(ids)].sum() > 1.2*k+1e-7:
                            continue
                        density = masks[list(ids)].sum(axis=0)
                        if np.count_nonzero(density[:4]) < 3 or np.count_nonzero(density >= 2) < 1:
                            continue
                        feasible.append(int(np.count_nonzero(density)))
                out = select(self.poses, masks, self.critical, k, self.req, costs=self.costs,
                             cost_budget=1.2*k, critical_ratio=.6, seconds=5., starts=3)
                if out['metrics'] is not None:
                    ids = out['selected_ids']
                    density = masks[ids].sum(axis=0)
                    self.assertLessEqual(len(ids), k)
                    self.assertLessEqual(self.costs[ids].sum(), 1.2*k+1e-7)
                    self.assertGreaterEqual(np.count_nonzero(density[:4]), 3)
                    self.assertGreaterEqual(np.count_nonzero(density >= 2), 1)
                    self.assertLessEqual(out['metrics']['covered_count'], max(feasible))
                    for a, b in combinations(ids, 2):
                        self.assertGreaterEqual(np.linalg.norm(self.poses[a, :2]-self.poses[b, :2]), 3.-1e-7)
                else:
                    self.assertEqual(out['status'], 'no_feasible_found')
                self.assertFalse(out['certified_infeasible'])

    def test_known_plain_greedy_and_repair(self):
        poses = np.array([[0, 0, 3, 0, -10], [5, 0, 3, 0, -10]], float)
        masks = np.array([[1, 1, 1, 0, 0], [0, 0, 0, 1, 1]], bool)
        critical = np.array([0, 0, 0, 1, 1], bool)
        req = dict(min_separation_m=0., overlap_ratio=0., critical_overlap_ratio=0.)
        plain = select(poses, masks, critical, 1, req, costs=np.ones(2), critical_ratio=1., method='greedy')
        fixed = select(poses, masks, critical, 1, req, costs=np.ones(2), critical_ratio=1.)
        self.assertIsNone(plain['metrics'])
        self.assertEqual(fixed['selected_ids'], [1])
        self.assertEqual(fixed['metrics']['covered_count'], 2)

    def test_same_pole_forbidden_even_with_zero_separation(self):
        req = dict(self.req, min_separation_m=0., overlap_ratio=0.)
        masks = np.ones((6, 9), bool)
        result = select(self.poses, masks, self.critical, 3, req, costs=self.costs)
        ids = result['selected_ids']
        self.assertEqual(len(ids), len(np.unique(self.poses[ids, :2], axis=0)))

    def test_deterministic_and_feasible_trace(self):
        masks = np.random.default_rng(42).random((6, 9)) < .5
        kwargs = dict(costs=self.costs, cost_budget=3.5, critical_ratio=.6)
        a = select(self.poses, masks, self.critical, 3, self.req, **kwargs)
        b = select(self.poses, masks, self.critical, 3, self.req, **kwargs)
        self.assertEqual(a['selected_ids'], b['selected_ids'])
        values = [p['lower'] for p in a['quality_time_trace']]
        self.assertEqual(values, sorted(values))

    def test_empty_feasible_and_no_false_infeasibility(self):
        req = dict(self.req, overlap_ratio=0.)
        masks = np.zeros((6, 9), bool)
        a = select(self.poses, masks, self.critical, 2, req, costs=self.costs, cost_budget=0.)
        self.assertEqual(a['selected_ids'], [])
        b = select(self.poses, masks, self.critical, 2, req, costs=self.costs, critical_ratio=1.)
        self.assertEqual(b['status'], 'no_feasible_found')
        self.assertIn('critical_coverage', b['best_attempt']['metrics']['violations'])


class ProtocolTests(unittest.TestCase):
    def test_worker_preserves_replay_failure_diagnostics_and_fails_closed(self):
        poses = np.array([[0, 0, 3, 0, -10]], float)
        masks = np.ones((1, 1), bool)
        critical = np.zeros(1, bool)
        req = dict(min_separation_m=0., overlap_ratio=0., critical_overlap_ratio=0.)
        expected = assess(poses, masks, [0], critical, req, 1, candidate_costs=np.ones(1))
        spec = dict(sampling={}, cost_model={}, query_budget=1, requirements=req,
            comparison=dict(online_seconds=60., reference_seconds=60., repair_starts=1),
            profiles=dict(base=dict(cost_per_k=None, critical_coverage_ratio=0.)))
        job = dict(job_id='fixture', descriptor={}, level='dense', profile='base', k=1,
                   proposal='geometry_union', selector='greedy_repair_swap', role='online')
        problem = dict(poses=poses, targets=np.zeros((1, 3)), critical=critical)
        for change in ({'installation_cost': 1.0000000000000002},
                       {'covered_count': 0}, {'feasible': False, 'violations': ['installation_cost']}):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                (root/'spec.json').write_text(json.dumps(spec))
                selection = dict(selected_ids=[0], metrics=dict(expected, **change), quality_time_trace=[])
                with patch.multiple(study, domain=lambda *_: problem, scene=lambda *_: None,
                                    propose=lambda *_: ([0], {}), select=lambda *a, **k: selection), \
                     patch.object(study.budget, 'installation_costs', return_value=(np.ones(1), {})), \
                     patch.object(study.core, 'query', return_value=(masks, 0., {})):
                    with self.assertRaisesRegex(RuntimeError, 'Feasibility replay mismatch'):
                        study.worker(root, job)
                directory = root/'jobs/fixture'
                self.assertFalse((directory/'result.json').exists())
                failure = json.loads((directory/'validation_failure.json').read_text())
                self.assertEqual(failure['selected_ids'], [0])
                self.assertEqual(failure['global_ids'], [0])
                self.assertEqual(failure['stored_metrics'], selection['metrics'])
                self.assertEqual(failure['replayed_metrics'], expected)
                self.assertEqual(set(failure['mismatched_fields']), set(change))

    def test_report_rejects_unpaired_domains_proposals_and_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = dict(comparison=dict(checkpoints_sec=[1.], quality_targets_pct=[50.], online_seconds=1.))
            jobs = [dict(job_id=f'job_{i}', descriptor=dict(name='fixture'), level='dense',
                profile='base', k=1, repeat=0, seed=None,
                proposal='library' if i < 2 else 'full',
                selector='greedy_repair_swap' if i == 0 else 'milp',
                role='online' if i < 2 else 'reference') for i in range(3)]
            (root/'spec.json').write_text(json.dumps(spec))
            (root/'jobs.json').write_text(json.dumps(jobs))
            results = []
            for job in jobs:
                result = dict(job=job, status='complete', domain_sha256='same-domain',
                    query_ids_sha256='same-proposals', selection=dict(status='feasible',
                    upper_bound_count=10, metrics=dict(covered_count=5, coverage_pct=50.,
                        overlap_pct=0., critical_coverage_pct=0., installation_cost=1.)),
                    trace=[dict(elapsed_sec=.5, lower=5)], target_count=10,
                    online_sec=.6, validation_sec=.1, preselection_sec=.2,
                    query_count=2, work={}, proposal={})
                results.append(result)
                directory = root/'jobs'/job['job_id']
                directory.mkdir(parents=True)
                (directory/'result.json').write_text(json.dumps(result))
            study.report(root)
            self.assertEqual(json.loads((root/'report.json').read_text())['domain_fingerprints_checked'], 1)
            for field, value, pattern in [('domain_sha256', 'different', 'domain changed'),
                                          ('query_ids_sha256', 'different', 'Proposal changed')]:
                path = root/'jobs'/'job_1'/'result.json'
                path.write_text(json.dumps(dict(results[1], **{field: value})))
                with self.assertRaisesRegex(RuntimeError, pattern):
                    study.report(root)
                path.write_text(json.dumps(results[1]))
            results[2]['selection']['upper_bound_count'] = 4
            (root/'jobs'/'job_2'/'result.json').write_text(json.dumps(results[2]))
            with self.assertRaisesRegex(RuntimeError, 'contradicts'):
                study.report(root)

    def test_complete_factorial_and_random_seeds(self):
        spec = study.config(True)
        work = study.jobs(spec)
        keys = [(j['descriptor']['name'], j['level'], j['profile'], j['k'], j['repeat'],
                 j['proposal'], j['selector'], j['seed'], j['role']) for j in work]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(work, study.jobs(spec))
        self.assertTrue(all(j['proposal'] == 'full' for j in work if j['role'] == 'reference'))

    def test_no_future_quality_or_zero_imputation(self):
        trace = [dict(elapsed_sec=2., lower=0), dict(elapsed_sec=5., lower=20)]
        self.assertIsNone(study.quality_at(trace, 1.))
        self.assertEqual(study.quality_at(trace, 2.), 0)
        self.assertEqual(study.quality_at(trace, 4.), 0)
        self.assertEqual(study.quality_at(trace, 5.), 20)


if __name__ == '__main__':
    unittest.main()
