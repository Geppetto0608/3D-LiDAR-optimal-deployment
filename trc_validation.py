"""Post-completion replay of frozen proposals, deployments and causal CSVs.

No optimizer or policy is run. Independent arithmetic and fresh direct rays
check final deployments; optics/meshes are still shared with the simulation.
MILP callback records do not store poses, so those intermediate deployments
cannot be independently raycast here. This limitation is explicit in the report.
"""
from argparse import ArgumentParser
from collections import Counter, defaultdict
from pathlib import Path
import csv
import hashlib
import json
import math
import tempfile
import time

import numpy as np

import trc_comparison as study
from src.roadside.rsu_stress import domain, scene


def require(condition, message):
    if not condition:
        raise ValueError(message)


def equal_number(actual, expected, label):
    if expected is None:
        require(actual in (None, ''), label + ': expected missing')
    else:
        require(actual not in (None, ''), label + ': unexpected missing')
        require(math.isfinite(float(actual)) and math.isclose(float(actual), float(expected),
                rel_tol=1e-9, abs_tol=1e-7), label + ': numeric mismatch')


def check_ids(ids, size, label):
    require(isinstance(ids, list) and all(type(i) is int and 0 <= i < size for i in ids)
            and len(set(ids)) == len(ids), label + ': invalid IDs')


def deployment_metrics(poses, masks, critical, costs, k, requirements, cap, ratio):
    """Independent arithmetic, deliberately not calling the run's assess()."""
    count = len(poses)
    require(count <= k, 'Too many sensors')
    require(len(np.unique(poses[:, :2], axis=0)) == count, 'Duplicate pole')
    for i in range(count):
        distances = np.linalg.norm(poses[i+1:, :2] - poses[i, :2], axis=1)
        require(np.all(distances >= requirements['min_separation_m'] - 1e-7), 'Minimum spacing')
    cost = float(costs.sum())
    require(cap is None or cost <= cap + 1e-7, 'Cost budget')
    density = masks.sum(axis=0, dtype=np.int32)
    n, nc = len(density), int(critical.sum())
    c = int(np.count_nonzero(density > 0))
    d = int(np.count_nonzero(density >= 2))
    cc = int(np.count_nonzero(density[critical] > 0))
    cd = int(np.count_nonzero(density[critical] >= 2))
    require(d >= math.ceil(requirements['overlap_ratio'] * n - 1e-9), 'Global overlap')
    require(cd >= math.ceil(requirements['critical_overlap_ratio'] * nc - 1e-9), 'Critical overlap')
    require(cc >= math.ceil(ratio * nc - 1e-9), 'Critical coverage')
    return density, dict(num_selected=count, covered_count=c, coverage_pct=100*c/n,
        overlap_count=d, overlap_pct=100*d/n, overlap_of_covered_pct=100*d/c if c else None,
        critical_overlap_count=cd, critical_overlap_pct=100*cd/nc if nc else None,
        mean_density=float(density.mean()), feasible=True, violations=[],
        installation_cost=cost, cost_budget=cap, critical_covered_count=cc,
        critical_coverage_pct=100*cc/nc if nc else None)


def check_trace(result):
    final = result['selection']['metrics']
    require(math.isfinite(result['online_sec']) and result['online_sec'] >= 0, 'Invalid online time')
    previous_t, previous_l = -1., -1
    for point in result['trace']:
        t, lower = point['elapsed_sec'], point['lower']
        require(math.isfinite(t) and 0 <= t and previous_t <= t <= result['online_sec'] + 1e-5,
                'Trace timestamp outside observed execution')
        previous_t = t
        if lower is None:
            continue
        require(final is not None, 'Trace feasible but final deployment missing')
        require(float(lower).is_integer() and previous_l <= lower <= final['covered_count'],
                'Trace lower bound inconsistent with retained best')
        previous_l = lower
        if point.get('upper') is not None:
            require(math.isfinite(point['upper']) and point['upper'] + 1e-5 >= lower,
                    'Trace upper below feasible objective')


def _rows(path, keys):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    indexed = {tuple(row[k] for k in keys): row for row in rows}
    require(len(indexed) == len(rows), 'Duplicate CSV keys: ' + path.name)
    return indexed


