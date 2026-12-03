# TR-C comparison and infrastructure case protocol

Date: 2026-12-02. This is a development protocol, not a preregistration of
previous results or a claim of journal readiness. No detector or reinforcement
learning is introduced. User-confirmed case-study region: Yeongjong Haneul City,
Incheon. Exact corridors, data rights and surveyed installations remain TBD.

## Material Passport

- Inputs: existing 24-source library, existing development geometries and audited
  November 30 evaluation. The latter is now observed and cannot become an
  untouched test for subsequent tuning.
- Implementation: `trc_comparison.py`, `src/methods/rsu_coverage_greedy.py`,
  `trc_realroad.py`, `src/core/placement_decisions.py`.
- Outputs: raw results, causal quality-time traces, achieved-quality times,
  explicit failures, source-cost accounting and a manuscript working draft.
- Real-road result status: PENDING DATA. Input schema validation is not a survey,
  installation permit, geodetic verification or evidence of field accuracy.

## 1. Questions and factors

**RQ1:** Does the benefit of library-informed proposals persist with the same
non-MILP final selector? **RQ2:** Is it competitive with source-free full-domain
greedy, repair/exchange and MILP when visibility preparation is charged?
**RQ3:** Which feasible quality can be delivered by a fixed online deadline,
and when can a historical source-building cost be amortized? **RQ4:** What
regional coverage and sensor-count trade-offs arise on a real road case?

Factorial proposal arms: library hybrid, geometry union and random Q poses.
Selectors: greedy with requirement repair and one-exchange search; MILP.
Additional source-free arms: full-domain plain greedy, full-domain repaired
greedy/exchange, full-domain time-limited MILP. A separately timed full-domain
reference uses the longer reference budget; it never reads online deployments.

The historical geometry portfolio remains a strong existing comparator. It is
not re-labelled as plain greedy. Its time-limited optical MILP can produce
different proposals on repeated runs; it is not part of this new deterministic
proposal factorial. A later portfolio arm requires a frozen candidate replay
or deterministic optimization-work limit, with timing semantics disclosed.

For each proposal/repeat/seed, the two selectors must receive identical ordered
candidate IDs. Report generation rejects a mismatch. Physical masks are generated
afresh in each worker. All proposals are finalized without physical target-mask
or target-reference access. Geometry knows the declared obstacle footprints,
as in the prior study; this is not an unknown-obstacle model.

## 2. Baseline algorithms

Plain greedy starts empty and chooses the admissible pose with largest marginal
union gain. Ties use lower cost then candidate ID. It enforces at-most-K, cost,
one sensor per XY pole and minimum spacing throughout. It does not pretend to
guarantee coverage/redundancy lower bounds: an unmet floor produces
`no_feasible_found`, with a separate best-attempt record.

Greedy/repair/exchange first runs the same plain greedy. Additional deterministic
starts interleave singleton-coverage and critical-coverage rankings, deduplicate
them, then retain the configured number of seeds. Construction
and local search compare the tuple

```text
(-sum of outstanding target-count requirements,
 union covered count, -total cost, -sensor count).
```

Requirement deficits include critical single coverage, global double coverage
and critical double coverage, with the same integer ceilings as MILP. Candidate
addition, deletion and one exchange must preserve cost/spacing/pole constraints.
Once feasible, lexicographic improvement cannot sacrifice feasibility for union
coverage. Starts and exchanges share one soft selection deadline. These are
heuristics, not new approximation guarantees; no failure is an infeasibility proof.
The implementation uses the existing exact identical-column compression and
checks every retained incumbent with the original mask evaluator.

MILP retains the existing formulation, heuristic warm-start logic and bound
semantics. No baseline consumes the library unless explicitly named library.
Different selectors do not share selected deployments or warm starts. One K
is optimized per process, eliminating previous-K incumbent carry-over as a
hidden timing advantage. The source library may still contain multiple K.

## 3. Timing and quality

Default development execution: three timing repeats, random seeds 0/1/2,
shuffled job order with fixed order seed, sequential fresh CPU processes and
one solver thread. All processes have separate algorithmic visibility caches;
OS page caches and other server users are not controlled.

Online time starts before domain/mesh/cost construction and includes source
reading, transfer, ranking, queried visibility and final selection. Imports,
supervisor hash checking and final independent raycast verification are excluded
and not hidden: process wall time and verification time are separate fields.
The default online soft budget is 60 seconds. The selector receives only the
remaining time. Preparation is not preempted; late outcomes are kept but cannot
count at an earlier checkpoint. MILP compression/model construction can overrun
the remaining solver limit; `soft_limit_overrun_sec` records this.

