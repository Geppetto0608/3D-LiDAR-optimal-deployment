from pathlib import Path
import csv
import json
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import trc_realroad
from library_rsu_stress import digest
from src.core.placement_decisions import amortization, regional_coverage, sensor_bracket


class DecisionTests(unittest.TestCase):
    def test_synthetic_package_end_to_end_not_field_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            np.savez(root / 'arrays.npz', vertices=[[0.,0,0],[20.,0,0],[0.,20.,0]],
                triangles=[[0,1,2]], poses=[[0.,0,3,0,-10], [15.,0,3,180,-10]],
                targets=[[5.,0,1.5], [10.,0,1.5]], critical=[True, False],
                region_ids=[0,1], costs=[1.,1.])
            manifest = dict(schema='trc_surveyed_road_v1', arrays='arrays.npz',
                arrays_sha256=digest(root/'arrays.npz'), units='m', coordinate_frame='projected_local',
                sensor=dict(name='test', h_fov_deg=360., v_fov_deg=90., max_range_m=30.))
            for key in ('source_url','license','acquired_at','crs','height_provenance',
                        'installation_approval_basis','target_sampling','cost_units'):
                manifest[key] = 'synthetic test fixture, not field evidence'
            path = root/'manifest.json'
            path.write_text(json.dumps(manifest))
            output = root/'output'
            trc_realroad.execute(path, output, [1,2], [2.], [0.,1.], 1., 4.)
            state = json.loads((output/'manifest.json').read_text())
            self.assertEqual(state['status'], 'complete')
            self.assertFalse(state['surveyed_geometry_independently_verified'])
            self.assertEqual(state['library_realroad_transfer'], 'not_implemented')
            with (output/'decisions.csv').open() as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 12)
            self.assertTrue(all(float(r['coverage_pct']) == 100. for r in rows))
            with (output/'sensor_brackets.csv').open() as stream:
                brackets = list(csv.DictReader(stream))
            self.assertEqual(len(brackets), 6)
            self.assertTrue(all(int(r['upper_k']) == 1 for r in brackets))
            with self.assertRaises(FileExistsError):
                trc_realroad.execute(path, output, [1], [2.], [0.], 1., 4.)

    def test_amortization_requires_positive_saving(self):
        self.assertEqual(amortization(100, 2, 5, [1, 100])['break_even_reuses'], 34)
        self.assertIsNone(amortization(100, 5, 2, [1])['break_even_reuses'])
        self.assertEqual(amortization(100, 2, 5, [100])['scenarios'][0]['amortized_reuse_sec'], 3.)

    def test_minimum_count_requires_certificates(self):
        rows = [dict(k=2, feasible_count=None, certified_upper_count=None),
                dict(k=4, feasible_count=90, certified_upper_count=100)]
        out = sensor_bracket(rows, 100, .9)
        self.assertEqual((out['lower_k'], out['upper_k'], out['exact']), (0, 4, False))
        rows[0]['certified_upper_count'] = 89
        out = sensor_bracket(rows, 100, .9)
        self.assertEqual(out['lower_k'], 3)
        rows.append(dict(k=3, feasible_count=90, certified_upper_count=90))
        self.assertTrue(sensor_bracket(rows, 100, .9)['exact'])

    def test_region_denominators(self):
        values = regional_coverage(np.array([0, 1, 2]), np.array([0, 0, 1]))
        self.assertEqual([v['coverage_pct'] for v in values], [50., 100.])
        self.assertEqual([v['double_pct'] for v in values], [0., 100.])

    def test_metric_provenance_hash_and_shapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            np.savez(root / 'arrays.npz', vertices=[[0.,0,0],[1.,0,0],[0.,1.,0]],
                triangles=[[0,1,2]], poses=[[0.,0,3,0,-10]], targets=[[0.,0,1]],
                critical=[True], region_ids=[1], costs=[1.])
            manifest = dict(schema='trc_surveyed_road_v1', arrays='arrays.npz',
                arrays_sha256=digest(root/'arrays.npz'), units='m', coordinate_frame='projected_local',
                sensor=dict(name='test', h_fov_deg=360., v_fov_deg=26.9, max_range_m=30.))
            for key in ('source_url','license','acquired_at','crs','height_provenance',
                        'installation_approval_basis','target_sampling','cost_units'):
                manifest[key] = 'synthetic test fixture, not field evidence'
            path = root/'manifest.json'
            path.write_text(json.dumps(manifest))
            _, arrays, _ = trc_realroad.load_package(path)
            self.assertEqual(len(arrays['targets']), 1)
            manifest['units'] = 'degrees'
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'metric'):
                trc_realroad.load_package(path)
            manifest['units'] = 'm'
            manifest['arrays_sha256'] = 'wrong'
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'changed'):
                trc_realroad.load_package(path)


if __name__ == '__main__':
    unittest.main()
