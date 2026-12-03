# Frozen Prospective Geometry Evaluation

## Material Passport

- Release date: 2026-11-30. Mode: run and post-completion validation.
- Development evidence: completed `library_mechanism_development_20261127`,
  16 cases / 2,760 online rows, finished 2026-11-29 08:07:19 KST.
- Frozen source library: `results/library_rsu_stress_20261123`, 24 sources.
- Runner/config: `library_reserved_study.py`, `configs/library_reserved_20261130.json`.
- Prospective performance: **TBD** until execution and finalization both complete.

## Question and Frozen Decisions

Does the library-informed hybrid retain its coverage advantage at Q=256 on the
eight geometries reserved before the development ablation?

The main method is nearest 3 sources, up to 12 saved layouts **per source
profile/K including the incumbent**, optical diversity shortlisting, explicit
geometry-union fill when the library pool is too small. Prefix selection is a
prespecified secondary efficiency variant, not a winner chosen after evaluation.

The primary contrast is the diverse library method minus geometry portfolio.
Secondary contrasts compare the same anchor to prefix, random compatible sources,
geometry union and random target poses. Random-source and random-pose controls
each use seeds 0/1/2. There are six named methods and ten arms per profile.
No source-count/alternative-count tuning grid is run on these reserved maps.

The development config, completion/report evidence, 72 source artifact hashes,
and 50 proposal/physics/solver Python file hashes are pinned. The new runner
refuses changed settings, source artifacts or core algorithms. The original
development runner still refuses reserved maps. This separate release allows
evaluation without weakening that guard or rewriting historical experiments.

## Geometry and Budget

| Track | Reserved geometry | K |
|---|---|---|
| A | T and cross, 140/200 m, widths 9/13 m | 2, 3, 4 |
| B | 200/280/360 m corridors, turns 22.5/37.5/67.5 degrees | 3, 4, 6 |
| B | 520 m corridor, width 13 m, turn 82.5 degrees | 6, 8 |

The full descriptors and original source/development/reserved split are in the
config. K bands are mapped from the development targets in the previously
declared descriptor order, before any target visibility is evaluated.
Mixed/dense static occlusion gives 16 cases. Base/cost/critical60/critical80
profiles give 184 case/profile/K conditions, **1,840 online trial rows and
184 full-domain reference rows**. Every arm queries exactly 256 distinct poses.

Sampling remains installation station step 4 m, heights 3/5 m, relative yaw
-45/-22.5/0/22.5/45 degrees, pitch -20/-10 degrees, and target heights 1/1.5/2 m.
A retains its existing 0.5 m road-target grid; B target station step is 1 m.
These are parametric 3D road scenes, not imported real road networks.

## Unchanged Optimization

Maximize union coverage subject to at-most-K, existing forbidden positions,
one sensor per XY pole, minimum separation 4 m, optional synthetic installation
cost limit 1.25K and critical-coverage floor 60% or 80%. Required overlap is zero;
overlap is measured, not enforced. The cost model and service anchors are proxies,
not engineering quotations or power/backhaul guarantees.

Online physical MILP: 300 s/K; full-domain reference: 1,800 s/K;
optical portfolio: 15 s/K. One thread, 24 GB solver soft memory. Existing
bound-based <=1% gap plus elapsed/stagnation rule remains unchanged. A flat
coverage curve alone is not an optimality certificate. No online deployment
enters the full-domain reference warm start.

Source library creation, MAPPO/RL, object detection, additional constraints,
source expansion and parameter search are not part of this release.

## Information Boundary and Validation

All query plans are written before physical target queries. Every arm has a
fresh LOS provider. Reference visibility/optimization starts only after online
arms are complete. During each case, queried masks are compared with the full
archive and selected poses receive fresh direct raycasting and constraint checks.

After all cases finish, the supervisor automatically:

1. Checks all expected conditions/seeds and exact Q; creates paired contrasts.
2. Replays geometry/cost construction and matches saved candidate arrays.
3. Independently recomputes deployment metrics, spacing/pole/cost/critical
   feasibility, bound/gap flags, frontier monotonicity and quality-time traces.
4. Matches every queried packed mask against the full archive and checks raw
   case CSVs against the combined CSV and original result JSONs.
5. Produces per-method/per-map tables, feasibility counts, reference certificate
   counts and a report. Saves input/output hashes and a finalization marker.

This postprocessor reads saved arrays; it does not rerun physical raycasting
or the solver. Geometry replay uses the same frozen implementation, not an
independent physical simulator. Audit failures mark the run failed and preserve
raw files; there is no automatic retry or target-dependent repair.

## Analysis Rules

- Seed means first, then equal geometry means. K/profile/scene/seed rows are not
  independent road samples. No significance test or population claim is planned.
- Main method table uses conditions feasible for every method/all requested
  seeds. Pairwise contrasts use their own common feasible denominator. Report
  feasibility/unknown counts separately; never replace missing results with zero.
