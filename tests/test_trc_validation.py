from pathlib import Path
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import trc_comparison as study
import trc_validation as audit


class ValidationTests(unittest.TestCase):
    def test_independent_coverage_and_constraints(self):
        poses = np.array([[0, 0, 3, 0, -10], [5, 0, 3, 0, -10]], float)
        masks = np.array([[1, 1, 0], [0, 1, 1]], bool)
        critical = np.array([1, 1, 0], bool)
        req = dict(min_separation_m=4., overlap_ratio=1/3, critical_overlap_ratio=.5)
        density, metrics = audit.deployment_metrics(poses, masks, critical, np.ones(2), 2, req, 2., 1.)
        np.testing.assert_array_equal(density, [1, 2, 1])
        self.assertEqual(metrics['coverage_pct'], 100.)
        self.assertEqual(metrics['overlap_count'], 1)
        self.assertEqual(metrics['critical_coverage_pct'], 100.)
        with self.assertRaisesRegex(ValueError, 'Cost budget'):
            audit.deployment_metrics(poses, masks, critical, np.ones(2), 2, req, 1., 1.)
        poses[1, :2] = poses[0, :2]
        with self.assertRaisesRegex(ValueError, 'Duplicate pole'):
            audit.deployment_metrics(poses, masks, critical, np.ones(2), 2, req, 2., 1.)

    def test_missing_is_not_zero(self):
        audit.equal_number('', None, 'missing')
        audit.equal_number('0', 0, 'zero')
        with self.assertRaises(ValueError):
            audit.equal_number('0', None, 'missing')
        with self.assertRaises(ValueError):
            audit.equal_number('', 0, 'zero')

    def test_trace_causality_and_best_retention(self):
        r = dict(online_sec=2., selection=dict(metrics=dict(covered_count=4)),
                 trace=[dict(elapsed_sec=1., lower=2), dict(elapsed_sec=2., lower=4)])
        audit.check_trace(r)
        r['trace'][1]['elapsed_sec'] = 3.
        with self.assertRaisesRegex(ValueError, 'timestamp'):
            audit.check_trace(r)
        r['trace'][1] = dict(elapsed_sec=2., lower=1)
        with self.assertRaisesRegex(ValueError, 'retained best'):
            audit.check_trace(r)
        r['trace'][1] = dict(elapsed_sec=2., lower=4, upper=3.)
        with self.assertRaisesRegex(ValueError, 'upper below'):
            audit.check_trace(r)
        r['trace'][0]['elapsed_sec'] = -.1
        with self.assertRaisesRegex(ValueError, 'timestamp'):
            audit.check_trace(r)

    def test_matched_quality_amortization_arithmetic(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'library'/'fixture').mkdir(parents=True)
            study.core.save(root/'library'/'fixture'/'result.json', dict(wall_sec=100.))
            offline = dict(per_source_sec={'fixture': 100.}, recorded_source_worker_sum_sec=100.)
            study.core.save(root/'offline_cost.json', offline)
            common = dict(geometry='fixture', scene='dense', profile='base', k=1, repeat=0,
                          target_coverage_pct=50., reached=True)
            rows = [dict(common, proposal='library', selector='milp', first_observed_sec=2.),
                    dict(common, proposal='full', selector='greedy', first_observed_sec=5.)]
            with (root/'time_to_quality.csv').open('w', newline='') as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            account = dict(break_even_reuses=34, scenarios=[dict(reuses=n,
                reuse_total_sec=100.+2*n, baseline_total_sec=5*n,
                amortized_reuse_sec=100./n+2) for n in (1,10,100,1000)])
            pair = {k: v for k,v in common.items() if k != 'reached'}
            pair.update(library_selector='milp', baseline_selector='greedy', library_reached=True,
                        baseline_reached=True, both_reached=True, accounting=account)
            document = dict(offline=offline, pairs=[pair])
            study.core.save(root/'amortization.json', document)
            self.assertEqual(audit.check_amortization(root), 1)
            account['break_even_reuses'] = 33
            study.core.save(root/'amortization.json', document)
            with self.assertRaisesRegex(ValueError, 'Break-even'):
                audit.check_amortization(root)

    def test_reject_invalid_ids(self):
        for ids in ([0, 0], [-1], [3], [0.0], [True]):
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                audit.check_ids(ids, 3, 'fixture')
        audit.check_ids([], 3, 'empty')

    def test_frozen_schedule_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'spec.json').write_text('{}')
            (root/'jobs.json').write_text('[]')
            manifest = dict(spec_sha256=study.core.digest(root/'spec.json'),
                input_hashes={'jobs.json': study.core.digest(root/'jobs.json')},
                source_hashes={}, library_hashes={})
            study.verify_inputs(root, manifest)
            (root/'jobs.json').write_text('[1]')
            with self.assertRaisesRegex(RuntimeError, 'frozen input'):
                study.verify_inputs(root, manifest)

    def test_internal_execute_guards(self):
        for flags in (['--worker', 'job_0'], ['--orchestrate'], ['--detach']):
            with self.subTest(flags=flags), self.assertRaises(SystemExit):
                study.main(['--output', '/never-created-by-this-test', *flags])

    def _supervisor_fixture(self, root, validating):
        spec = study.config(True)
        work = study.jobs(spec)[:1]
        (root/'source').mkdir()
        (root/'logs').mkdir()
        study.core.save(root/'spec.json', spec)
        study.core.save(root/'jobs.json', work)
        study.core.save(root/'manifest.json', dict(status='prepared', completed=[], validate_results=validating))
        return work

    def test_worker_failure_stops_without_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = self._supervisor_fixture(root, False)
            with patch.object(study, 'verify_inputs'), patch.object(study, 'jobs', return_value=work), \
                 patch.object(study.core, 'available_ram', return_value=99), \
                 patch.object(study.shutil, 'disk_usage', return_value=type('Disk', (), dict(free=2**40))()), \
                 patch.object(study.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, 'fixture')) as run:
                with self.assertRaises(subprocess.CalledProcessError):
                    study.orchestrate(root)
                self.assertEqual(run.call_count, 1)
            state = json.loads((root/'manifest.json').read_text())
            self.assertEqual(state['status'], 'failed')
            self.assertEqual(state['completed'], [])

    def test_validation_failure_cannot_mark_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = self._supervisor_fixture(root, True)
            def fake_run(command, **kwargs):
                if any(str(x).endswith('trc_validation.py') for x in command):
                    raise subprocess.CalledProcessError(1, command)
            with patch.object(study, 'verify_inputs'), patch.object(study, 'jobs', return_value=work), \
                 patch.object(study, 'report'), patch.object(study.core, 'available_ram', return_value=99), \
                 patch.object(study.shutil, 'disk_usage', return_value=type('Disk', (), dict(free=2**40))()), \
                 patch.object(study.subprocess, 'run', side_effect=fake_run):
                with self.assertRaises(subprocess.CalledProcessError):
                    study.orchestrate(root)
            state = json.loads((root/'manifest.json').read_text())
            self.assertEqual(state['status'], 'failed')
            self.assertEqual(len(state['completed']), 1)


if __name__ == '__main__':
    unittest.main()
