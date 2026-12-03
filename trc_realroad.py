"""Validate a surveyed-road mesh package and run source-free decision baselines.

No geographic data are synthesized or downloaded. Library-to-real-road branch
matching is deliberately not inferred from coordinates; it remains a separate
adapter until a surveyed network and approved branch correspondence are supplied.
"""
from argparse import ArgumentParser
from pathlib import Path
import json
import time

import numpy as np

import library_rsu_stress as core
from src.core.placement_decisions import regional_coverage, sensor_bracket
from src.environment import LidarProfile
from src.methods.rsu_coverage_greedy import select
from src.methods.rsu_coverage_milp import solve_frontier


def load_package(path):
    manifest = json.loads(path.read_text())
    if manifest.get('schema') != 'trc_surveyed_road_v1':
        raise ValueError('Unknown surveyed-road schema')
    for key in ('source_url', 'license', 'acquired_at', 'crs', 'height_provenance',
                'installation_approval_basis', 'target_sampling', 'cost_units'):
        if not isinstance(manifest.get(key), str) or not manifest[key].strip():
            raise ValueError('Missing provenance: ' + key)
    if manifest.get('units') != 'm' or manifest.get('coordinate_frame') != 'projected_local':
        raise ValueError('Explicit projected local metric coordinates required; not longitude/latitude')
    archive = (path.parent / manifest['arrays']).resolve()
    if not archive.is_relative_to(path.parent.resolve()):
        raise ValueError('Arrays must be inside the input package')
    if core.digest(archive) != manifest['arrays_sha256']:
        raise ValueError('Input arrays changed')
    with np.load(archive, allow_pickle=False) as data:
        arrays = {k: data[k].copy() for k in ('vertices', 'triangles', 'poses', 'targets',
                                            'critical', 'region_ids', 'costs')}
    for key, columns in [('vertices', 3), ('poses', 5), ('targets', 3)]:
        a = arrays[key]
        if a.ndim != 2 or a.shape[1] != columns or not len(a) or not np.isfinite(a).all():
            raise ValueError('Invalid ' + key)
    triangles = arrays['triangles']
    if (triangles.ndim != 2 or triangles.shape[1] != 3 or not len(triangles)
            or triangles.dtype.kind not in 'iu' or triangles.min() < 0
            or triangles.max() >= len(arrays['vertices'])):
        raise ValueError('Invalid triangle indices')
    m, n = len(arrays['poses']), len(arrays['targets'])
    if m > 12000 or n > 200000 or m*n > 1_500_000_000:
        raise ValueError('Research working-memory guard exceeded')
    if len(np.unique(arrays['poses'], axis=0)) != m:
        raise ValueError('Duplicate poses')
    if arrays['critical'].dtype != bool or arrays['critical'].shape != (n,):
        raise ValueError('Invalid critical flags')
    if arrays['region_ids'].shape != (n,) or arrays['region_ids'].dtype.kind not in 'iu':
        raise ValueError('Invalid target region IDs')
    if arrays['costs'].shape != (m,) or not np.isfinite(arrays['costs']).all() or np.any(arrays['costs'] < 0):
        raise ValueError('Invalid candidate costs')
    sensor = LidarProfile(**manifest['sensor'])
    if (not np.isfinite([sensor.max_range_m, sensor.h_fov_deg, sensor.v_fov_deg]).all()
            or sensor.max_range_m <= 0 or not 0 < sensor.h_fov_deg <= 360 or not 0 < sensor.v_fov_deg <= 180):
        raise ValueError('Invalid sensor')
    return manifest, arrays, sensor