- Report coverage, critical coverage, overlap, costs and bound-derived loss
  intervals. Inexact references do not establish a single true optimum/regret.
- All-K timing is counted once per case/profile/seed, not once per repeated K.
  Timings include all runs, not only the common-feasible quality subset.
- Report library/geometry-fill fractions and actual rays. Fixed pose count does
  not equate rays, XYZ sites, FLOPs or wall time.
- Shared server, fixed method order and HDD mean no controlled speedup claim.
  Offline library cost amortization and repeated timing are future work.
- This is a local prospective geometry split, not an external benchmark or
  unseen-topology test. B occluder station placement is deterministic; a new
  descriptor seed alone does not constitute an independent blocker replicate.
- Once these results are examined, subsequent tuning makes these maps
  development data. Do not repeatedly tune and call the same set held out.

## Commands and Completion

```bash
# Geometry-only plan; no output, physical raycasting or optimization.
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python library_reserved_study.py \
  --spec configs/library_reserved_20261130.json

# Functional check on OLD DEVELOPMENT maps only. Use a new root for a repeat.
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 CUDA_VISIBLE_DEVICES='' \
  .venv/bin/python -u library_reserved_study.py --smoke \
  --output /mnt/hdd/hj_ws_results/library_reserved_smoke_20261130 --execute

# One launch covers evaluation, reference, validation and final report.
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 CUDA_VISIBLE_DEVICES='' \
  .venv/bin/python -u library_reserved_study.py \
  --spec configs/library_reserved_20261130.json \
  --library results/library_rsu_stress_20261123 \
  --development /mnt/hdd/hj_ws_results/library_mechanism_development_20261127 \
  --output /mnt/hdd/hj_ws_results/library_reserved_20261130 --execute --detach

tail -n 20 -f /mnt/hdd/hj_ws_results/library_reserved_20261130/launcher.log
jq '{status, completed, total: (.jobs|length), error, finalization_error}' \
  /mnt/hdd/hj_ws_results/library_reserved_20261130/manifest.json
cat /mnt/hdd/hj_ws_results/library_reserved_20261130/finalization.json
```

Both `manifest.json` and `finalization.json` must say `complete`. All 16 cases
finishing alone does not mean the final audit/report passed. Existing roots are
refused. Two workers and the existing RAM/disk/RSS/time guards remain active.
Safety caps are not runtime forecasts or a requirement to run for that duration.
No live performance analysis is needed; the supervisor checks process/resource
health and writes progress. Expected outputs include `comparison.csv`,
`paired_effects.csv`, `ablation_summary.csv`, `method_summary.csv`, `map_summary.csv`,
`validation_summary.json`, `EVALUATION_REPORT.md`, `finalization.json`.
Large result files are ignored and do not accompany a repository clone.

## Prelaunch Verification (2026-11-30)

- 49 tests passed: new reserved guards/report tests (9), existing mechanism
  tests (10), budget runner/independent audit tests (23), pipeline tests (7).
- Python syntax checks, the reserved geometry-only plan and the three legacy
  MILP/GREEDY/MAPPO dry-runs passed. No reserved visibility was queried.
- Development-only smoke at `library_reserved_smoke_20261130`: 2/2 cases,
  48 online rows, eight references, complete finalization, 36.03 s optimization
  launcher time. The saved-array audit checked 56 feasible deployments and
  768 queried masks. Functional correctness only, not performance evidence.
- A final current-code read-only recheck passed after stabilizing the audit's
  zero-count fields. The smoke snapshot is preserved; it is not rewritten.

## Formal Launch Record

Started 2026-11-30 16:54:16 KST at
`/mnt/hdd/hj_ws_results/library_reserved_20261130/` using the formal command
above. Supervisor PID 2787568 and two workers were alive at the initial status
check. Manifest status was `running`, 0/16 complete; finalization was `pending`.
This records launch, not completion or performance. No live metric logs were
analyzed. The frozen run snapshot predates this subsequent launch note; neither
the snapshot nor any historical result was edited.

## Completion And Audit (2026-12-02)

Both completion markers are complete. All 16 cases, 1,840 online rows and 184
references finished by 2026-12-01 14:40:21 KST. The primary paired result is
+4.498 pp over geometry portfolio on 181 common-feasible conditions. See the
[full audit](docs/research/RESERVED_AUDIT_20261202.md) for equations, denominators,
environment, all controls and limitations rather than treating this as a global
near-optimality or speedup certificate.

A fresh audit replayed 46,400 target masks, 640 shortlists and all stored feasible
deployments without mismatch. Three coordinate helpers were missing from the
cross-run algorithm lock; the current runner additionally pins them. The actual
development/evaluation snapshots had all 101 common Python files identical, so
this guard hardening does not revise any saved performance. Original snapshots,
the fixed config and raw results remain unchanged.
