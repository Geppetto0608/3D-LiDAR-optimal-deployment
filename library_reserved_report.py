"""Post-completion saved-array audit and descriptive reserved-geometry report."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import time

import numpy as np

import library_budget_report as audit
import library_budget_study as budget
import library_mechanism_study as mechanism
import library_rsu_stress as core


def mean(values):
    return float(np.mean(values)) if values else None


def verify_arrays(root):
    manifest, spec = core.verify(root)
    budget.verify_library(root)
    audit.require(len(manifest['jobs']) == manifest['plan']['case_jobs'] and
                  all(j['status'] == 'complete' and j['returncode'] == 0 for j in manifest['jobs']),
                  'Incomplete case jobs')
    all_rows = []
    counts = Counter(feasible_deployments=0, missing_solution_records=0, queried_mask_rows=0)
    refs_summary = Counter(feasible=0, infeasible=0, no_feasible_found=0,
                           discrete_optimal=0, near_optimal_certified_including_exact=0)
    input_hashes = {}

    def record(path):
        input_hashes[str(path.relative_to(root))] = core.digest(path)

    for d in spec['targets']:
        ks = spec['target_k'][d['name']]
        problem = budget.domain(d, spec['sampling'])
        for level in spec['scene_levels']:
            folder = root / 'cases' / (d['name'] + '_' + level)
            saved = audit.read(folder / 'result.json')
            audit.require(saved['status'] == 'complete' and saved['validated_direct'], 'Case direct check')
            record(folder / 'result.json')
            plans_path = folder / 'query_plans.json'
            audit.require(core.digest(plans_path) == saved['plans_sha256'], 'Query plans mutated')
            record(plans_path)
            plans = audit.read(plans_path)
            expected_plans = len(spec['profiles']) * manifest['plan']['arms_per_profile']
            audit.require(len(plans) == expected_plans and
                          len({p['arm_id'] for p in plans}) == expected_plans, 'Plan completeness')
            with np.load(folder / 'candidates.npz', allow_pickle=False) as z:
                for key in ('poses', 'targets', 'critical'):
                    audit.require(np.array_equal(z[key], problem[key]), 'Geometry replay: ' + key)
                packed = z['packed_masks']
            record(folder / 'candidates.npz')
            n = len(problem['targets'])
            full = np.unpackbits(packed, axis=1, count=n).astype(bool)
            audit.require(np.array_equal(np.packbits(full, axis=1), packed), 'Mask padding')
            poses, critical = problem['poses'], problem['critical']
            costs = np.load(folder / 'installation_costs.npy', allow_pickle=False)
            expected_costs, info = budget.installation_costs(problem, spec['cost_model'])
            audit.require(np.array_equal(costs, expected_costs), 'Cost geometry replay')
            audit.same(audit.read(folder / 'cost_model.json'), info, 'Cost metadata')
            record(folder / 'installation_costs.npy')
            rows = audit.read_csv(folder / 'comparison.csv')
            all_rows.extend(rows)
            lookup = {(r['profile'], r['method'], r['seed'], int(r['budget_k'])): r for r in rows}
            audit.require(len(lookup) == len(rows) == saved['rows'] == expected_plans * len(ks),
                          'Case CSV completeness')
            record(folder / 'comparison.csv')
            refs = {}
            for name, profile in spec['profiles'].items():
                path = folder / ('reference_' + name) / 'frontier.json'
                f = audit.read(path)
                record(path)
                audit.audit_frontier(f, poses, full, critical, ks, spec['requirements'], costs,
                                     profile, spec['optimization']['gap'])
                refs[name] = f['frontier']
                for r in f['frontier']:
                    refs_summary[r['status']] += 1
                    refs_summary['discrete_optimal'] += int(r['discrete_optimal'])
                    refs_summary['near_optimal_certified_including_exact'] += int(r['near_optimal_certified'])
                    counts['feasible_deployments' if r['metrics'] else 'missing_solution_records'] += 1
            for p in plans:
                ids = p['selected_ids']
                q = spec['query_budget']
                audit.require(p['actual_q'] == p['requested_q'] == len(ids) == len(set(ids)) == q,
                              'Fixed Q invariant')
                audit.require(all(type(i) is int and 0 <= i < len(poses) for i in ids), 'Query IDs')
                meta = p['comparison_metadata']
                query_hash = hashlib.sha256(json.dumps(sorted(ids)).encode('ascii')).hexdigest()
                audit.require(meta['query_ids_sha256'] == query_hash and
                              meta['queried_xyz_count'] == len(np.unique(poses[ids, :3], axis=0)),
                              'Query hash/XYZ count')
                if p['method'].startswith('library_'):
                    lib, fill = p['library_ids'], p['geometry_fill_ids']
                    audit.require(not set(lib) & set(fill) and sorted(lib + fill) == ids,
                                  'Library/fill partition')
                    audit.require(meta['library_query_count'] == len(lib) and
                                  meta['geometry_fill_count'] == len(fill), 'Hybrid counts')
                arm = folder / p['arm_id']
                value = audit.read(arm / 'result.json')
                audit.same(value['plan'], p, 'Saved arm plan')
                record(arm / 'result.json')
                with np.load(arm / 'queried.npz', allow_pickle=False) as z:
                    audit.require(np.array_equal(z['candidate_ids'], ids) and
                                  np.array_equal(z['packed_masks'], packed[ids]), 'Queried masks')
                record(arm / 'queried.npz')
                counts['queried_mask_rows'] += q
                f = value['frontier']
                profile = spec['profiles'][p['profile']]
                audit.audit_frontier(f, poses[ids], full[ids], critical, ks, spec['requirements'],
                                     costs[ids], profile, spec['optimization']['gap'])
                for r, ref in zip(f['frontier'], refs[p['profile']]):
                    chosen = [ids[i] for i in r['selected_ids']] if r['selected_ids'] is not None else None
                    audit.require(r['full_candidate_ids'] == chosen, 'Selected ID mapping')
                    metrics = r['metrics']
                    counts['feasible_deployments' if metrics else 'missing_solution_records'] += 1
                    lower = upper = None
                    if metrics:
                        audit.require(ref['upper_bound_count'] is not None and
                                      metrics['covered_count'] <= ref['upper_bound_count'] + 1e-5,
                                      'Reference bound contradicts online deployment')
                        lower = max(0., ref['metrics']['coverage_pct'] - metrics['coverage_pct']) if ref['metrics'] else None
                        upper = max(0., 100 * ref['upper_bound_count'] / n - metrics['coverage_pct'])
                    row = lookup[p['profile'], p['method'], '' if p['seed'] is None else str(p['seed']), r['budget_k']]
                    audit.check_csv(row, dict(status=r['status'], coverage_pct=None if metrics is None else metrics['coverage_pct'],
                        **{key: val for key, val in (metrics or {}).items() if key not in ('coverage_pct', 'violations')},
                        queried_pool_gap=r['certified_gap'], reference_status=ref['status'],
                        reference_gap=ref['certified_gap'], loss_lower_pp=lower, loss_upper_pp=upper,
                        online_all_k_sec=value['online_all_k_sec'], planning_sec=p['planning_sec'],
                        visibility_sec=value['visibility_sec'], rays_submitted=value['work'].get('rays_submitted', 0),
                        **meta))
    root_rows = audit.read_csv(root / 'comparison.csv')
    key = lambda r: (r['case'], r['profile'], r['method'], r['seed'], r['budget_k'])
    audit.require(sorted(root_rows, key=key) == sorted(all_rows, key=key), 'Root/case CSV mismatch')
    record(root / 'comparison.csv')
    core.verify(root)
    budget.verify_library(root)
    return dict(status='complete', **counts, references=dict(refs_summary), input_hashes=input_hashes,
        physical_raycast_rerun=False, solver_rerun=False,
        scope='Independent saved-array metric/constraint/bound checks; geometry replay uses frozen implementation. '
              'Selected-pose fresh direct raycasting was performed during each case, not this postprocessor.')


def summarize(root):
    rows = audit.read_csv(root / 'comparison.csv')
    conditions, times = defaultdict(lambda: defaultdict(list)), {}
    methods = sorted({r['method'] for r in rows})
    for r in rows:
        conditions[r['case'], r['profile'], r['budget_k']][r['method']].append(r)
        key = r['case'], r['profile'], r['method'], r['seed']
        value = {field: float(r[field]) for field in
                 ('online_all_k_sec', 'rays_submitted', 'planning_sec', 'visibility_sec', 'geometry_fill_count')}
        if key in times:
            audit.same(value, times[key], 'Repeated K frontier accounting')
        times[key] = value
    common = {key for key, groups in conditions.items() if set(groups) == set(methods) and
              all(r['status'] == 'feasible' for group in groups.values() for r in group)}
    metric_fields = ('coverage_pct', 'critical_coverage_pct', 'overlap_pct', 'installation_cost',
                     'loss_lower_pp', 'loss_upper_pp')
    map_rows, summaries = [], []
    for method in methods:
        by_map = defaultdict(list)
        for key in sorted(common):
            name = key[0].rsplit('_', 1)[0]
            group = conditions[key][method]
            by_map[name].append({f: mean([float(r[f]) for r in group])
                                if all(r.get(f, '') != '' for r in group) else None for f in metric_fields})
        for name, values in sorted(by_map.items()):
            map_rows.append(dict(method=method, geometry=name, common_feasible_conditions=len(values),
                **{f: mean([v[f] for v in values]) if all(v[f] is not None for v in values) else None
                   for f in metric_fields}))
        trial_rows = [r for r in rows if r['method'] == method]
        statuses = Counter(r['status'] for r in trial_rows)
        selected = [r for r in map_rows if r['method'] == method]
        # Seeds first, then profiles/scenes within geometry; K rows are not repeated timings.
        grouped_time = defaultdict(list)
        for (case, profile, m, seed), value in times.items():
            if m == method:
                grouped_time[case, profile].append(value)
        time_maps = defaultdict(list)
        for (case, profile), values in grouped_time.items():
            time_maps[case.rsplit('_', 1)[0]].append({f: mean([v[f] for v in values]) for f in values[0]})
        summaries.append(dict(method=method, total_trial_rows=len(trial_rows),
            feasible_trial_rows=statuses['feasible'], infeasible_trial_rows=statuses['infeasible'],
            unknown_trial_rows=statuses['no_feasible_found'], common_feasible_conditions=len(common),
            geometries_with_common_feasible_conditions=len(by_map),
            **{f: mean([r[f] for r in selected]) if selected and all(r[f] is not None for r in selected) else None
               for f in metric_fields},
            **{'mean_' + f: mean([mean([v[f] for v in values]) for values in time_maps.values()])
               for f in next(iter(times.values()))}))
    core.write_csv(root / 'method_summary.csv', summaries)
    core.write_csv(root / 'map_summary.csv', map_rows)
    return summaries


def finalize(root):
    started = time.perf_counter()
    mechanism.aggregate_pairs(root)
    # The reusable development aggregation writes a provisional status; this
    # evaluation is only complete after the independent array audit below.
    core.save(root / 'report_status.json', dict(status='validating'))
    validation = verify_arrays(root)
    summaries = summarize(root)
    spec = audit.read(root / 'spec.json')
    scope = ('Prospective reserved geometries' if spec['evaluation']['mode'] == 'reserved' else
             'Development-only functional smoke; not performance evidence')
    lines = ['# Frozen Library Evaluation', '', '## Material Passport',
             '- Mode: run and post-completion saved-array validation.', '- Scope: ' + scope + '.',
             '- Primary contrast fixed before evaluation: anchor vs geometry portfolio.',
             '- Seed means first, then equal geometry means over conditions feasible for every method.',
             '- Paired contrasts use their own common feasible conditions; denominators can differ.',
             '- Missing/infeasible trials are not zero-filled. See feasibility counts and per-map CSV.',
             '- Times are whole-K-frontier costs across all runs, not single-K latency.',
             '- Fixed Q counts poses, not rays or wall time; geometry fill is explicit.',
             '- Shared-server single-run timings; no speedup significance claim or offline-cost amortization.',
             '- No population inference, unseen-topology claim, RL training or real-road detection validation.',
             '', '| Method | Coverage % | Feasible trial rows | Mean all-K seconds |',
             '|---|---:|---:|---:|']
    for r in summaries:
        coverage = 'TBD' if r['coverage_pct'] is None else f"{r['coverage_pct']:.6f}"
        lines.append(f"| {r['method']} | {coverage} | {r['feasible_trial_rows']}/{r['total_trial_rows']} | {r['mean_online_all_k_sec']:.3f} |")
    lines += ['', '## Artifacts', '- comparison.csv: raw trials and bound-derived loss intervals.',
              '- paired_effects.csv / ablation_summary.csv: prespecified paired contrasts.',
              '- method_summary.csv / map_summary.csv: quality, feasibility and timing.',
              '- validation_summary.json: metrics, constraints, certificates, mask agreement and hashes.',
              '- finalization.json: required completion marker in addition to manifest.json.', '']
    (root / 'EVALUATION_REPORT.md').write_text('\n'.join(lines))
    core.save(root / 'validation_summary.json', validation)
    core.save(root / 'report_status.json', dict(status='complete', scope=scope,
        primary_contrast=spec['evaluation']['primary_contrast'], descriptive_only=True))
    core.save(root / 'finalization.json', dict(status='complete', finished_at=core.now(),
        wall_sec=time.perf_counter() - started, physical_raycast_rerun=False, solver_rerun=False,
        artifact_hashes={name: core.digest(root / name) for name in ('comparison.csv', 'paired_effects.csv',
            'ablation_summary.csv', 'method_summary.csv', 'map_summary.csv', 'validation_summary.json',
            'report_status.json', 'EVALUATION_REPORT.md')}))
