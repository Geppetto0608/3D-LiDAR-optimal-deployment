"""Proposal x selector comparison with fresh single-K workers and causal traces.

Defaults use already-observed development maps. No previous target solutions,
target masks or reference warm starts are read. --execute is mandatory.
"""
from argparse import ArgumentParser
from pathlib import Path
import csv
import json
import os
from importlib import metadata
import shutil
import subprocess
import sys
import time

import numpy as np

import library_budget_study as budget
import library_mechanism_study as mechanism
import library_rsu_stress as core
from src.methods.rsu_coverage_greedy import select
from src.methods.rsu_coverage_milp import assess, solve_frontier
from src.core.placement_decisions import amortization
from src.roadside.rsu_stress import domain, scene

BASE = Path(__file__).resolve().parent
PROPOSALS = ('library', 'geometry_union', 'random', 'full')


def save_state(path, value):
    temporary = path.with_name(path.name + '.tmp')
    core.save(temporary, value)
    temporary.replace(path)


def verify_inputs(root, manifest):
    if core.digest(root / 'spec.json') != manifest['spec_sha256']:
        raise RuntimeError('Changed run specification')
    for name, expected in manifest.get('input_hashes', {}).items():
        if core.digest(root / name) != expected:
            raise RuntimeError('Changed frozen input: ' + name)
    for name, expected in manifest['source_hashes'].items():
        if core.digest(root / 'source' / name) != expected:
            raise RuntimeError('Changed frozen source: ' + name)
    for name, expected in manifest['library_hashes'].items():
        if Path(name).name in ('result.json', 'layouts.json') and core.digest(root / name) != expected:
            raise RuntimeError('Changed source library input: ' + name)


