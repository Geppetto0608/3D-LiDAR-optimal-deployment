"""Frozen prospective geometry evaluation; no method tuning or source training."""
from argparse import ArgumentParser
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import resource

import library_budget_study as budget
import library_mechanism_study as mechanism
import library_rsu_stress as core

BASE = Path(__file__).resolve().parent
DEFAULT_DEVELOPMENT = Path('/mnt/hdd/hj_ws_results/library_mechanism_development_20261127')
DEVELOPMENT_SPEC_HASH = 'a6da1e91ce8c40a2e8b8ac7d0e48728d7623c77b25e08908959f04588619778d'
ALGORITHM_HASH = '4168b6d2a636c89632ba7246c0069a2832c46d23bf8110b666c0c426ada5d00f'
# New opt-in modules are not imported by any of the hash-locked algorithms.
# Keep the historical 50-file identity rather than changing its expected hash.
POST_EVALUATION_MODULES = {
    'src/methods/rsu_coverage_greedy.py',
    'src/core/placement_decisions.py',
}
LIBRARY_HASH = 'a0e69c24f8a1ebd99ada2fa0cab7bd722375c1cf352cc8ecaef595a4139e6609'
# Coordinate dependencies outside src; matched in both frozen runs on 2026-12-02.
TRANSFER_HASHES = {
    'prototype_segments.py': 'f00e9977f365c6444bfd637b4016853384897bf4033f0da415e37527585c3fec',
    'prototype_offline.py': '4e22075d646289e483c5f0cf761cc2d4c09728ad888f145572d403b92a57ea1b',
    'prototype_transfer.py': '66ab5211db5eed86ed7d042acc8f05ccf03c7dc93c3b150a415671e5342866d2',
}
EVIDENCE_HASHES = {
    'manifest.json': 'a41025d6b4a21cb21930a9dfcd87d0c41cfd4f5ac49396b53ed2d877647decee',
    'spec.json': '48a618231470a3b49851720effd654ccc22e85ee742cdc582494cc7e69a9077a',
    'report_status.json': 'a83c3c34a99547e0647f120d621bfa1661a450fa74d825c98cdf67a57628a84c',
    'ablation_summary.csv': 'b0c46576bc93d62a99f06b64bf751418033ab5d081a1e10694c378df19c6e6d2',
    'library_provenance.json': '93ea7a4a86e633b639beee9aeb8c26f6b2b7f14e31d2c744f738655396ae4184',
}


def object_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                     allow_nan=False).encode()).hexdigest()


def development_spec():
    value = json.loads((BASE / 'configs/library_mechanism_20261127.json').read_text())
    if object_hash(value) != DEVELOPMENT_SPEC_HASH:
        raise ValueError('Development protocol changed after the reservation')
    return value


def default_spec():
    spec = development_spec()
    spec.update(schema='library_reserved_v1', targets=deepcopy(spec['split']['reserved']))
    # Match the previously declared small/large corridor budget bands by order.
    # No target visibility or feasible results enter this assignment.
    spec['target_k'] = {new['name']: list(spec['target_k'][old['name']])
                        for old, new in zip(spec['split']['development'], spec['targets'])}
    spec['ablation'].update(source_counts=[3], alternative_counts=[12])
    spec['evaluation'] = dict(mode='reserved', development_spec_sha256=DEVELOPMENT_SPEC_HASH,
        development_evidence_sha256=deepcopy(EVIDENCE_HASHES), algorithm_sha256=ALGORITHM_HASH,
        library_artifacts_sha256=LIBRARY_HASH,
        primary_contrast='anchor_vs_geometry_portfolio',
        secondary_contrasts=['anchor_vs_library_nearest_s3_a12_prefix',
            'anchor_vs_library_random_s3_a12_diverse', 'anchor_vs_geometry_union', 'anchor_vs_random'],
        aggregate_unit='geometry_seed_means_first', reserved_performance='TBD')
    return spec


def smoke_spec():
    spec = default_spec()
    old = mechanism.smoke_spec()
    for key in ('targets', 'target_k', 'sampling', 'optimization', 'execution', 'profiles',
                'query_budget', 'random_seeds', 'scene_levels'):
        spec[key] = old[key]
    spec['ablation']['random_source_seeds'] = [0]
    spec['evaluation']['mode'] = 'development_smoke'
    return spec


def verify_algorithms():
    paths = [BASE / name for name in ('library_mechanism_study.py', 'library_budget_study.py',
                                     'library_rsu_stress.py')]
    paths += [p for p in sorted((BASE / 'src').rglob('*.py'))
              if str(p.relative_to(BASE)) not in POST_EVALUATION_MODULES]
    hashes = {str(p.relative_to(BASE)): core.digest(p) for p in paths}
    if object_hash(hashes) != ALGORITHM_HASH:
        raise ValueError('Proposal/physics/solver code differs from the completed development run')
    for name, expected in TRANSFER_HASHES.items():
        if core.digest(BASE / name) != expected:
            raise ValueError('Transfer dependency differs from the completed development run: ' + name)


def validate_contract(spec, sources):
    mode = spec.get('evaluation', {}).get('mode')
    expected = default_spec() if mode == 'reserved' else smoke_spec() if mode == 'development_smoke' else None
    if expected is None or spec != expected:
        raise ValueError('Evaluation settings are locked; no target-dependent tuning/subsets')
    split = spec['split']
    # Preserve the development runner's original refusal to execute reserved maps.
    mechanism.validate_split(split, sources, split['development'])
    partition = 'reserved' if mode == 'reserved' else 'development'
    if any(d not in split[partition] for d in spec['targets']):
        raise ValueError('Evaluation partition mismatch')
    verify_algorithms()


