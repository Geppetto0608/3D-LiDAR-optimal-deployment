# TR-C Cost Replay Repair and Restart

Date: December 2, 2026, Asia/Seoul. This is a correctness and execution record,
not a new performance comparison.

## Status

The repair and failed-condition replay passed. Preflight: 70 regression tests,
syntax checks and four dry-runs passed. The separate 40-job smoke and automatic
post-run audit passed. The fresh 7,360-job campaign started at **12:01:20 KST**.
Launch verification found status `running`, 1/7,360 complete, `job_00001` active,
supervisor PID `2842092` and a live child worker. This is a startup observation,
not a continually updated progress counter or a performance result.

## Confirmed Defect

The original campaign at
`/mnt/hdd/hj_ws_results/trc_factorial_development_20261202/` failed after 27 jobs.
The 28th job was `job_00027`: A/CROSS, 120 m, dense blockers, base profile,
K=4, repeat=1, geometry-union proposals and greedy/repair/exchange selection.

Replaying the unchanged frozen worker and identical proposal IDs reproduced
the error. All assessed fields matched except:

```text
stored installation_cost:   5.198938999999999
replayed installation_cost: 5.198939
replayed feasible:         true
```

The selector calculated costs in selection order but saved sorted IDs. Floating
point summation order therefore changed a metric checked by exact equality.
This was a false replay failure, not an installation-budget violation.
The reproduction is stored separately in
`/mnt/hdd/hj_ws_results/trc_failure_replay_20261202/diagnosis.json`.

## Scoped Changes

- `src/methods/rsu_coverage_greedy.py`: canonical sorted IDs before assessment,
  best/best-attempt/trace storage, cost tie-breaking and remaining-budget sums.
- `trc_comparison.py`: preserve mismatched fields and selection IDs in
  `validation_failure.json` before stopping. Exact replay and direct-raycast
  guards remain active; numerical tolerances and feasibility floors are unchanged.
- Three regression tests cover canonical assessment, exact fractional-cost
  replay for both greedy methods, and fail-closed diagnostic persistence.

An initially broader change to the shared assessor triggered the historical
reserved-protocol source-hash guard. That change was withdrawn before restart.
The final `src/methods/rsu_coverage_milp.py` is byte-identical to the original
frozen solver; no historical hash guard or expected hash was relaxed.

## Verification

- Final failed-condition replay: same configuration and proposal IDs; direct
  raycast and strict feasibility replay passed. Evidence:
  `/mnt/hdd/hj_ws_results/trc_failure_fixed_final_20261202/repair_validation.json`.
- 70 tests passed, no skips/failures/errors: TR-C, historical reserved protocol,
  budget study, constrained coverage and common pipeline. Evidence:
  `/mnt/hdd/hj_ws_results/trc_failure_fixed_20261202/regression_final_summary.json`.
  The preceding failed development check remains in `regression_summary.json`;
  its failure is not overwritten or presented as a passing check.
- Syntax parsed for the three changed files. Formal plan and existing
  GREEDY/MILP/MAPPO dry-runs passed; logs are in the same diagnostic folder.
- Smoke root: `/mnt/hdd/hj_ws_results/trc_restart_smoke_20261202/`, using
  `--smoke --execute --validate-results`. Completed 40/40 jobs from
  **11:56:06 to 12:00:02 KST**; manifest/report `complete`, validation `passed`.
  The audit checked 39 feasible final deployments and 55 greedy-trace
  deployments. One unsuccessful selection remains a non-feasible outcome,
  not a missing file, zero-coverage imputation or execution failure.

Diagnostic reruns and smoke are execution tests, not benchmark samples. No
failed-condition or smoke result will be reused in the full campaign.

## Restart Protocol

New root: `/mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1/`.
Use exactly the original specification, source library and 7,360-job schedule:
7,176 online jobs and 184 independent references. Online soft allowance remains
60 s including preparation; reference solver allowance remains 1,800 s. One
CPU worker, one solver thread, unchanged constraints and candidate budgets.

The 27 completed original jobs and failure artifacts remain untouched. The new
run recomputes every job because canonicalized cost tie-breaking may change
selection outcomes. Do not combine the two runs or reuse original timing values.
This is a new frozen-code campaign, not optimizer-checkpoint continuation.

`restart_context.json` in the new root records the old manifest/result hashes,
zero result reuse, identical specification/job schedule/source-library hashes,
and the two changed runtime files. The restarted source snapshot matches the
verified smoke snapshot. Frozen-input verification passed for both roots; the
27 original results and original failed manifest are unchanged.

```bash
CUDA_VISIBLE_DEVICES='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 \
MKL_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 TMPDIR=/mnt/hdd/hj_ws_results \
  .venv/bin/python -u trc_comparison.py \
  --spec configs/trc_factorial_development_20261202.json \
  --library results/library_rsu_stress_20261123 \
  --output /mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1 \
  --execute --detach --validate-results
```

The command above is the executed launch, not an instruction to overwrite the
now-existing root. For another run choose a new output path.

```bash
tail -n 20 -f /mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1/launcher.log
jq '{status, done:(.completed|length), total:.plan.jobs, current_job, error}' \
  /mnt/hdd/hj_ws_results/trc_factorial_development_20261202_r1/manifest.json
```

No intermediate performance-log analysis or parameter adjustment is planned.
Final completion requires manifest/report `complete` and validation `passed`.
CARLA remains installed only; it is not part of this run.