def worker_environment():
    return dict(os.environ, CUDA_VISIBLE_DEVICES='', OPENBLAS_NUM_THREADS='1',
                OMP_NUM_THREADS='1', MKL_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')


def config(smoke=False):
    spec = budget.default_spec()
    spec['schema'] = 'trc_factorial_v1'
    spec['comparison'] = dict(proposals=list(PROPOSALS), repeats=3, order_seed=912,
        online_seconds=60., reference_seconds=1800., repair_starts=8,
        checkpoints_sec=[1., 5., 10., 30., 60.], quality_targets_pct=[50., 70., 90.],
        hard_job_seconds=7200., min_free_disk_gib=4.)
    if smoke:
        old = budget.smoke_spec()
        spec.update(targets=old['targets'], sampling=old['sampling'],
            target_k={d['name']: [old['target_k'][d['name']][0]] for d in old['targets']},
            profiles={n: spec['profiles'][n] for n in ('base', 'cost_critical60')},
            query_budget=32, random_seeds=[0], scene_levels=['dense'])
        spec['comparison'].update(repeats=1, online_seconds=8., reference_seconds=3.,
            repair_starts=2, checkpoints_sec=[1., 3., 8.], hard_job_seconds=300.)
        spec['optimization'].update(surrogate_seconds=.2, min_seconds=.1, stagnation_seconds=.1)
    return spec


def jobs(spec):
    out = []
    for d in spec['targets']:
        for level in spec['scene_levels']:
            for profile in spec['profiles']:
                for k in spec['target_k'][d['name']]:
                    for repeat in range(spec['comparison']['repeats']):
                        for proposal in spec['comparison']['proposals']:
                            seeds = spec['random_seeds'] if proposal == 'random' else [None]
                            for seed in seeds:
                                selectors = ['greedy_repair_swap', 'milp']
                                if proposal == 'full':
                                    selectors += ['greedy']
                                for selector in selectors:
                                    out.append(dict(descriptor=d, level=level, profile=profile, k=k,
                                        repeat=repeat, proposal=proposal, selector=selector, seed=seed,
                                        role='online'))
                    out.append(dict(descriptor=d, level=level, profile=profile, k=k, repeat=0,
                        proposal='full', selector='milp', seed=None, role='reference'))
    np.random.default_rng(spec['comparison']['order_seed']).shuffle(out)
    return [dict(item, job_id=f'job_{i:05d}') for i, item in enumerate(out)]


def validate(spec, library):
    if set(spec) != set(config()) or spec['schema'] != 'trc_factorial_v1':
        raise ValueError('Unknown comparison specification')
    c = spec['comparison']
    if (set(c) != set(config()['comparison']) or type(c['repeats']) is not int or c['repeats'] < 1
            or type(c['order_seed']) is not int or c['order_seed'] < 0
            or type(c['repair_starts']) is not int or c['repair_starts'] < 1
            or not c['proposals'] or len(set(c['proposals'])) != len(c['proposals'])
            or not set(c['proposals']).issubset(PROPOSALS)):
        raise ValueError('Invalid comparison axes')
    for key in ('online_seconds', 'reference_seconds', 'hard_job_seconds', 'min_free_disk_gib'):
        if not np.isfinite(c[key]) or c[key] <= 0:
            raise ValueError('Invalid time/storage limit')
    for key in ('checkpoints_sec', 'quality_targets_pct'):
        values = c[key]
        if not values or values != sorted(set(values)) or not np.isfinite(values).all() or min(values) <= 0:
            raise ValueError('Invalid trace reporting thresholds')
    if max(c['quality_targets_pct']) > 100 or max(c['checkpoints_sec']) > c['online_seconds']:
        raise ValueError('Reporting thresholds exceed declared domain/budget')
    compatible = {k: spec[k] for k in budget.default_spec()}
    compatible['schema'] = 'library_lowk_cost_v1'
    checked = budget.plan(compatible, library)
    if any(d['candidates'] < spec['query_budget'] for d in checked['domains']):
        raise ValueError('Q exceeds domain')
    source_spec, _ = budget.read_library(library)
    if any(mechanism.geometry_key(d) in {mechanism.geometry_key(s) for s in source_spec['sources']}
           for d in spec['targets']):
        raise ValueError('Target duplicates source geometry')
    # Observed development data are deliberate here, not newly sealed tests.
    if any(d not in core.default_spec()['targets'] for d in spec['targets']):
        raise ValueError('This first comparison runner is development-only')
    work = jobs(spec)
    return dict(jobs=len(work), online_jobs=sum(j['role'] == 'online' for j in work),
        reference_jobs=sum(j['role'] == 'reference' for j in work),
        nominal_cap_sum_hours=sum(c['reference_seconds'] if j['role']=='reference'
                                 else c['online_seconds'] for j in work)/3600.,
        cap_note='Not a duration forecast or hard wall cap; imports/preprocessing/verification can add time',
        scope='Fresh sequential single-K development workers; soft online deadline; no new source solve',
        real_road_status='pending_input', domains=checked['domains'])


def propose(root, spec, problem, costs, job, directory):
    name, q = job['proposal'], spec['query_budget']
    n = len(problem['poses'])
    meta = dict(library_count=0, geometry_fill_count=0)
    if name == 'full':
        return list(range(n)), meta
    if name == 'random':
        return sorted(np.random.default_rng(job['seed']).permutation(n)[:q].tolist()), meta
    if name == 'library':
        source = json.loads((root / 'library_spec.json').read_text())
        variant = dict(source_count=spec['source_count'], alternative_count=spec['alternatives'],
                       retrieval='nearest', selector='diverse', seed=None)
        pool = mechanism.transfer_pool(root, source['sources'], problem, variant)
        core.save(directory / 'transfer.json', pool)
        ids = pool['order']
        if len(ids) == q:
            return sorted(ids), dict(library_count=q, geometry_fill_count=0)
        if len(ids) > q:
            optical = core._optical_masks(problem['poses'][ids].astype(np.float32),
                problem['targets'].astype(np.float32), core._profile_values(problem['profile']))
            chosen = [ids[i] for i in core.shortlist(optical, problem['poses'][ids], q, double=True)]
            return sorted(chosen), dict(library_count=q, geometry_fill_count=0)
    optical = core._optical_masks(problem['poses'].astype(np.float32),
        problem['targets'].astype(np.float32), core._profile_values(problem['profile']))
    union = core.shortlist(optical, problem['poses'], q)
    if name == 'geometry_union':
        return sorted(union), meta
    if name == 'library':
        chosen, fill = mechanism.fill_shortlist(ids, union, q, n)
        return sorted(chosen + fill), dict(library_count=len(chosen), geometry_fill_count=len(fill))
    raise ValueError('Unknown proposal')


def quality_at(trace, seconds):
    observed = [p for p in trace if p['elapsed_sec'] <= seconds and p.get('lower') is not None]
    return max((p['lower'] for p in observed), default=None)


def worker(root, job):
    spec = json.loads((root / 'spec.json').read_text())
    directory = root / 'jobs' / job['job_id']
    directory.mkdir(parents=True, exist_ok=False)
    begin = time.perf_counter()
    problem = domain(job['descriptor'], spec['sampling'])
    costs, cost_info = budget.installation_costs(problem, spec['cost_model'])
    mesh = scene(problem, job['level'])
    prepared = time.perf_counter()
    ids, proposal_meta = propose(root, spec, problem, costs, job, directory)
    if len(ids) != len(set(ids)) or (job['proposal'] != 'full' and len(ids) != spec['query_budget']):
        raise RuntimeError('Proposal cardinality mismatch')
    core.save(directory / 'proposal.json', dict(ids=ids, **proposal_meta))
    proposed = time.perf_counter()
    masks, visibility_sec, work = core.query(mesh, problem, ids)
    ready = time.perf_counter()
    elapsed = ready - begin
    c = spec['comparison']
    cap = c['reference_seconds'] if job['role'] == 'reference' else c['online_seconds'] - elapsed
    profile, k = spec['profiles'][job['profile']], job['k']
    cost_cap = None if profile['cost_per_k'] is None else profile['cost_per_k'] * k
    trace = []
    if cap <= 0:
        selection = dict(status='budget_exhausted_before_selection', selected_ids=None, metrics=None)
    elif job['selector'] == 'milp':
        f = solve_frontier(problem['poses'][ids], masks, problem['critical'], [k], spec['requirements'],
            seconds=cap, alternatives=1, threads=spec['optimization']['threads'],
            soft_mem_gb=spec['optimization']['soft_memory_gb'], stop_gap=spec['optimization']['gap'],
            stop_min_sec=min(cap, spec['optimization']['min_seconds']),
            stop_stagnation_sec=spec['optimization']['stagnation_seconds'],
            candidate_costs=costs[ids], cost_limits={k: cost_cap} if cost_cap is not None else None,
            critical_coverage_ratio=profile['critical_coverage_ratio'])
        selection = f['frontier'][0]
        offset = elapsed + f['preparation_sec'] + selection['heuristic_sec'] + selection['model_build_sec']
        trace = [dict(elapsed_sec=offset + p['solver_sec'], lower=p['lower'],
                      upper=p['upper'], phase='solver_callback') for p in selection['quality_time_trace'][:-1]]
    else:
        selection = select(problem['poses'][ids], masks, problem['critical'], k, spec['requirements'],
            costs=costs[ids], cost_budget=cost_cap, critical_ratio=profile['critical_coverage_ratio'],
            method=job['selector'], seconds=cap, starts=c['repair_starts'])
        trace = [dict(p, elapsed_sec=elapsed + p['elapsed_sec']) for p in selection['quality_time_trace']]
    finished = time.perf_counter()
    if selection['metrics'] is not None:
        trace.append(dict(elapsed_sec=finished-begin, lower=selection['metrics']['covered_count'], phase='return'))
    trace.sort(key=lambda p: p['elapsed_sec'])
    selected = selection['selected_ids']
    validation_start = time.perf_counter()
    if selected is not None:
        global_ids = [ids[i] for i in selected]
        direct, _, _ = core.query(mesh, problem, global_ids, direct=True)
        if not np.array_equal(direct, masks[selected]):
            raise RuntimeError('Independent saved-deployment raycast mismatch')
        metrics = assess(problem['poses'][ids], masks, selected, problem['critical'], spec['requirements'], k,
            candidate_costs=costs[ids], cost_budget=cost_cap,
            critical_coverage_ratio=profile['critical_coverage_ratio'])
        if metrics != selection['metrics'] or not metrics['feasible']:
            stored = selection['metrics']
            differences = {key: dict(stored=stored.get(key), replayed=metrics.get(key))
                for key in sorted(set(stored) | set(metrics)) if stored.get(key) != metrics.get(key)}
            core.save(directory / 'validation_failure.json', dict(stage='feasibility_replay', job=job,
                selected_ids=selected, global_ids=global_ids, stored_metrics=stored,
                replayed_metrics=metrics, mismatched_fields=differences))
            raise RuntimeError('Feasibility replay mismatch; see validation_failure.json')
        np.save(directory / 'poses.npy', problem['poses'][global_ids])
        np.savez_compressed(directory / 'coverage.npz', targets=problem['targets'],
                           critical=problem['critical'], density=direct.sum(axis=0))
    result = dict(job=job, status='complete', selection=selection, trace=trace, proposal=proposal_meta,
        query_ids_sha256=mechanism.hashlib.sha256(json.dumps(ids).encode()).hexdigest(),
        domain_sha256=mechanism.hashlib.sha256(b''.join(np.ascontiguousarray(a).tobytes()
            for a in (problem['poses'], problem['targets'], problem['critical'], costs))).hexdigest(),
        candidate_count=len(problem['poses']), query_count=len(ids), target_count=len(problem['targets']),
        preparation_sec=prepared-begin, planning_sec=proposed-prepared, visibility_sec=visibility_sec,
        preselection_sec=ready-begin, selection_sec=finished-ready, online_sec=finished-begin,
        soft_limit_overrun_sec=max(0., finished-begin-c['online_seconds']) if job['role']=='online' else None,
        validation_sec=time.perf_counter()-validation_start, work=work, cost_model=cost_info,
        validated_direct=selected is not None,
        timing_scope='domain/mesh/cost/source-read/proposal/query/selection; imports and final verification excluded')
    core.save(directory / 'result.json', result)


def report(root):
    spec = json.loads((root / 'spec.json').read_text())
    expected = json.loads((root / 'jobs.json').read_text())
    results = [json.loads((root / 'jobs' / j['job_id'] / 'result.json').read_text()) for j in expected]
    def condition(j):
        return (j['descriptor']['name'], j['level'], j['profile'], j['k'])
    references = {condition(r['job']): r for r in results if r['job']['role'] == 'reference'}
    rows, times, targets = [], [], []
    hashes, domains = {}, {}
    for r, j in zip(results, expected):
        if r['status'] != 'complete' or r['job'] != j:
            raise RuntimeError('Incomplete/mismatched job')
        domain_key = condition(j)
        if 'domain_sha256' in r:
            if domain_key in domains and domains[domain_key] != r['domain_sha256']:
                raise RuntimeError('Candidate/target/cost domain changed across methods')
            domains[domain_key] = r['domain_sha256']
        # Exact factorial pairs must share proposal IDs despite selector differences.
        pair = (*condition(j), j['repeat'], j['proposal'], j['seed'], j['role'])
        if pair in hashes and hashes[pair] != r['query_ids_sha256']:
            raise RuntimeError('Proposal changed across selectors: cannot claim a factorial comparison')
        hashes[pair] = r['query_ids_sha256']
        s = r['selection']
        row = dict(job_id=j['job_id'], geometry=j['descriptor']['name'], scene=j['level'],
            profile=j['profile'], k=j['k'], repeat=j['repeat'], proposal=j['proposal'],
            selector=j['selector'], seed=j['seed'], role=j['role'], status=s['status'],
            coverage_pct=s['metrics']['coverage_pct'] if s['metrics'] else None,
            overlap_pct=s['metrics']['overlap_pct'] if s['metrics'] else None,
            critical_coverage_pct=s['metrics']['critical_coverage_pct'] if s['metrics'] else None,
            installation_cost=s['metrics']['installation_cost'] if s['metrics'] else None,
            online_sec=r['online_sec'], validation_sec=r['validation_sec'],
            preselection_sec=r['preselection_sec'], query_count=r['query_count'],
            rays=r['work'].get('rays_submitted', 0), **r['proposal'])
        rows.append(row)
        if j['role'] == 'reference':
            continue
        ref = references[condition(j)]['selection']
        upper = ref.get('upper_bound_count')
        if s['metrics'] is not None and (ref['status'] == 'infeasible' or
                (upper is not None and upper + 1e-5 < s['metrics']['covered_count'])):
            raise RuntimeError('Reference certificate contradicts an online feasible deployment')
        for checkpoint in spec['comparison']['checkpoints_sec']:
            lower = quality_at(r['trace'], checkpoint)
            times.append(dict(**row, checkpoint_sec=checkpoint, feasible_by_checkpoint=lower is not None,
                coverage_at_checkpoint_pct=100*lower/r['target_count'] if lower is not None else None,
                reference_upper_count=upper,
                loss_upper_pp=100*max(0., upper-lower)/r['target_count']
                    if lower is not None and upper is not None else None))
        for threshold in spec['comparison']['quality_targets_pct']:
            hits = [p['elapsed_sec'] for p in r['trace'] if p.get('lower') is not None
                    and 100*p['lower']/r['target_count'] >= threshold
                    and p['elapsed_sec'] <= spec['comparison']['online_seconds']]
            targets.append(dict(**row, target_coverage_pct=threshold, reached=bool(hits),
                first_observed_sec=min(hits) if hits else None,
                observation_budget_sec=spec['comparison']['online_seconds']))
    core.write_csv(root / 'comparison.csv', rows)
    core.write_csv(root / 'quality_time.csv', times)
    core.write_csv(root / 'time_to_quality.csv', targets)
    # Accounting is paired at the SAME achieved quality, not at arbitrary run endpoints.
    amortized = []
    offline = json.loads((root / 'offline_cost.json').read_text()) if (root / 'offline_cost.json').exists() else None
    lookup = {(r['geometry'], r['scene'], r['profile'], r['k'], r['repeat'],
               r['proposal'], r['selector'], r['target_coverage_pct']): r
              for r in targets if r['proposal'] != 'random'}
    if offline is not None:
        for r in targets:
            if r['proposal'] != 'library':
                continue
            for other in ('greedy', 'greedy_repair_swap', 'milp'):
                key = (r['geometry'], r['scene'], r['profile'], r['k'], r['repeat'],
                       'full', other, r['target_coverage_pct'])
                b = lookup.get(key)
                if b is None:
                    continue
                both = r['reached'] and b['reached']
                accounting = amortization(offline['recorded_source_worker_sum_sec'],
                    r['first_observed_sec'], b['first_observed_sec'], [1, 10, 100, 1000]) if both else None
                amortized.append(dict(geometry=r['geometry'], scene=r['scene'], profile=r['profile'],
                    k=r['k'], repeat=r['repeat'], library_selector=r['selector'], baseline_selector=other,
                    target_coverage_pct=r['target_coverage_pct'], both_reached=both,
                    library_reached=r['reached'], baseline_reached=b['reached'], accounting=accounting))
        core.save(root / 'amortization.json', dict(offline=offline, pairs=amortized,
            scope='Historical source-worker sum is a disclosed cost proxy, not a calibrated deployment quotation'))
    core.save(root / 'report.json', dict(status='complete', rows=len(rows), paired_proposals_checked=True,
        scope='Raw single-K results; no zero imputation, cross-geometry pooling or speedup claim',
        unobserved_feasible_times='MILP warm-start availability is not timestamped; first observation is conservative',
        domain_fingerprints_checked=len(domains),
        source_build_amortization=('Historical cost proxy in amortization.json; excluded from online_sec'
            if offline is not None else 'Offline construction cost unavailable; excluded from online_sec')))


def execute(spec, library, output, *, detach=False, validate_results=False):
    checked = validate(spec, library)
    output = output.resolve()
    if output.exists():
        raise FileExistsError(output)
    parent = output.parent
    while not parent.exists():
        parent = parent.parent
    if shutil.disk_usage(parent).free / 2**30 < spec['comparison']['min_free_disk_gib']:
        raise RuntimeError('Insufficient free output storage')
    if core.available_ram() < 12.:
        raise RuntimeError('Need at least 12 GiB available RAM')
    source_spec, library_hashes = budget.read_library(library)
    output.mkdir(parents=True)
    source = output / 'source'
    source.mkdir()
    for path in sorted(BASE.glob('*.py')) + sorted((BASE / 'src').rglob('*.py')):
        dest = source / path.relative_to(BASE)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
    shutil.copytree(BASE / 'configs', source / 'configs')
    shutil.copytree(BASE / 'data/scenarios', source / 'data/scenarios')
    for name in library_hashes:
        if Path(name).name not in ('result.json', 'layouts.json'):
            continue
        dest = output / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(library / name, dest)
        if core.digest(dest) != library_hashes[name]:
            raise RuntimeError('Source copy hash mismatch')
    core.save(output / 'library_spec.json', source_spec)
    core.save(output / 'spec.json', spec)
    work = jobs(spec)
    core.save(output / 'jobs.json', work)
    manifest = dict(status='prepared', started_at=core.now(), plan=checked, completed=[],
        validate_results=validate_results,
        effective_execution=dict(workers=1, threads=spec['optimization']['threads'],
            hard_job_seconds=spec['comparison']['hard_job_seconds'],
            inherited_execution_note='Legacy execution fields are schema inputs, not this supervisor limits'),
        library_hashes=library_hashes, source_hashes={str(p.relative_to(source)): core.digest(p)
            for p in source.rglob('*') if p.is_file()}, spec_sha256=core.digest(output / 'spec.json'))
    core.save(output / 'hardware.json', dict(core.hardware(output), python=sys.version,
        packages={name: metadata.version(name) for name in ('numpy', 'scipy', 'open3d', 'gurobipy')}))
    source_times = {d['name']: json.loads((library / 'library' / d['name'] / 'result.json').read_text())['wall_sec']
                    for d in source_spec['sources']}
    core.save(output / 'offline_cost.json', dict(recorded_source_worker_sum_sec=sum(source_times.values()),
        per_source_sec=source_times, source_result_hashes={p: h for p, h in library_hashes.items()
            if p.endswith('result.json')},
        scope='Historical aggregate worker wall time; excludes launcher/import, not elapsed parallel campaign time'))
    (output / 'logs').mkdir()
    manifest['input_hashes'] = {name: core.digest(output / name) for name in
        ('spec.json', 'jobs.json', 'library_spec.json', 'offline_cost.json', 'hardware.json')}
    save_state(output / 'manifest.json', manifest)
    if detach:
        command = [sys.executable, '-u', str(source / 'trc_comparison.py'),
                   '--orchestrate', '--output', str(output), '--execute']
        with (output / 'launcher.log').open('x') as log:
            process = subprocess.Popen(command, cwd=source, env=worker_environment(),
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        save_state(output / 'launch.json', dict(pid=process.pid, command=command, launched_at=core.now(),
            note='Detached sequential supervisor; no automatic retry or parameter adjustment'))
        return dict(status='launched', pid=process.pid, completed=[])
    return orchestrate(output)


def orchestrate(output):
    manifest = json.loads((output / 'manifest.json').read_text())
    if manifest['status'] != 'prepared' or manifest['completed']:
        raise RuntimeError('Only a freshly prepared campaign may start; no implicit resume')
    with (output / 'supervisor.lock').open('x') as lock:
        lock.write(str(os.getpid()) + '\n')
    source = output / 'source'
    env = worker_environment()
    try:
        verify_inputs(output, manifest)
        spec = json.loads((output / 'spec.json').read_text())
        work = json.loads((output / 'jobs.json').read_text())
        if work != jobs(spec):
            raise RuntimeError('Job schedule differs from frozen specification')
        manifest.update(status='running', supervisor_pid=os.getpid())
        save_state(output / 'manifest.json', manifest)
        print(f"{core.now()} START jobs={len(work)} sequential workers=1", flush=True)
        for j in work:
            if core.available_ram() < 12.:
                raise RuntimeError('Available RAM below 12 GiB before next worker')
            if shutil.disk_usage(output).free / 2**30 < spec['comparison']['min_free_disk_gib']:
                raise RuntimeError('Output storage guard before next worker')
            manifest.update(current_job=j['job_id'], current_job_started_at=core.now())
            save_state(output / 'manifest.json', manifest)
            print(f"{core.now()} START {j['job_id']} [{len(manifest['completed'])+1}/{len(work)}]", flush=True)
            before = time.perf_counter()
            with (output / 'logs' / (j['job_id'] + '.log')).open('w') as log:
                subprocess.run([sys.executable, '-u', str(source / 'trc_comparison.py'),
                    '--worker', j['job_id'], '--output', str(output), '--execute'], env=env, cwd=source,
                    stdout=log, stderr=subprocess.STDOUT, check=True,
                    timeout=spec['comparison']['hard_job_seconds'])
            manifest['completed'].append(dict(job_id=j['job_id'], process_wall_sec=time.perf_counter()-before))
            save_state(output / 'manifest.json', manifest)
            print(f"{core.now()} DONE {j['job_id']} [{len(manifest['completed'])}/{len(work)}]", flush=True)
        verify_inputs(output, manifest)
        manifest.update(status='reporting', current_job=None)
        save_state(output / 'manifest.json', manifest)
        report(output)
        if manifest.get('validate_results'):
            manifest['status'] = 'validating'
            save_state(output / 'manifest.json', manifest)
            print(f'{core.now()} VALIDATING saved deployments and reports', flush=True)
            with (output / 'logs' / 'validation.log').open('w') as log:
                subprocess.run([sys.executable, '-u', str(source / 'trc_validation.py'),
                    '--root', str(output)], cwd=source, env=env, stdout=log,
                    stderr=subprocess.STDOUT, check=True, timeout=86400.)
        manifest.update(status='complete', finished_at=core.now())
        print(f'{core.now()} COMPLETE jobs={len(work)}', flush=True)
    except BaseException as exc:
        manifest.update(status='failed', error=repr(exc), finished_at=core.now())
        print(f'{core.now()} FAILED {exc!r}', flush=True)
        raise
    finally:
        save_state(output / 'manifest.json', manifest)
    return manifest


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--library', type=Path, default=budget.DEFAULT_LIBRARY)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--spec', type=Path)
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--worker')
    parser.add_argument('--orchestrate', action='store_true')
    parser.add_argument('--detach', action='store_true')
    parser.add_argument('--validate-results', action='store_true')
    parser.add_argument('--report-only', action='store_true')
    args = parser.parse_args(argv)
    if (args.worker or args.orchestrate or args.detach) and not args.execute:
        parser.error('Internal execution and detach also require --execute')
    if args.orchestrate:
        orchestrate(args.output.resolve())
        return
    if args.worker:
        root = args.output.resolve()
        manifest = json.loads((root / 'manifest.json').read_text())
        verify_inputs(root, manifest)
        job = next(j for j in json.loads((root / 'jobs.json').read_text()) if j['job_id'] == args.worker)
        worker(root, job)
        return
    if args.report_only:
        report(args.output.resolve())
        return
    if args.spec and args.smoke:
        parser.error('--spec and --smoke are mutually exclusive')
    spec = json.loads(args.spec.read_text()) if args.spec else config(args.smoke)
    print(json.dumps(validate(spec, args.library), indent=2))
    if args.execute:
        result = execute(spec, args.library.resolve(), args.output,
                         detach=args.detach, validate_results=args.validate_results)
        print(json.dumps(dict(status=result['status'], completed=len(result['completed']), pid=result.get('pid'))))


if __name__ == '__main__':
    main()
