# Research Snapshot: 2026-12-03

This is the GitHub-readable index for the accumulated LiDAR placement research.
The root [README](../../README.md) retains the detailed chronological record.
The repository's existing [LICENSE](../../LICENSE) remains unchanged; publishing
this snapshot does not grant an open-source license.

## Read First

| Material | Purpose |
|---|---|
| [Cost replay repair and restart](TRC_RESTART_20261202.md) | Scoped fix, 70 tests and audited 40-job smoke passed; fresh 7,360-job campaign launched at 12:01:20 KST |
| [Formal development campaign](TRC_FORMAL_VALIDATION_20261202.md) | 7,360 jobs launched December 2; frozen configuration, automatic audit and completion criteria; results pending |
| [New TR-C comparison protocol](TRC_COMPARISON_PROTOCOL.md) | Proposal-by-selector comparison, full-domain baselines, matched quality-time and Yeongjong data requirements; formal results pending |
| [Yeongjong public-map case](../../data/public/yeongjong_20261202/README.md) | Four junctions, two sensors, 32 decisions; includes map sources, replay commands and a school approach figure |
| [Latest reserved evaluation audit](RESERVED_AUDIT_20261202.md) | Completed held-out geometry results, environment, equations, leakage checks and limitations |
| [Research status](../../RESEARCH_STATUS_20261127.md) | Environment, equations, A/B methods, results and TR-C evidence gaps |
| [Low-K protocol](../../LIBRARY_LOWK_COST_PROTOCOL.md) | Completed fixed-library cost/critical-coverage experiment |
| [Source/occlusion protocol](../../LIBRARY_RSU_STRESS_PROTOCOL.md) | 24-source library, static blockers, overlap constraints |
| [Mechanism protocol](../../LIBRARY_MECHANISM_PROTOCOL.md) | Completed fixed-Q source/layout development ablation |
| [Reserved protocol](../../LIBRARY_RESERVED_PROTOCOL.md) | Frozen prospective geometry evaluation, completed December 1 |
| [Research plan](../../TITS_RESEARCH_PLAN.md) | Historical T-ITS filename, current TR-C direction and unresolved work |
| [Storage contract](../../LIBRARY_STORAGE_PROTOCOL.md) | K-dependent feasible layouts, bounds and alternatives; historical first contract |

## Current Status

- **December 3, 11:25 KST:** the restarted factorial campaign had completed
  **3,881 of 7,360 jobs (52.73%)**. Both workers were alive, with no error recorded.
  The first 257 jobs ran sequentially, job 00257 spanned the handoff, and subsequent jobs
  use two sockets with one solver thread per job. Keep these timing groups separate.
  This timestamp is not a live dashboard; no interim outcomes are reported.

- New factorial/timing code and a surveyed-road package validator/baseline sweep
  are implemented. A separate public-map pilot adapted Track A to Yeongjong road
  centrelines and lamp proxies. Surveyed mounting eligibility and field visibility are still pending.
  The first 7,360-job comparison failed after 27 jobs on December 2. The cost-order
  replay defect is repaired. A separate full restart began at 12:01:20 KST with
  identical configuration and no result reuse. Results are pending; this is not
  an untouched-test or field study.
- Restart preflight passed 70 regression tests and a separate 40-job smoke with
  automatic final audit. The original preflight had 66 tests. The full campaign requires both completion markers
  and `validation.json` status `passed`; no intermediate performance analysis.
- Updated-code smoke completed 40/40 jobs: 39 feasible deployments validated and
  one plain-greedy critical-floor miss retained. Related regression tests: 57
  passed. See the new protocol for exact reduced settings and reproduction.
- A stores whole-topology layouts; B reuses corridor/component layouts. Both
  transfer candidates to a new geometry and perform joint constrained selection.
- The 24-source occlusion study and 16-case low-K cost study completed. Source
  entries are feasible solutions with explicit certificates, not all exact optima.
- Latest low-K audit: 1,288 online rows, 1,274 feasible and 14 infeasible; 184
  reference rows, 182 feasible and two infeasible. The two infeasible conditions
  have independent finite-domain critical-coverage upper-bound checks.
- Fresh target raycasting checked 40,840 masks; stored source archives and
  transfer/shortlist/constraint calculations were also checked. This validates
  consistency with the implemented model, not physical LiDAR detection accuracy.
- The 2,760-row fixed-Q development ablation completed November 29. A separate
  frozen 1,840-row evaluation on eight reserved geometries completed December 1.
  Its primary paired contrast is +4.498 pp over geometry portfolio (181 feasible
  pairs), distinct from the all-method common-feasible 177-condition table.