Checkpoints default to 1/5/10/30/60 seconds. At time t report only feasible
incumbents observed at or before t. No feasible observation is NULL, not zero.
Fixed quality levels default to 50/70/90% solely as reporting thresholds, not
operational standards. Unreached thresholds remain unreached, not successes at
the time cap. Initial MILP warm-start availability is not separately timestamped;
the first observed feasible time is conservative. Do not interpolate unobserved
quality improvements backward from the final deployment.

The long reference has a separate 1,800-second solver limit plus preparation,
not the 60-second online budget. Its bound may certify finite-domain loss, but
it is not an equal-time competitor. The online full-MILP arm is the equal-budget
competitor. Q counts poses, not rays, unique XYZ sites or equal wall time.

Let U be a valid full-domain upper bound and L(t) a feasible online count. Report
`100 * (U-L(t))/N` as an upper bound on coverage loss in percentage points. A
small difference from a time-limited reference incumbent is not an optimality
certificate. Never infer convergence/near-optimality from a flat quality trace.

For matched achieved quality, the accounting scenarios use

```text
T_reuse(n) = T_source + n * t_reuse
T_baseline(n) = n * t_baseline
n_break_even = ceil(T_source / (t_baseline - t_reuse)), if denominator > 0.
```

Historical source-worker wall times are summed and explicitly labelled a cost
proxy; they are neither total parallel campaign elapsed time nor a controlled
same-machine prospective construction measurement. No break-even is reported
where either method misses the same quality or no positive saving exists.

## 4. Analysis safeguards

Keep every planned method/condition and distinguish feasible, proved infeasible,
heuristic no-feasible-found, preselection budget exhaustion and execution failure.
Execution errors stop the campaign; they are not merged into algorithm failure.
Report failure rates over all conditions before paired feasible-only quality.
Average random seeds within a condition and timing repeats within a method;
neither creates independent maps. Geometry is the statistical cluster. The current
eight geometry families do not justify treating every K/profile row as an
independent sample. New hypothesis tests, family-level bootstrap intervals and
minimum useful effect thresholds are TBD before a final untouched evaluation.

Two-factor effects must be computed on the same condition set: a proposal effect
with a fixed selector, a selector effect with fixed proposals, and their
difference-in-differences. Publish raw pair denominators and interaction effects,
not only the best method's average. The runner currently exports raw per-job and
per-checkpoint data; inferential analysis is not implemented by this document.

## 5. Yeongjong real-road input and decisions

