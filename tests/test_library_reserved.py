"""Frozen prospective evaluation guards and seed/map-balanced report tests."""
from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import library_reserved_study as study
import library_reserved_report as report


class ReservedTest(unittest.TestCase):
    def test_config_freezes_exact_reserved_partition_and_protocol(self):
        spec = study.default_spec()
        saved = json.loads((study.BASE / 'configs/library_reserved_20261130.json').read_text())
        self.assertEqual(spec, saved)
        self.assertEqual(spec['targets'], spec['split']['reserved'])
        self.assertEqual(spec['ablation']['source_counts'], [3])
        self.assertEqual(spec['ablation']['alternative_counts'], [12])
        self.assertEqual(len(study.mechanism.variants(spec)) + 2 + len(spec['random_seeds']), 10)
        refs = sum(map(len, spec['target_k'].values())) * len(spec['profiles']) * len(spec['scene_levels'])
        self.assertEqual(refs, 184)
        self.assertEqual(refs * 10, 1840)
        study.validate_contract(spec, spec['split']['sources'])
        with self.assertRaisesRegex(ValueError, 'sealed'):
            study.mechanism.validate_split(spec['split'], spec['split']['sources'], spec['targets'])

    def test_settings_and_partition_cannot_be_tuned(self):
        spec = study.default_spec()
        for key, value in [('query_budget', 512), ('source_count', 6), ('alternatives', 1),
                           ('targets', spec['split']['development']), ('random_seeds', [0])]:
            bad = deepcopy(spec)
            bad[key] = value
            with self.assertRaisesRegex(ValueError, 'locked'):
                study.validate_contract(bad, spec['split']['sources'])
        bad = deepcopy(spec)
        bad['optimization']['reference_seconds'] = 60.
        with self.assertRaisesRegex(ValueError, 'locked'):
            study.validate_contract(bad, spec['split']['sources'])

    def test_smoke_never_evaluates_reserved_maps(self):
        spec = study.smoke_spec()
        self.assertEqual(spec['evaluation']['mode'], 'development_smoke')
        self.assertTrue(all(d in spec['split']['development'] for d in spec['targets']))
        self.assertTrue(all(d not in spec['split']['reserved'] for d in spec['targets']))
        study.validate_contract(spec, spec['split']['sources'])
        bad = deepcopy(spec)
        bad['targets'][0] = spec['split']['reserved'][0]
        with self.assertRaisesRegex(ValueError, 'locked'):
            study.validate_contract(bad, spec['split']['sources'])

    def test_algorithm_and_completed_evidence_hashes(self):
        study.verify_algorithms()
        with patch.object(study, 'ALGORITHM_HASH', 'invalid'), self.assertRaisesRegex(ValueError, 'code differs'):
            study.verify_algorithms()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(FileNotFoundError):
                study.verify_development(root)
            with patch.object(study.core, 'digest', return_value='changed'), \
                    self.assertRaisesRegex(ValueError, 'evidence changed'):
                study.verify_development(root)

    def test_new_opt_in_comparison_modules_do_not_change_historical_identity(self):
        original = study.core.digest
        with patch.object(study.core, 'digest', side_effect=lambda p:
                'new_module_version' if str(Path(p).relative_to(study.BASE)) in study.POST_EVALUATION_MODULES
                else original(p)):
            study.verify_algorithms()
        with patch.object(study.core, 'digest', side_effect=lambda p:
                'modified_solver' if Path(p).name == 'rsu_coverage_milp.py' else original(p)), \
                self.assertRaisesRegex(ValueError, 'code differs'):
            study.verify_algorithms()

    def test_plan_checks_library_identity_and_q(self):
        spec = study.default_spec()
        library = dict(sources=spec['split']['sources'])
        checked = dict(reference_rows=184, domains=[dict(candidates=1000)])
        with patch.object(study.budget, 'read_library', return_value=(library, {})), \
                self.assertRaisesRegex(ValueError, 'frozen development library'):
            study.plan(spec, Path('/unused'))
        with patch.object(study.budget, 'read_library', return_value=(library, {})), \
                patch.object(study, 'LIBRARY_HASH', study.object_hash({})), \
                patch.object(study.budget, 'plan', return_value=checked):
            spec = study.default_spec()
            planned = study.plan(spec, Path('/unused'))
            self.assertEqual(planned['expected_rows'], 1840)
            checked['domains'][0]['candidates'] = 255
            with self.assertRaisesRegex(ValueError, 'must not shrink'):
                study.plan(spec, Path('/unused'))

    def test_coordinate_dependencies_are_pinned_outside_src(self):
        self.assertEqual(set(study.TRANSFER_HASHES),
                         {'prototype_segments.py', 'prototype_offline.py', 'prototype_transfer.py'})
        original = study.core.digest
        for changed in study.TRANSFER_HASHES:
            with self.subTest(changed=changed), patch.object(study.core, 'digest',
                    side_effect=lambda p: 'changed' if Path(p).name == changed else original(p)), \
                    self.assertRaisesRegex(ValueError, 'Transfer dependency differs'):
                study.verify_algorithms()

    def test_cli_read_only_and_internal_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'absent'
            with patch.object(study, 'verify_development'), patch.object(study, 'plan', return_value={}), \
                    patch.object(study.budget, 'execute', side_effect=AssertionError('execution')), \
                    redirect_stdout(StringIO()):
                study.main(['--smoke', '--output', str(path)])
            self.assertFalse(path.exists())
        for args in (['--detach'], ['--worker', '/unused'], ['--orchestrate', '/unused']):
            with self.assertRaises(SystemExit):
                study.main(args)

    def test_summary_seeds_first_equal_maps_and_no_k_time_duplication(self):
        rows = []
        for case, ks in [('map_a_dense', [2, 3]), ('map_b_dense', [2])]:
            for k in ks:
                for method, seeds in [('anchor', [None]), ('random', [0, 1, 2])]:
                    for seed in seeds:
                        score = 80 if method == 'anchor' else (60 + 10 * seed if case.startswith('map_a') else 90)
                        row = dict(case=case, profile='base', budget_k=k, method=method, seed=seed,
                            status='feasible', coverage_pct=score, critical_coverage_pct=score,
                            overlap_pct=5., installation_cost=2., loss_lower_pp=0., loss_upper_pp=5.,
                            online_all_k_sec=10. if case.startswith('map_a') else 30.,
                            rays_submitted=100, planning_sec=1., visibility_sec=2., geometry_fill_count=0)
                        rows.append(row)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.core.write_csv(root / 'comparison.csv', rows)
            summaries = {r['method']: r for r in report.summarize(root)}
            self.assertEqual(summaries['random']['coverage_pct'], 80.)
            self.assertEqual(summaries['random']['mean_online_all_k_sec'], 20.)
            self.assertEqual(summaries['random']['common_feasible_conditions'], 3)
            # A missing random seed solution removes the entire paired condition, not a zero or seed subset.
            rows[-1].update(status='infeasible', coverage_pct=None, critical_coverage_pct=None)
            study.core.write_csv(root / 'comparison.csv', rows)
            summaries = {r['method']: r for r in report.summarize(root)}
            self.assertEqual(summaries['random']['coverage_pct'], 70.)
            self.assertEqual(summaries['anchor']['common_feasible_conditions'], 2)
            self.assertEqual(summaries['random']['infeasible_trial_rows'], 1)
            self.assertEqual(summaries['random']['mean_online_all_k_sec'], 20.)
            rows[0]['online_all_k_sec'] = 99.
            study.core.write_csv(root / 'comparison.csv', rows)
            with self.assertRaisesRegex(ValueError, 'Repeated K'):
                report.summarize(root)

    def test_failed_finalization_never_marks_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            study.core.save(root / 'manifest.json', dict(status='complete', finished_at='test'))
            with patch.object(study, 'BASE', root / 'source'), \
                    patch.object(study.core, 'orchestrate'), \
                    patch.object(report, 'finalize', side_effect=ValueError('bad masks')):
                with self.assertRaisesRegex(ValueError, 'bad masks'):
                    study.orchestrate(root)
            self.assertEqual(json.loads((root / 'manifest.json').read_text())['status'], 'failed')
            self.assertEqual(json.loads((root / 'finalization.json').read_text())['status'], 'failed')

    def test_array_audit_rejects_a_corrupted_queried_mask(self):
        d = dict(name='toy')
        problem = dict(poses=np.array([[0., 0., 3., 0., -10.], [4., 0., 3., 0., -10.]]),
                       targets=np.zeros((2, 3)), critical=np.ones(2, dtype=bool))
        spec = dict(targets=[d], scene_levels=['dense'], sampling={}, target_k={'toy': [1]},
                    profiles={'base': {}}, query_budget=1, cost_model={}, requirements={}, optimization={'gap': .01})
        manifest = dict(jobs=[dict(status='complete', returncode=0)], plan=dict(case_jobs=1, arms_per_profile=1))
        meta = dict(query_ids_sha256=report.hashlib.sha256(b'[0]').hexdigest(), queried_xyz_count=1)
        p = dict(arm_id='base_random_s0', method='random', profile='base', seed=0,
                 selected_ids=[0], requested_q=1, actual_q=1, comparison_metadata=meta)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / 'cases/toy_dense'
            arm = folder / p['arm_id']
            arm.mkdir(parents=True)
            ref = folder / 'reference_base'
            ref.mkdir()
            study.core.save(folder / 'query_plans.json', [p])
            study.core.save(folder / 'result.json', dict(status='complete', validated_direct=True, rows=1,
                            plans_sha256=study.core.digest(folder / 'query_plans.json')))
            np.savez(folder / 'candidates.npz', **problem, packed_masks=np.array([[128], [64]], dtype=np.uint8))
            np.save(folder / 'installation_costs.npy', np.ones(2))
            study.core.save(folder / 'cost_model.json', {})
            study.core.write_csv(folder / 'comparison.csv', [dict(profile='base', method='random', seed=0, budget_k=1)])
            study.core.save(ref / 'frontier.json', dict(frontier=[]))
            study.core.save(arm / 'result.json', dict(plan=p))
            np.savez(arm / 'queried.npz', candidate_ids=[0], packed_masks=np.array([[64]], dtype=np.uint8))
            with patch.object(study.core, 'verify', return_value=(manifest, spec)), \
                    patch.object(study.budget, 'verify_library'), \
                    patch.object(study.budget, 'domain', return_value=problem), \
                    patch.object(study.budget, 'installation_costs', return_value=(np.ones(2), {})), \
                    patch.object(report.audit, 'audit_frontier'), \
                    self.assertRaisesRegex(ValueError, 'Queried masks'):
                report.verify_arrays(root)


if __name__ == '__main__':
    unittest.main()