- December 2 audit: all 46,400 target candidate masks reraycast without mismatch;
  640 shortlists replayed; source arrays, constraints, certificates and summaries
  checked. One cross-run dependency-hash omission was fixed in the current guard;
  all 101 common Python files in the actual frozen runs were already identical.
  Known footprint-excluded support, weak reference bounds, hybrid fill and timing
  limitations are detailed in the latest audit. This is not unseen-topology or
  unknown-obstacle deployment. Raw artifacts remain on the ignored HDD path.
- There is no claim of real-road generalization, continuous/global optimality,
  controlled speedup, certified minimum city-wide sensor count or RL necessity.

## Versioned Results (Earlier Low-K Study)

The small CSVs below are byte-identical copies from the completed audit. Their
hashes, row counts and source audit hash are in
[provenance.json](lowk_cost_20261124/provenance.json). The selected
[validation excerpt](lowk_cost_20261124/validation_excerpt.json) omits machine
paths and the large raw-input inventory. No experiment or audit is rerun by export.

| Table | Interpretation |
|---|---|
| [Method means](lowk_cost_20261124/method_summary.csv) | 182 common-feasible conditions; random seeds averaged within each condition |
| [Timing](lowk_cost_20261124/timing_summary.csv) | All 64 whole-frontier conditions, each counted once; not standalone-K latency |
| [Paired differences](lowk_cost_20261124/paired_summary.csv) | Library-diverse minus comparator, in coverage percentage points |
| [Map-balanced means](lowk_cost_20261124/map_balanced_summary.csv) | Equal geometry weighting, distinct from equal condition weighting |
| [Per-geometry differences](lowk_cost_20261124/paired_by_geometry.csv) | Geometry-level comparison, not independent K/seed samples |
| [Feasibility](lowk_cost_20261124/feasibility.csv) | Infeasible rows retained rather than converted to zero coverage |
| [Reference certificates](lowk_cost_20261124/references.csv) | All 184 bounds/gaps/statuses; gaps are ratios, not percentage points |
| [Infeasibility checks](lowk_cost_20261124/infeasibility_proofs.csv) | Use global_critical_upper_count, not the conditional one-group bound alone |
| [Case validation](lowk_cost_20261124/case_validation.csv) | 16 cases, direct ray counts and mask checksums |

Library-diverse mean coverage is 78.954%, versus geometry-portfolio 75.671%
(+3.283 percentage points). This is descriptive evidence on reused development
geometries, not uniform superiority. Of 182 feasible full-domain references,
109 have exact objective certificates and 143 have gaps within 1% (including
the exact cases); 39 remain above 1%. An online solution exceeding a reference
incumbent does not exceed the optimum. Timing is shared-server, single-run data.

The raw source layouts, candidate masks, checkpoints, logs and 3D HTML remain
under ignored `results/`. A clone can read these published summaries but cannot
independently reraycast them without regenerating/obtaining the original arrays.
Links into `results/` elsewhere in the chronological README are local-artifact
links, not downloads hosted by this repository.

## Reproduction And Verification

Install [requirements.txt](../../requirements.txt) in a virtual environment.
Gurobi experiments require a separate valid license; no license keys are included.
For a fresh source library, follow the source/occlusion protocol, then the low-K
protocol. New output roots are required. Current source and historical frozen
experiment snapshots are different provenance objects.

```bash
# No solve, training or physical query; requires the completed local source library.
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python library_mechanism_study.py \
  --spec configs/library_mechanism_20261127.json

# Lightweight tests, including toy solves/raycast where dependencies are available.
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python tests/test_library_mechanism.py
.venv/bin/python tests/test_research_summary_export.py

# Read-only verification of published copies against the original local audit.
.venv/bin/python scripts/export_research_summary.py --check

# Re-export elsewhere; existing directories are refused. No optimization/raycast.
.venv/bin/python scripts/export_research_summary.py \
  --output results/research_summary_export_repeat --execute
```

The completed mechanism implementation was checked with 135 regression tests,
syntax checks, three legacy CLI dry-runs and the two-case smoke. Publication
adds an excerpt exporter and focused tests; verification does not mean every
historical large experiment has been rerun on the current checkout.
The [publication verification record](VERIFICATION_20261127.md) reports the wider
167-test check (166 passed, one explicitly opt-in parity test skipped) and the
exact command, summary-copy checks and publication scope.
