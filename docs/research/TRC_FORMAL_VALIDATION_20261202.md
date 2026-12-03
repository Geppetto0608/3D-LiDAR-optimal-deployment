# Formal Development Comparison and Validation

**Later status:** this original run failed at 11:07:09 KST after 27/7,360 jobs.
It is preserved, not resumed or relabelled. The cost-order defect was reproduced
and repaired; the [restart record](TRC_RESTART_20261202.md) describes the separate
run and its validation. The launch and preflight evidence below refer to the
original run only.

## Material Passport

- Date: 2026-12-02, Asia/Seoul. Mode: experiment execution and reproducibility audit.
- Started: **10:20:03 KST** (01:20:03 UTC). Launch-confirmed state: **running**.
  Live status comes from the manifest, not this static launch record.
- Root: `/mnt/hdd/hj_ws_results/trc_factorial_development_20261202/`.
- Supervisor PID at launch: `2681028`, also recorded in `launch.json`.
- Purpose: separate proposal and selector effects, compare source-free baselines,
  and account for quality-time and source reuse cost under a fixed protocol.
- Inputs: existing 24-source library and previously observed synthetic development
  geometries. No new source solve, policy training or untouched evaluation set.
- Yeongjong Haneul City is the intended real-road case, but actual surveyed inputs
  and library-to-road correspondence remain pending. This run is not that case.
- Results: **pending**. Launch, unit tests and smoke completion are not evidence
  of method superiority, universal near-optimality or publication readiness.

## Frozen Experiment

The specification is [trc_factorial_development_20261202.json](../../configs/trc_factorial_development_20261202.json).
Algorithm and timing definitions are in the [comparison protocol](TRC_COMPARISON_PROTOCOL.md).

| Item | Setting |
|---|---|
| Work | 7,360 jobs: 7,176 online and 184 independent references |
| A geometries | T/cross, 120/180 m square, widths 10/14 m, shifted junctions |
| B geometries | Lengths 160/240/320/480 m; turns 15/30/60/75 degrees; 2/3/4/6 modules |
| Scenes | Mixed and dense static blockers |
| Profiles | Base, cost, cost + critical coverage 60%, cost + critical coverage 80% |
| K | A: 2/3/4; B: 3/4/6, except 480 m: 6/8 |
| Proposals | Library hybrid, geometry union, random; Q=256 each |
| Library retrieval | Existing nearest 3 sources, up to 12 diverse stored alternatives |
| Paired selectors | Same greedy/requirement-repair/exchange and MILP |
| Source-free baselines | Full-domain plain greedy, repair/exchange and online MILP |
| Repetition | Three timing repeats; random seeds 0/1/2; shuffled job order seed 912 |
| Targets | A XY 0.5 m; B station/lateral 1 m; Z=1/1.5/2 m |
| Installation grid | 4 m sampling, Z=3/5 m, five yaw and two pitch options |
| LiDAR model | Range 30 m, horizontal FOV 360 degrees, vertical FOV 26.9 degrees |
| Constraints | Forbidden support, one sensor per XY pole, minimum spacing 4 m; profile-specific floors/cost |
| Cost cap | 1.25K synthetic units in cost-enabled profiles; not an infrastructure quote |
| Redundancy | Target minimum double-coverage ratio is zero; actual overlap is reported |
| Online time | Soft 60 seconds, including preparation; late outcomes retained but not backdated |
| Reference | 1,800-second solver allowance plus preparation; not an equal-time competitor |
| Checkpoints | 1/5/10/30/60 seconds; quality thresholds 50/70/90% |
| Execution | One fresh CPU worker at a time; one solver thread; Gurobi soft memory 24 GB |

The nominal allowance sum is **211.6 hours**. It is neither an ETA nor a campaign
hard limit: early termination can shorten it; preparation, import and validation
can add time. Repeated seeds/K/profiles are not independent road geometries.
The full-domain baseline means the declared finite grid, not the historical
0.5 m full-orientation candidate archive or continuous placement space.

The inherited `execution` section and `optimization.arm_seconds=300` remain
compatibility inputs in the reused schema. They are **not** this supervisor's
worker count, global deadline or online allowance. The active values are under
`comparison` and `manifest.effective_execution`: sequential worker 1, online 60 s,
reference solver 1,800 s, per-job hard timeout 7,200 s. In particular, no inherited
168-hour global limit or aggregate RSS monitor is enforced by this runner.
Free RAM >=12 GiB and disk >=4 GiB are checked before each job; these checks and
the solver soft limit do not guarantee prevention of system memory exhaustion.