def check_csvs(root, spec, results):
    raw = _rows(root/'comparison.csv', ['job_id'])
    quality = _rows(root/'quality_time.csv', ['job_id', 'checkpoint_sec'])
    hits = _rows(root/'time_to_quality.csv', ['job_id', 'target_coverage_pct'])
    key = lambda j: (j['descriptor']['name'], j['level'], j['profile'], j['k'])
    refs = {key(r['job']): r['selection'] for r in results if r['job']['role'] == 'reference'}
    expected_quality, expected_hits = set(), set()
    require(set(raw) == {(r['job']['job_id'],) for r in results}, 'CSV job completeness')
    for r in results:
        j, selection = r['job'], r['selection']
        row = raw[(j['job_id'],)]
        for field in ('selector', 'proposal', 'role'):
            require(row[field] == j[field], 'CSV arm identity')
        require(row['geometry'] == j['descriptor']['name'] and row['scene'] == j['level']
                and row['profile'] == j['profile'], 'CSV condition identity')
        for field in ('k', 'repeat', 'seed'):
            equal_number(row[field], j[field], 'CSV ' + field)
        require(row['status'] == selection['status'], 'CSV status')
        for field in ('coverage_pct', 'overlap_pct', 'critical_coverage_pct', 'installation_cost'):
            equal_number(row[field], selection['metrics'][field] if selection['metrics'] else None, field)
        for field in ('online_sec', 'preselection_sec', 'validation_sec', 'query_count'):
            equal_number(row[field], r[field], field)
        if j['role'] != 'online':
            continue
        ref = refs[key(j)]
        upper = ref.get('upper_bound_count')
        if selection['metrics'] is not None:
            require(ref['status'] != 'infeasible', 'Reference infeasible contradicts feasible online')
            require(upper is None or upper + 1e-5 >= selection['metrics']['covered_count'],
                    'Reference upper below online value')
        for t in spec['comparison']['checkpoints_sec']:
            pair = (j['job_id'], str(t))
            expected_quality.add(pair)
            row = quality[pair]
            lower = max((p['lower'] for p in r['trace'] if p['elapsed_sec'] <= t
                         and p['lower'] is not None), default=None)
            require(row['feasible_by_checkpoint'] == str(lower is not None), 'Checkpoint feasibility')
            equal_number(row['coverage_at_checkpoint_pct'],
                         100*lower/r['target_count'] if lower is not None else None, 'Causal quality')
            equal_number(row['reference_upper_count'], upper, 'Reference upper')
            equal_number(row['loss_upper_pp'], 100*max(0., upper-lower)/r['target_count']
                         if upper is not None and lower is not None else None, 'Bound-derived loss')
        for q in spec['comparison']['quality_targets_pct']:
            pair = (j['job_id'], str(q))
            expected_hits.add(pair)
            row = hits[pair]
            first = min((p['elapsed_sec'] for p in r['trace'] if p['lower'] is not None
                and p['elapsed_sec'] <= spec['comparison']['online_seconds']
                and 100*p['lower']/r['target_count'] >= q), default=None)
            require(row['reached'] == str(first is not None), 'Quality hit censoring')
            equal_number(row['first_observed_sec'], first, 'Quality hit time')
    require(set(quality) == expected_quality and set(hits) == expected_hits, 'Derived CSV completeness')
    return dict(comparison=len(raw), quality_time=len(quality), time_to_quality=len(hits))


def check_amortization(root):
    offline = json.loads((root/'offline_cost.json').read_text())
    amount = 0.
    for name, seconds in offline['per_source_sec'].items():
        source = root/'library'/name/'result.json'
        recorded = json.loads(source.read_text())['wall_sec']
        equal_number(seconds, recorded, 'Source cost proxy')
        require(recorded >= 0, 'Negative source cost proxy')
        amount += recorded
    equal_number(offline['recorded_source_worker_sum_sec'], amount, 'Source cost sum')
    document = json.loads((root/'amortization.json').read_text())
    require(document['offline'] == offline, 'Amortization uses different source costs')
    keys = ['geometry', 'scene', 'profile', 'k', 'repeat', 'target_coverage_pct']
    with (root/'time_to_quality.csv').open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    lookup = {(tuple(r[k] for k in keys), r['proposal'], r['selector']): r for r in rows
              if r['proposal'] != 'random'}
    expected = {(key, selector, other) for key, proposal, selector in lookup if proposal == 'library'
                for other in ('greedy', 'greedy_repair_swap', 'milp') if (key, 'full', other) in lookup}
    observed = set()
    for pair in document['pairs']:
        key = tuple(str(pair[k]) for k in keys)
        identity = (key, pair['library_selector'], pair['baseline_selector'])
        require(identity in expected and identity not in observed, 'Amortization pair mismatch')
        observed.add(identity)
        reused = lookup[(key, 'library', pair['library_selector'])]
        full = lookup[(key, 'full', pair['baseline_selector'])]
        a, b = reused['reached'] == 'True', full['reached'] == 'True'
        require((pair['library_reached'], pair['baseline_reached'], pair['both_reached']) == (a, b, a and b),
                'Amortization matched-quality mismatch')
        account = pair['accounting']
        if not (a and b):
            require(account is None, 'Amortization computed for unreached quality')
            continue
        reuse_time, baseline_time = float(reused['first_observed_sec']), float(full['first_observed_sec'])
        saving = baseline_time - reuse_time
        equal_number(account['break_even_reuses'], math.ceil(amount/saving) if saving > 0 else None,
                     'Break-even count')
        require([v['reuses'] for v in account['scenarios']] == [1, 10, 100, 1000], 'Reuse accounting grid')
        for item in account['scenarios']:
            n = item['reuses']
            equal_number(item['reuse_total_sec'], amount + n*reuse_time, 'Total reuse cost')
            equal_number(item['baseline_total_sec'], n*baseline_time, 'Total baseline cost')
            equal_number(item['amortized_reuse_sec'], amount/n + reuse_time, 'Amortized cost')
    require(observed == expected, 'Missing amortization comparisons')
    return len(observed)