def verify_development(root):
    for name, expected in EVIDENCE_HASHES.items():
        if core.digest(root / name) != expected:
            raise ValueError('Development evidence changed: ' + name)
    manifest = json.loads((root / 'manifest.json').read_text())
    report = json.loads((root / 'report_status.json').read_text())
    if manifest['status'] != 'complete' or report['status'] != 'complete':
        raise ValueError('Development run/report must be complete before release')


def plan(spec, library):
    sources, hashes = budget.read_library(library)
    validate_contract(spec, sources['sources'])
    if object_hash(hashes) != LIBRARY_HASH:
        raise ValueError('Source library is not the frozen development library')
    compatible = {key: spec[key] for key in budget.default_spec()}
    compatible['schema'] = 'library_lowk_cost_v1'
    checked = budget.plan(compatible, library)
    if any(d['candidates'] < spec['query_budget'] for d in checked['domains']):
        raise ValueError('Q exceeds target domain; fixed budget must not shrink')
    arms = len(mechanism.variants(spec)) + 2 + len(spec['random_seeds'])
    refs, opt = checked['reference_rows'], spec['optimization']
    checked.update(expected_rows=refs * arms, arms_per_profile=arms, fixed_q=spec['query_budget'],
        evaluation_mode=spec['evaluation']['mode'],
        solver_cap_sum_hours=(refs * arms * opt['arm_seconds'] + refs * opt['reference_seconds'] +
                              refs * opt['surrogate_seconds']) / 3600.,
        scope='Fixed prospective geometry evaluation; development-only smoke. No source expansion, '
              'RL, detector, parameter search or target-result-based method selection.')
    return checked


def worker(root, job):
    if BASE != root / 'source':
        raise ValueError('Worker must run frozen code')
    manifest, spec = core.verify(root)
    budget.verify_library(root)
    sources = json.loads((root / 'library_spec.json').read_text())
    validate_contract(spec, sources['sources'])
    item = next(j for j in manifest['jobs'] if j['id'] == job)
    if item['descriptor'] not in spec['targets'] or item['scene'] not in spec['scene_levels']:
        raise ValueError('Job not in the released evaluation protocol')
    result = budget.case_job(root, spec, item['descriptor'], item['scene'], planner=mechanism.make_plans)
    core.verify(root)
    budget.verify_library(root)
    result['peak_rss_gib'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**20
    core.save(root / 'job_status' / (job + '.json'), result)


def orchestrate(root):
    if BASE != root / 'source':
        raise ValueError('Supervisor must run frozen code')
    from library_reserved_report import finalize
    core.save(root / 'finalization.json', dict(status='pending', physical_raycast_rerun=False))
    try:
        core.orchestrate(root, entrypoint=Path(__file__).name)
        manifest = json.loads((root / 'manifest.json').read_text())
        manifest.update(status='validating', optimization_finished_at=manifest.pop('finished_at'))
        core.save(root / 'manifest.json', manifest)
        core.save(root / 'finalization.json', dict(status='running', started_at=core.now()))
        finalize(root)
        manifest.update(status='complete', finished_at=core.now())
        core.save(root / 'manifest.json', manifest)
    except BaseException as exc:
        manifest = json.loads((root / 'manifest.json').read_text())
        manifest.update(status='failed', finalization_error=repr(exc), finished_at=core.now())
        core.save(root / 'manifest.json', manifest)
        core.save(root / 'finalization.json', dict(status='failed', error=repr(exc)))
        raise


def main(argv=None):
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--library', type=Path, default=budget.DEFAULT_LIBRARY)
    parser.add_argument('--development', type=Path, default=DEFAULT_DEVELOPMENT)
    parser.add_argument('--spec', type=Path)
    parser.add_argument('--output', type=Path, default=Path('/mnt/hdd/hj_ws_results/library_reserved_20261130'))
    parser.add_argument('--smoke', action='store_true')
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--detach', action='store_true')
    parser.add_argument('--worker', type=Path)
    parser.add_argument('--orchestrate', type=Path)
    parser.add_argument('--job')
    args = parser.parse_args(argv)
    if (args.worker and args.orchestrate) or (args.smoke and args.spec):
        parser.error('Choose one role and one configuration source')
    if (args.worker or args.orchestrate or args.detach) and not args.execute:
        parser.error('Execution/detach requires --execute')
    if args.worker:
        worker(args.worker.resolve(), args.job)
        return
    if args.orchestrate:
        orchestrate(args.orchestrate.resolve())
        return
    spec = smoke_spec() if args.smoke else json.loads(args.spec.read_text()) if args.spec else default_spec()
    verify_development(args.development.resolve())
    if not args.execute:
        print(json.dumps(plan(spec, args.library.resolve()), indent=2))
        return
    budget.execute(spec, args.library.resolve(), args.output, args.detach, plan_fn=plan,
        entrypoint=Path(__file__).name,
        snapshot_files=('LIBRARY_RESERVED_PROTOCOL.md', 'configs/library_mechanism_20261127.json',
                        'configs/library_reserved_20261130.json', 'tests/test_library_reserved.py'))


if __name__ == '__main__':
    main()