## Launch and Status

Actual command, from `/home/robotserver/hj_ws_main`:

```bash
CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 TMPDIR=/mnt/hdd/hj_ws_results \
  .venv/bin/python -u trc_comparison.py \
  --spec configs/trc_factorial_development_20261202.json \
  --library results/library_rsu_stress_20261123 \
  --output /mnt/hdd/hj_ws_results/trc_factorial_development_20261202 \
  --execute --detach --validate-results
```

The root now exists and must not be reused for a second launch. The detached
supervisor uses copied source code, source-library artifacts and configuration;
hashes also cover jobs, library specification, hardware and source-cost inputs.
An exclusive lock rejects duplicate supervisors. There is no automatic retry,
parameter adjustment or implicit resume. Failed runs preserve completed files.

```bash
tail -n 20 -f /mnt/hdd/hj_ws_results/trc_factorial_development_20261202/launcher.log
jq '{status, done:(.completed|length), total:.plan.jobs, current_job, error}' \
  /mnt/hdd/hj_ws_results/trc_factorial_development_20261202/manifest.json
```

During execution, only progress/PID checks are needed; do not tune methods using
intermediate performance logs. Status proceeds through `running`, `reporting`,
`validating`, then `complete`. Any worker/report/audit error sets `failed`.
Final audit has a separate 24-hour hard timeout. Final completion requires:

1. `manifest.json`: `status=complete`.
2. `report.json`: `status=complete`.
3. `validation.json`: `status=passed`.

No final report while jobs are running is expected, not a failure. The final
audit log is `logs/validation.log`; per-job output is in `jobs/` and `logs/`.
Derived data: `comparison.csv`, `quality_time.csv`, `time_to_quality.csv` and
`amortization.json`. A manifest job count alone does not establish audit success.

## Post-Completion Audit

[trc_validation.py](../../trc_validation.py) runs after all planned jobs and
report generation, without optimization or policy training. It checks:

- Frozen source/input hashes, exact job schedule, missing/extra jobs and artifacts.
- Geometry/domain identity and deterministic replay of each unique proposal,
  including candidate ordering and pairing between selectors/repeats.
- Fresh direct raycasting of unique final and saved greedy-trace poses; exact
  comparison with final stored target arrays, density and pose arrays.
- Separate arithmetic for union/double/critical coverage, K, cost, unique poles,
  spacing and integer requirement ceilings, without calling the run's assessor.
- Chronological traces, bounds, soft overruns, preparation/selection accounting,
  complete CSV rows, causal checkpoints and unreached-quality slots.
- Matched-quality amortization arithmetic and historical source-time proxy;
  no break-even claim for missing quality or nonpositive time saving.
- Hashes before/after auditing to ensure source results and reports are unchanged.

Limits: shared geometry/optics are not independent physical ground truth. All
queried candidate masks are not archived for a complete mask replay. Intermediate
MILP incumbent pose IDs are not retained, so those trace entries receive numeric
and timing checks, not pose-by-pose raycasts. Solver certificates are checked for
consistency, not independently re-proved by solving again. No inferential
speedup test is implemented by the audit; shared-server timing and historical
source costs remain limitations. Constraint feasibility does not imply optimality.

## Preflight Evidence

**66 regression tests passed:** TR-C 23, reserved protocol 11, budget study 16,
constrained coverage 9 and common pipeline 7. Syntax checks, the formal dry-run
and existing MILP/GREEDY/MAPPO dry-runs passed.

`/mnt/hdd/hj_ws_results/trc_validation_smoke_20261202/` completed **40/40 jobs**
and its frozen post-run auditor on December 2, **10:13:09--10:17:05 KST**.
It retained 39 feasible results and one plain-greedy critical-floor miss,
checked 55 greedy-trace deployments, and produced 40 comparison rows,
108 checkpoint rows, 108 time-to-quality rows and 72 amortization slots.
After adding stricter CSV/time/amortization checks, the final auditor was also
run read-only against the completed smoke and passed. Its prior saved validation
file was not overwritten. The formal run snapshots the final auditor.

These reduced jobs validate execution and audit plumbing, not the statistical
hypotheses. Earlier smoke and historical performance experiments remain separate.