The official IFEZ page identifies the
[Yeongjong Haneul City development area](https://www.ifez.go.kr/investment/region/plan/yeongjong.do?plan_se=B02001).
This establishes the case-study location, not data quality, access rights or
permission to install sensors. The existing `yeongjong_final.json` is metadata
for parametric scenarios, NOT an as-built road mesh.

Required package: a JSON manifest plus an NPZ with metric `vertices[V,3]`, integer
`triangles[F,3]`, approved `poses[M,5]`, `targets[N,3]`, boolean `critical[N]`,
integer `region_ids[N]` and nonnegative `costs[M]`. Poses use existing yaw/pitch
conventions, with no roll. The manifest schema is `trc_surveyed_road_v1` and needs:

```text
arrays, arrays_sha256, units="m", coordinate_frame="projected_local",
source_url, license, acquired_at, crs, height_provenance,
installation_approval_basis, target_sampling, cost_units,
sensor={name,h_fov_deg,v_fov_deg,max_range_m}.
```

All coordinate fields must use one declared projected local frame. Latitude/
longitude is not accepted as metric XYZ. Building heights with missing source
data must be declared assumptions and varied in sensitivity tests. Public-map
road centerlines alone do not establish sidewalk boundaries, mounting rights,
power supply or backhaul. Do not choose the case study after inspecting method
scores. Freeze corridor selection criteria, region labels, costs and data hashes.

`trc_realroad.py` currently provides input validation and source-free baseline
budget/critical-floor sweeps, regional coverage and certified sensor-count
brackets. It shares a visibility matrix across selectors and explicitly reports
selection-only plus shared preparation time. It is NOT the cold-runtime benchmark.
Actual library-to-surveyed-road branch matching/network decomposition remains
TBD. The parametric transfer API must not be silently applied to arbitrary roads.

For fixed total cost cap and critical requirements, increase K and record the
smallest feasible K achieving a service coverage. Only a smaller-K impossibility
certificate or valid upper bound below the service level provides a lower K
bound. Uncomputed K and failed heuristics cannot establish minimality. When
cost caps vary with K, the question changes; do not mix those sweeps.

## 6. Commands and outputs

Run from the repository root. Output paths must not exist.

```bash
# Read-only plan, then reduced functional campaign on observed development maps.
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python trc_comparison.py \
  --smoke --output /mnt/hdd/hj_ws_results/trc_factorial_smoke_NEW
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -u trc_comparison.py \
  --smoke --output /mnt/hdd/hj_ws_results/trc_factorial_smoke_NEW --execute

# Full development factorial: expensive; no untouched-test or field claim.
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -u trc_comparison.py \
  --spec configs/trc_factorial_development_20261202.json \
  --output /mnt/hdd/hj_ws_results/trc_factorial_development_NEW \
  --execute --detach --validate-results

# User-supplied surveyed package; no such dataset is fabricated by this command.
.venv/bin/python trc_realroad.py --input /path/to/yeongjong/manifest.json
.venv/bin/python trc_realroad.py --input /path/to/yeongjong/manifest.json \
  --output /mnt/hdd/hj_ws_results/trc_yeongjong_NEW --budgets 4 6 8 \
  --k-values 2 3 4 6 8 --critical-ratios 0 .6 .8 --execute
```

The default plan has 7,360 jobs (7,176 online and 184 references). The sum of
nominal limits is 211.6 hours, not a runtime forecast or hard campaign limit.
This full plan started on December 2 at 10:20:03 KST. See the
[frozen launch record](TRC_FORMAL_VALIDATION_20261202.md) for the actual root,
effective limits and post-run checks. Results remain pending.

Cost numbers in the example are placeholders, not Korean infrastructure price
estimates. Full campaign runtime is not guaranteed; job caps are safety ceilings.
The supervisor writes `manifest.json`, `source/`, source-library snapshots,
`hardware.json`, `offline_cost.json`, `jobs.json`, job logs and per-job results.
With `--validate-results`, completion requires the manifest AND `report.json`
to say `complete`, plus `validation.json` status `passed`. The supervisor fails
on an audit error instead of declaring the run complete.
`comparison.csv`, `quality_time.csv`, `time_to_quality.csv`, `amortization.json`
are derived outputs. Existing experiments and their frozen code are unchanged.

## 7. Completed functional verification

The subsequent formal-launch preflight passed 66 tests and a separate 40-job
smoke including the frozen post-completion auditor. Details and limitations
are in the launch record. The following earlier smoke record is retained,
not pooled as additional performance evidence.

Final updated-code smoke: `/mnt/hdd/hj_ws_results/trc_factorial_smoke_verified_20261202/`.
It completed 40/40 jobs on December 2, 09:48:45--09:52:34 KST. Exact command:

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 .venv/bin/python -u trc_comparison.py \
  --smoke --output /mnt/hdd/hj_ws_results/trc_factorial_smoke_verified_20261202 --execute
```

That output now exists: reproduction must use a fresh root. The frozen `source/`
identifies the actual code. Earlier preliminary smoke folders are not formal
performance trials and are not pooled with this run.

Scope: development A T-junction length 120 m and B corridor length 160 m, dense
scene, K=2, Q=32, base/critical60, one repeat/seed. Source library unchanged.
Targets use only Z=1.5 m; B target spacing is 2 m for this functional
test. The 36 online jobs use an 8-second soft budget and four references use a
3-second solver budget. These reduced settings are not the formal protocol.

- 39 feasible results passed independent deployment raycasting and constraints.
- One full-domain plain-greedy B/critical60 result was `no_feasible_found`
  because it missed critical coverage; this is not a physical infeasibility proof.
- Exact proposal pairing and four condition-level domain fingerprints passed.
- Final saved density/count/overlap/critical coverage checks passed. All 135
  frozen source/input files in the source inventory retained their hashes.
- Outputs contain 40 comparison rows, 108 checkpoint rows, 108 time-to-quality
  rows and 72 amortization comparison slots, including unreached-quality slots.
- Two online jobs exceeded the soft limit; maximum recorded time was 9.109 s.
  Later outcomes were not credited to the 8-second checkpoint.
- 57 tests passed: new TR-C 14, reserved protocol 11, budget study 16,
  constrained coverage 9 and common pipeline 7. Syntax and three existing
  MILP/GREEDY/MAPPO dry-runs passed.
- The real-road input/decision path was exercised on a small explicitly synthetic
  fixture: 12 selector runs and six count brackets. It is not field evidence.

The greedy multistart check specifically prevents critical-coverage seeds from
being discarded by truncating the union ranking first. Report regression checks
reject changed paired proposals, differing domains and contradictory reference
certificates. Existing locked algorithm hashes are unchanged; only the two new,
unimported-by-the-historical-run opt-in modules are excluded from that old guard.

## 8. Paper evidence gates

- Working manuscript: English LaTeX draft; not a submitted paper.
- Current completed evaluation: November 30 reserved experiment and December 2 audit.
- New factorial: 40-job functional execution/validation complete; formal results pending.
- Final timing study: repeated matched-boundary experiments still required.
- Yeongjong: [four-site public-map pilot](../../data/public/yeongjong_20261202/README.md)
  completed separately; site survey, equipment approval and field validation remain open.
- Literature matrix: initial verified metadata/abstracts only; full-text novelty review pending.
- Submission: not ready merely because the draft or test code exists.