def audit(root):
    begin = time.perf_counter()
    read = lambda p: json.loads(p.read_text())
    manifest, spec = read(root/'manifest.json'), read(root/'spec.json')
    require(manifest['status'] in ('complete', 'validating'), 'Campaign not ready for final validation')
    study.verify_inputs(root, manifest)
    jobs = read(root/'jobs.json')
    require(jobs == study.jobs(spec), 'Job schedule not generated from frozen specification')
    require([j['job_id'] for j in jobs] == [j['job_id'] for j in manifest['completed']],
            'Supervisor completion inventory mismatch')
    require({p.name for p in (root/'jobs').iterdir()} == {j['job_id'] for j in jobs}, 'Unexpected job directories')
    artifact_paths = sorted(p for p in (root/'jobs').rglob('*') if p.is_file())
    artifact_paths += [root/name for name in ('comparison.csv', 'quality_time.csv', 'time_to_quality.csv',
                                             'report.json', 'amortization.json') if (root/name).exists()]
    before = {str(p.relative_to(root)): study.core.digest(p) for p in artifact_paths}
    results = [read(root/'jobs'/j['job_id']/'result.json') for j in jobs]
    grouped = defaultdict(list)
    for job, result in zip(jobs, results):
        require(result['status'] == 'complete' and result['job'] == job, 'Result/job mismatch')
        check_trace(result)
        for field in ('preselection_sec', 'selection_sec', 'validation_sec'):
            require(math.isfinite(result[field]) and result[field] >= 0, 'Invalid measured duration')
        equal_number(result['online_sec'], result['preselection_sec'] + result['selection_sec'], 'Online interval')
        equal_number(result['soft_limit_overrun_sec'],
            max(0., result['online_sec'] - spec['comparison']['online_seconds']) if job['role'] == 'online' else None,
            'Soft budget overrun')
        grouped[(job['descriptor']['name'], job['level'])].append(result)
    feasible, missing, replayed, trace_deployments, rays = 0, 0, 0, 0, 0
    for case_results in grouped.values():
        job = case_results[0]['job']
        problem = domain(job['descriptor'], spec['sampling'])
        costs, _ = study.budget.installation_costs(problem, spec['cost_model'])
        mesh = scene(problem, job['level'])
        fingerprint = hashlib.sha256(b''.join(np.ascontiguousarray(a).tobytes() for a in
            (problem['poses'], problem['targets'], problem['critical'], costs))).hexdigest()
        proposals, paired, required = {}, {}, set()
        with tempfile.TemporaryDirectory(prefix='.validation-', dir=root) as tmp:
            for r in case_results:
                j = r['job']
                folder = root/'jobs'/j['job_id']
                proposal = read(folder/'proposal.json')
                ids = proposal['ids']
                check_ids(ids, len(problem['poses']), 'Proposal')
                require(ids == sorted(ids), 'Proposal order changed')
                require(len(ids) == r['query_count'], 'Query count mismatch')
                require(r['candidate_count'] == len(problem['poses']) and r['target_count'] == len(problem['targets']),
                        'Domain sizes changed')
                require(r['domain_sha256'] == fingerprint, 'Domain fingerprint mismatch')
                require(r['query_ids_sha256'] == hashlib.sha256(json.dumps(ids).encode()).hexdigest(), 'Query hash')
                pkey = (j['proposal'], j['seed'])
                if pkey not in paired:
                    directory = Path(tmp)/str(len(paired))
                    directory.mkdir()
                    expected_ids, meta = study.propose(root, spec, problem, costs, j, directory)
                    paired[pkey] = (expected_ids, meta)
                    replayed += 1
                expected_ids, meta = paired[pkey]
                require(ids == expected_ids and r['proposal'] == meta, 'Proposal replay mismatch')
                require({k: v for k, v in proposal.items() if k != 'ids'} == meta, 'Proposal metadata mismatch')
                proposals[j['job_id']] = ids
                selected = r['selection']['selected_ids']
                if selected is not None:
                    check_ids(selected, len(ids), 'Selected')
                    required.update(ids[i] for i in selected)
                for point in r['trace']:
                    if 'selected_ids' in point:
                        check_ids(point['selected_ids'], len(ids), 'Trace selected')
                        required.update(ids[i] for i in point['selected_ids'])
        needed = sorted(required)
        direct, _, work = study.core.query(mesh, problem, needed, direct=True)
        rays += work.get('rays_submitted', 0)
        positions = {cid: i for i, cid in enumerate(needed)}
        def evaluate(global_ids, j):
            masks = direct[[positions[i] for i in global_ids]]
            profile = spec['profiles'][j['profile']]
            cap = None if profile['cost_per_k'] is None else profile['cost_per_k']*j['k']
            return deployment_metrics(problem['poses'][global_ids], masks, problem['critical'],
                costs[global_ids], j['k'], spec['requirements'], cap, profile['critical_coverage_ratio'])
        for r in case_results:
            j, selection = r['job'], r['selection']
            ids = proposals[j['job_id']]
            folder = root/'jobs'/j['job_id']
            selected = selection['selected_ids']
            if selected is None:
                require(selection['metrics'] is None and not r['validated_direct'], 'Missing-result semantics')
                require(selection['status'] in ('infeasible', 'no_feasible_found', 'budget_exhausted_before_selection'),
                        'Unknown missing status')
                require(not (folder/'poses.npy').exists() and not (folder/'coverage.npz').exists(), 'Stale deployment')
                missing += 1
            else:
                global_ids = [ids[i] for i in selected]
                density, metrics = evaluate(global_ids, j)
                require(selection['status'] == 'feasible' and r['validated_direct'], 'Feasible-result semantics')
                require(set(metrics) == set(selection['metrics']), 'Metric schema differs')
                for field, value in metrics.items():
                    if field in ('violations', 'feasible'):
                        require(selection['metrics'][field] == value, 'Constraint mismatch')
                    else:
                        equal_number(selection['metrics'][field], value, field)
                require(np.array_equal(np.load(folder/'poses.npy', allow_pickle=False), problem['poses'][global_ids]),
                        'Saved poses differ from selected IDs')
                with np.load(folder/'coverage.npz', allow_pickle=False) as saved:
                    require(np.array_equal(saved['targets'], problem['targets']) and
                            np.array_equal(saved['critical'], problem['critical']) and
                            np.array_equal(saved['density'], density), 'Direct density mismatch')
                if selection.get('upper_bound_count') is not None:
                    require(selection['upper_bound_count'] + 1e-5 >= metrics['covered_count'], 'Invalid final bound')
                feasible += 1
            for point in r['trace']:
                if 'selected_ids' in point:
                    _, metrics = evaluate([ids[i] for i in point['selected_ids']], j)
                    equal_number(point['lower'], metrics['covered_count'], 'Trace deployment')
                    trace_deployments += 1
    csv_counts = check_csvs(root, spec, results)
    accounting_pairs = check_amortization(root)
    require(all(study.core.digest(root/name) == h for name, h in before.items()), 'Audit changed raw artifacts')
    study.verify_inputs(root, manifest)
    return dict(status='passed', finished_at=study.core.now(), wall_sec=time.perf_counter()-begin,
        jobs=len(jobs), feasible_deployments=feasible, missing_results=missing,
        statuses=dict(Counter(r['selection']['status'] for r in results)),
        replayed_proposals=replayed, direct_trace_deployments=trace_deployments, rays_submitted=rays,
        csv_rows=csv_counts, amortization_pairs=accounting_pairs,
        unchanged_artifact_files=len(before), artifact_hashes=before,
        validation_source_sha256=study.core.digest(Path(__file__)),
        scope='Frozen synthetic development maps; no solver rerun, no inference or field certification',
        limitations=['Direct rays share the run optics/geometry library, not independent field truth',
                     'MILP callback poses are absent; only their numeric/timing consistency can be checked',
                     'Infeasible/optimal solver certificates are not independently re-solved',
                     'Historical offline costs remain a proxy; no statistical speedup test'])


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    output = root/'validation.json'
    if output.exists():
        raise FileExistsError(output)
    try:
        value = audit(root)
    except BaseException as exc:
        study.save_state(output, dict(status='failed', error=repr(exc), finished_at=study.core.now()))
        raise
    study.save_state(output, value)
    print(json.dumps({k: value[k] for k in ('status', 'jobs', 'feasible_deployments', 'missing_results', 'csv_rows')}))


if __name__ == '__main__':
    main()