def execute(path, output, ks, budgets, critical_ratios, seconds, separation):
    if output.exists():
        raise FileExistsError(output)
    manifest, a, sensor = load_package(path)
    if not ks or ks != sorted(set(ks)) or any(type(k) is not int or k < 1 or k > 64 for k in ks):
        raise ValueError('Invalid K frontier')
    if (not budgets or not critical_ratios or not np.isfinite(budgets+critical_ratios+[seconds, separation]).all()
            or min(budgets) < 0 or min(critical_ratios) < 0 or max(critical_ratios) > 1
            or seconds <= 0 or separation < 0):
        raise ValueError('Invalid decision sweep')
    import open3d as o3d
    output.mkdir(parents=True)
    state = dict(status='running', input_manifest_sha256=core.digest(path), input=manifest,
                 k_values=ks, budgets=budgets, critical_ratios=critical_ratios,
                 seconds=seconds, min_separation_m=separation)
    core.save(output / 'manifest.json', state)
    try:
        start = time.perf_counter()
        mesh = o3d.geometry.TriangleMesh()
        mesh.vertices = o3d.utility.Vector3dVector(a['vertices'])
        mesh.triangles = o3d.utility.Vector3iVector(a['triangles'])
        problem = dict(poses=a['poses'], targets=a['targets'], profile=sensor)
        masks, _, work = core.query(mesh, problem, range(len(a['poses'])))
        prepare_sec = time.perf_counter()-start
        req = dict(min_separation_m=separation, overlap_ratio=0., critical_overlap_ratio=0.)
        rows, regions, brackets = [], [], []
        for bi, total_budget in enumerate(budgets):
            for ri, ratio in enumerate(critical_ratios):
                certificates = []
                for k in ks:
                    for method in ('greedy', 'greedy_repair_swap', 'milp'):
                        begin = time.perf_counter()
                        if method == 'milp':
                            result = solve_frontier(a['poses'], masks, a['critical'], [k], req,
                                seconds=seconds, candidate_costs=a['costs'], cost_limits={k: total_budget},
                                critical_coverage_ratio=ratio, alternatives=1)['frontier'][0]
                        else:
                            result = select(a['poses'], masks, a['critical'], k, req, costs=a['costs'],
                                cost_budget=total_budget, critical_ratio=ratio, seconds=seconds, method=method)
                        elapsed = time.perf_counter()-begin
                        tag = f'b{bi}_r{ri}_k{k}_{method}'
                        ids = result['selected_ids']
                        if ids is not None:
                            direct, _, _ = core.query(mesh, problem, ids, direct=True)
                            if not np.array_equal(direct, masks[ids]):
                                raise RuntimeError('Saved deployment raycast mismatch')
                            density = direct.sum(axis=0)
                            np.save(output / (tag + '_poses.npy'), a['poses'][ids])
                            np.savez_compressed(output / (tag + '_coverage.npz'), targets=a['targets'],
                                region_ids=a['region_ids'], density=density)
                            regions.extend(dict(tag=tag, **v) for v in regional_coverage(density, a['region_ids']))
                        core.save(output / (tag + '.json'), result)
                        rows.append(dict(tag=tag, k=k, budget=total_budget, critical_ratio=ratio, method=method,
                            status=result['status'], selection_sec=elapsed, shared_preparation_sec=prepare_sec,
                            coverage_pct=result['metrics']['coverage_pct'] if result['metrics'] else None))
                        if method == 'milp':
                            certificates.append(dict(k=k,
                                feasible_count=result['metrics']['covered_count'] if result['metrics'] else None,
                                certified_upper_count=result['upper_bound_count'],
                                certified_infeasible=result['status']=='infeasible'))
                for service_ratio in (.5, .7, .9):
                    brackets.append(dict(budget=total_budget, critical_ratio=ratio, service_ratio=service_ratio,
                        **sensor_bracket(certificates, len(a['targets']), service_ratio)))
        core.write_csv(output / 'decisions.csv', rows)
        core.write_csv(output / 'regions.csv', regions)
        core.write_csv(output / 'sensor_brackets.csv', brackets)
        state.update(status='complete', shared_preparation_sec=prepare_sec, visibility_work=work,
            timing_scope='Shared precomputed visibility; selector benchmark, NOT independent cold timing',
            library_realroad_transfer='not_implemented', surveyed_geometry_independently_verified=False)
    except BaseException as exc:
        state.update(status='failed', error=repr(exc))
        raise
    finally:
        core.save(output / 'manifest.json', state)


def main():
    p = ArgumentParser(description=__doc__)
    p.add_argument('--input', type=Path, required=True)
    p.add_argument('--output', type=Path)
    p.add_argument('--k-values', nargs='+', type=int, default=[2, 3, 4, 6, 8])
    p.add_argument('--budgets', nargs='+', type=float, default=[4., 6., 8.])
    p.add_argument('--critical-ratios', nargs='+', type=float, default=[0., .6, .8])
    p.add_argument('--seconds', type=float, default=60.)
    p.add_argument('--min-separation-m', type=float, default=4.)
    p.add_argument('--execute', action='store_true')
    args = p.parse_args()
    manifest, a, _ = load_package(args.input)
    print(json.dumps(dict(status='input_validated_not_solved', candidates=len(a['poses']),
        targets=len(a['targets']), source_url=manifest['source_url'],
        independently_verified_real_world=False)))
    if args.execute:
        if args.output is None:
            p.error('--output required for execution')
        execute(args.input, args.output, args.k_values, args.budgets, args.critical_ratios,
                args.seconds, args.min_separation_m)


if __name__ == '__main__':
    main()
