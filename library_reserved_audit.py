"""Replay a completed reserved study without optimizing or changing its files.

Uses the frozen implementation for geometry/proposals and fresh direct raycasts,
and a separate evaluator for metrics. Outputs must be outside the experiment.
"""
from argparse import ArgumentParser
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
import importlib
import json
import math
import sys
import time
import traceback

import numpy as np

from library_budget_report import audit_frontier, check_csv, read, read_csv, require, same, save, sha


def prepare_output(root, output):
    root, output = root.resolve(), output.resolve()
    require(root.is_dir() and not output.exists() and not output.is_relative_to(root),
            'Use a new output outside the experiment')
    output.mkdir(parents=True)
    return root, output


def check_summary(root):
    """Independent pandas aggregation; do not call the production summarizer."""
    import pandas as pd
    data = pd.read_csv(root / 'comparison.csv')
    keys = ['case', 'profile', 'budget_k']
    common = data.groupby(keys).status.apply(lambda s: s.eq('feasible').all())
    selected = data.merge(common.rename('common').reset_index(), on=keys)
    selected = selected[selected.common].copy()
    selected['geometry'] = selected['case'].str.rsplit('_', n=1).str[0]
    fields = ['coverage_pct', 'critical_coverage_pct', 'overlap_pct', 'installation_cost',
              'loss_lower_pp', 'loss_upper_pp']
    means = selected.groupby(keys + ['geometry', 'method'])[fields].mean().reset_index()
    expected = means.groupby(['geometry', 'method'])[fields].mean().groupby('method').mean()
    times = data.drop_duplicates(['case', 'profile', 'method', 'seed']).copy()
    times['geometry'] = times['case'].str.rsplit('_', n=1).str[0]
    timed = ['online_all_k_sec', 'rays_submitted', 'planning_sec', 'visibility_sec', 'geometry_fill_count']
    ts = times.groupby(['case', 'profile', 'geometry', 'method'])[timed].mean().reset_index()
    ts = ts.groupby(['geometry', 'method'])[timed].mean().groupby('method').mean()
    for row in read_csv(root / 'method_summary.csv'):
        check_csv(row, expected.loc[row['method']].to_dict())
        check_csv(row, {'mean_' + k: v for k, v in ts.loc[row['method']].to_dict().items()})
        check_csv(row, {'common_feasible_conditions': int(common.sum())})
    seed_means = data.groupby(keys + ['method']).agg(
        feasible=('status', lambda s: s.eq('feasible').all()), coverage=('coverage_pct', 'mean'))
    pairs = read_csv(root / 'paired_effects.csv')
    for row in pairs:
        a = seed_means.loc[(row['case'], row['profile'], int(row['budget_k']), row['left'])]
        b = seed_means.loc[(row['case'], row['profile'], int(row['budget_k']), row['right'])]
        check_csv(row, {'left_all_seeds_feasible': bool(a.feasible), 'right_all_seeds_feasible': bool(b.feasible)})
        if a.feasible and b.feasible:
            check_csv(row, {'coverage_difference_pp': float(a.coverage - b.coverage)})
        else:
            check_csv(row, {'coverage_difference_pp': None})
    return dict(common_feasible_conditions=int(common.sum()), method_rows=len(expected), paired_rows=len(pairs))


