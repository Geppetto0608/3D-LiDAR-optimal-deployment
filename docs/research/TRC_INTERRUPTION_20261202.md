# TR-C Development Campaign Interruption

Checked December 2, 2026. This is a failure diagnosis, not a performance report.

**Subsequent repair:** the original frozen worker was replayed with the same
condition and proposal IDs. Its only differing metric was installation cost:
`5.198938999999999` versus `5.198939`. The final scoped fix passes the actual
condition's direct raycast and strict feasibility replay. See the
[repair/restart record](TRC_RESTART_20261202.md) for verification and new-run status.
The sections below preserve the earlier inspection, before that reproduction.

## Confirmed State

- Root: `/mnt/hdd/hj_ws_results/trc_factorial_development_20261202/`.
- Manifest status: `failed`; finished at **11:07:09 KST**.
- Completed: **27 / 7,360** jobs. All 27 corresponding `result.json` files exist.
- Failed job: `job_00027`, the 28th scheduled job.
- Condition: A/CROSS, 120 m, dense occlusion, base profile, K=4, repeat=1,
  `geometry_union` proposals and `greedy_repair_swap` selection.
- Worker log: `logs/job_00027.log`; error: `Feasibility replay mismatch`.
- No supervisor/worker process remained at inspection. A user `tail` process
  remained; that is not an active experiment.
- Final `report.json`, `validation.json` and `comparison.csv` do not exist.
- No failed output was overwritten, no configuration changed and no campaign
  was resumed. CARLA was not started.

## Reproduced Numerical Defect

`src/methods/rsu_coverage_greedy.py:71` evaluates a selection in its current
order, but line 79 stores sorted candidate IDs with those original metrics.
`src/methods/rsu_coverage_milp.py:41` sums floating-point costs in input order.
The replay in `trc_comparison.py:232` requires exact dictionary equality.

A four-candidate synthetic check using the campaign's unchanged frozen code
reproduced the following in both `greedy` and `greedy_repair_swap`:

```text
costs = [0.1, 0.2, 0.3, 0.4]
disjoint target counts per candidate = [1, 2, 3, 4]
selected IDs returned = [0, 1, 2, 3]
stored installation_cost = 0.9999999999999999
replayed installation_cost = 1.0
all other metrics equal; replay feasible = true
```

This demonstrates a false replay failure caused by summation order. These
numbers belong to the synthetic diagnostic, **not** the failed original job.
The original worker stopped before saving its selected IDs and compared
metrics; its directory contains only `proposal.json`. Thus the observed
failure is confirmed, and this defect is a concrete explanation, but the
original job's field-level discrepancy has not been recovered/replayed.

Current and frozen copies of the greedy selector, assessor and comparison
runner have identical SHA-256 hashes. They were not modified by installation.

## Next Repair Gate

Canonicalize selection order before metric/cost calculations and storage, add
permutation-invariance regression coverage, and record the mismatched fields
on failure. Do not simply remove the feasibility or direct-raycast guards.
Recheck the failed condition before starting a new, provenance-recorded run.
The current runner rejects implicit resume; the frozen failed run must remain
an unmodified record, not be silently patched and relabelled as successful.

The repair and restart have **not** been performed in this inspection.