def audit(root, output, direct):
    started = time.perf_counter()
    require(not any(k == 'src' or k.startswith('src.') for k in sys.modules), 'Use a fresh process')
    manifest, spec = read(root / 'manifest.json'), read(root / 'spec.json')
    require(manifest['status'] == read(root / 'finalization.json')['status'] == 'complete', 'Incomplete study')
    inputs = {str(p.relative_to(root)): sha(p) for p in sorted(root.rglob('*'))
              if p.is_file() and p.suffix in ('.json', '.jsonl', '.npz', '.npy', '.csv', '.py', '.txt', '.md')}
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(root / 'source'))
    core = importlib.import_module('library_rsu_stress')
    budget = importlib.import_module('library_budget_study')
    mech = importlib.import_module('library_mechanism_study')
    reserved = importlib.import_module('library_reserved_study')
    report = importlib.import_module('library_reserved_report')
    from src.core.visibility import MeshVisibility
    from src.core.library_transfer_evaluation import Work
    from src.roadside.rsu_stress import outside_footprints
    for module in (core, budget, mech, reserved, report):
        require(Path(module.__file__).resolve().parent == root / 'source', 'Non-frozen import')
    library = read(root / 'library_spec.json')
    core.verify(root)
    budget.verify_library(root)
    reserved.validate_contract(spec, library['sources'])
    for name, h in read(root / 'finalization.json')['artifact_hashes'].items():
        require(sha(root / name) == h, 'Final artifact changed: ' + name)
    counts, cases, source_rows, warnings = Counter(), [], [], []
    blocked = RuntimeError('Solver/raycast access forbidden during proposal replay')
    with ExitStack() as stack:
        for module in (core, budget):
            for name in ('optimize', 'solve_frontier'):
                stack.enter_context(patch.object(module, name, side_effect=blocked))
        base = report.verify_arrays(root)
        counts.update({k: base[k] for k in ('feasible_deployments', 'missing_solution_records', 'queried_mask_rows')})
        for d in library['sources']:
            folder = root / 'library' / d['name']
            layouts = read(folder / 'layouts.json')
            problem = budget.domain(d, library['sampling'])
            with np.load(folder / 'candidates.npz', allow_pickle=False) as z:
                for key in ('poses', 'targets', 'critical'):
                    require(np.array_equal(z[key], problem[key]), 'Source geometry: ' + key)
                masks = np.unpackbits(z['packed_masks'], axis=1, count=len(z['targets'])).astype(bool)
            canonical = problem['canonical'] if d['track'] == 'A' else problem['canonical'].tolist()
            same(layouts['canonical'], canonical, 'Source canonical coordinates')
            for name, f in layouts['profiles'].items():
                ks = library['source_k'] if name == 'union' else library['source_redundancy_k']
                counts['source_alternatives'] += audit_frontier(f, problem['poses'], masks, problem['critical'],
                    ks, library['requirements'][name], gap=library['optimization']['gap'])
                for row in f['frontier']:
                    source_rows.append(dict(source=d['name'], profile=name, k=row['budget_k'],
                        status=row['status'], gap=row['certified_gap'], exact=row['discrete_optimal'],
                        near=row['near_optimal_certified']))
            counts['source_archives'] += 1
        for d in spec['targets']:
            problem = budget.domain(d, spec['sampling'])
            poses, targets = problem['poses'], problem['targets']
            optical = core._optical_masks(poses.astype(np.float32), targets.astype(np.float32),
                                          core._profile_values(problem['profile']))
            q = spec['query_budget']
            union = core.shortlist(optical, poses, q)
            expected, pools = {}, []
            with patch.object(core, 'query', side_effect=blocked), patch.object(MeshVisibility, '__init__', side_effect=blocked):
                for variant in mech.variants(spec):
                    pool = mech.transfer_pool(root, library['sources'], problem, variant)
                    pools.append(dict(variant=variant, **pool))
                    ids = pool['order'][:q]
                    if variant['selector'] == 'diverse' and len(pool['order']) > q:
                        ids = [pool['order'][i] for i in core.shortlist(
                            optical[pool['order']], poses[pool['order']], q, double=True)]
                    chosen, fill = mech.fill_shortlist(ids, union, q, len(poses))
                    expected[variant['method'], variant['seed']] = sorted(chosen + fill)
                expected['geometry_union', None] = sorted(union)
                for seed in spec['random_seeds']:
                    expected['random', seed] = sorted(np.random.default_rng(seed).permutation(len(poses))[:q].tolist())
            previous = None
            scene_plans = {}
            for level in spec['scene_levels']:
                case = d['name'] + '_' + level
                folder = root / 'cases' / case
                costs = np.load(folder / 'installation_costs.npy', allow_pickle=False)
                hubs = read(folder / 'cost_model.json')['hubs_xy']
                cm = spec['cost_model']
                independent = [round(cm['base'] + cm['per_height_m'] * max(p[2] - cm['reference_height_m'], 0.) +
                    cm['per_service_distance_m'] * min(math.hypot(p[0]-h[0], p[1]-h[1]) for h in hubs), 6) for p in poses]
                require(np.allclose(costs, independent, atol=1e-10, rtol=0), 'Independent cost formula')
                stored = read(folder / 'transfers.json')
                require(len(stored) == len(pools), 'Transfer count')
                for old, new in zip(stored, pools):
                    same({k: v for k, v in old.items() if k != 'planning_sec'},
                         {k: v for k, v in new.items() if k != 'planning_sec'}, 'Source/transfer replay')
                    counts['transfer_replays'] += 1
                portfolios = {}
                for name, profile in spec['profiles'].items():
                    f = read(folder / ('surrogate_' + name) / 'frontier.json')
                    counts['surrogate_alternatives'] += audit_frontier(f, poses, optical, problem['critical'],
                        spec['target_k'][d['name']], spec['requirements'], costs, profile, spec['optimization']['gap'])
                    proposed = list(dict.fromkeys(cid for rank in range(6) for row in f['frontier']
                        for alt in row['alternatives'][rank:rank+1] for cid in alt['selected_ids']))
                    a, b = mech.fill_shortlist(proposed, union, q, len(poses))
                    portfolios[name] = sorted(a + b)
                rows = read_csv(folder / 'comparison.csv')
                lookup = {(r['profile'], r['method'], r['seed'], int(r['budget_k'])): r for r in rows}
                for p in read(folder / 'query_plans.json'):
                    ids = portfolios[p['profile']] if p['method'] == 'geometry_portfolio' else expected[p['method'], p['seed']]
                    require(ids == p['selected_ids'], 'Shortlist replay: ' + p['arm_id'])
                    key = p['profile'], p['method'], p['seed']
                    if key in scene_plans and scene_plans[key] != ids:
                        require(p['method'] == 'geometry_portfolio', 'Occlusion-dependent non-portfolio proposal')
                        warnings.append(dict(case=case, arm=p['arm_id'], finding='Time-limited optical portfolio differs by worker'))
                    scene_plans[key] = ids
                    arm = read(folder / p['arm_id'] / 'result.json')
                    f = arm['frontier']
                    saved = read(folder / p['arm_id'] / 'frontier.json')
                    same(dict(f, frontier=[{k: v for k, v in r.items() if k != 'full_candidate_ids'} for r in f['frontier']]),
                         saved, 'Duplicate frontier artifacts')
                    cumulative = f['preparation_sec']
                    for row in f['frontier']:
                        r = lookup[p['profile'], p['method'], '' if p['seed'] is None else str(p['seed']), row['budget_k']]
                        prep = float(r['preparation_sec'])
                        cumulative += row['selection_sec']
                        check_csv(r, dict(online_all_k_sec=prep+p['planning_sec']+arm['visibility_sec']+f['wall_sec'],
                            online_through_k_sec=prep+p['planning_sec']+arm['visibility_sec']+cumulative,
                            solver_sec=row['solver_sec'], k_selection_sec=row['selection_sec']))
                    counts['shortlist_replays'] += 1
                with np.load(folder / 'candidates.npz', allow_pickle=False) as z:
                    packed = z['packed_masks']
                if previous is not None:
                    require(not np.any(packed & ~previous), 'More blockers increased visibility')
                    counts['occlusion_monotonicity_pairs'] += 1
                previous = packed
                record = dict(case=case, candidates=len(poses), targets=len(targets), critical=int(problem['critical'].sum()),
                              excluded_targets=problem['removed_targets'], direct=direct)
                if level == 'mixed':
                    original_targets = (problem['geometry'].target_points(spec['sampling']['target_heights_m']) if d['track'] == 'A'
                        else problem['geometry'].target_samples(spec['sampling']['target_b_step_m'], spec['sampling']['target_heights_m'])[0])
                    active_keep = outside_footprints(original_targets, problem['boxes'][:len(problem['boxes'])//2])
                    all_keep = outside_footprints(original_targets, problem['boxes'])
                    record['inactive_footprint_exclusions'] = int((active_keep & ~all_keep).sum())
                if direct:
                    before = time.perf_counter()
                    work = Work()
                    provider = MeshVisibility(budget.scene(problem, level), targets, problem['profile'], work=work)
                    for cid, pose in enumerate(poses):
                        require(np.array_equal(np.packbits(provider.mask(pose)), packed[cid]),
                                f'Fresh direct mask mismatch: {case}/{cid}')
                    record.update(direct_sec=time.perf_counter()-before, rays=work.counts.get('rays_submitted', 0))
                    counts['direct_candidate_masks'] += len(poses)
                    counts['direct_rays'] += record['rays']
                    del provider
                cases.append(record)
                save(output / 'progress.json', dict(status='running', completed_cases=len(cases), counts=dict(counts)))
    summary = check_summary(root)
    for name, expected_hash in inputs.items():
        require(sha(root / name) == expected_hash, 'Input changed during audit: ' + name)
    value = dict(status='passed', verification_status='VERIFIED' if direct else 'ANALYZED',
        verification_scope='Saved numerical results and replayed target masks, not an optimization rerun or proof of physical validity',
        root=str(root), created_at=datetime.now(timezone.utc).isoformat(), counts=dict(counts), summary=summary,
        source_frontiers=source_rows, cases=cases, warnings=warnings, references=base['references'],
        direct_raycast=direct, solver_rerun=False, raw_inputs_unchanged=True,
        script_sha256=sha(Path(__file__)), input_hashes=inputs, wall_sec=time.perf_counter()-started,
        limitations=['Frozen geometry and the same Open3D/optical model are reused, not independent real-world ground truth.',
            'Source masks/solutions checked from arrays; source physics not reraycast.',
            'Portfolio is reconstructed from verified stored optical solutions, not reoptimized.',
            'Solver bounds/infeasibility labels checked for consistency, not independently certified for large instances.',
            'Known footprint-excluded target support is available before query; this is not unknown-obstacle deployment.',
            'No full historical audit, real-road validation, repeated cold timing, or population inference.'])
    save(output / 'validation_summary.json', value)
    core.write_csv(output / 'case_validation.csv', cases)
    core.write_csv(output / 'source_certificates.csv', source_rows)
    save(output / 'progress.json', dict(status='passed', counts=dict(counts)))
    return value


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--direct', action='store_true')
    args = parser.parse_args()
    root, output = prepare_output(args.root, args.output)
    try:
        result = audit(root, output, args.direct)
        print(json.dumps({k: result[k] for k in ('status', 'counts', 'summary', 'wall_sec')}, indent=2))
    except BaseException as exc:
        save(output / 'failure.json', dict(error=repr(exc), traceback=traceback.format_exc()))
        raise


if __name__ == '__main__':
    main()
