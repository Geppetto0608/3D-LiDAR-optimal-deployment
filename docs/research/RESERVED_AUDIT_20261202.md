# Reserved Evaluation Audit: 2026-12-02

## Material Passport

- Workflow: academic-research-suite / experiment-agent / validate.
- Verification status: VERIFIED for numerical replay and target-mask replay only.
- Experiment: `/mnt/hdd/hj_ws_results/library_reserved_20261130`.
- Audit: `/mnt/hdd/hj_ws_results/library_reserved_audit_20261202`.
- Scope: latest 16 cases, the 24-source library, development/evaluation separation,
  proposal generation, objective/constraints, certificates, timing and reporting.
- No large optimization or training was repeated. Original experiment files were
  unchanged. This is not a fresh audit of every historical experiment in README.
- Reusing the same geometry/Open3D model tests implementation consistency, not
  real-world sensing accuracy, independent solver correctness or field validity.

## Findings First

1. **P2, fixed: incomplete cross-run algorithm lock.**
   `library_reserved_study.verify_algorithms()` originally pinned three runners
   plus `src/**/*.py` (50 files), but omitted `prototype_segments.py`,
   `prototype_offline.py` and `prototype_transfer.py`, which affect coordinates.
   An edit to these helpers could have passed the development/evaluation lock.
   Directly comparing both frozen snapshots found **101 common Python files
   identical**, including all three helpers: no observed effect on this run.
   The current runner now additionally pins their historical hashes; a regression
   test independently mutates each digest. The frozen experiment was not changed.

2. **Information-contract limitation: footprint-aware, not unknown-occluder deployment.**
   `src/roadside/rsu_stress.py:102` excludes the footprints of ALL generated boxes
   from both candidate and target support before proposal generation. Mixed
   scenes activate only half the boxes but retain the same support as dense.
   The mixed scenes therefore omit **138 to 564 target samples per map belonging
   only to inactive box footprints**. Every method has the same information and
   denominator. This is a disclosed fixed-support design, not evidence of target
   solution leakage, but it cannot support a claim that no obstacle-related
   information is available before queries. Changing this contract requires a
   new experiment, not editing the saved denominator.

3. **Certification limitation: full reference does not mean globally near-optimal.**
   Of 182 feasible references, 120 are exact within numerical tolerance and 164
   have gap <= 1% including those exact cases. **18 remain above 1%; the largest
   gap is 151.757%.** In particular cross-200/dense/K2 cost profiles have a weak
   bound despite a feasible deployment. A small incumbent-relative loss is not
   proof of a small optimum-relative loss. The reference is exhaustive only over
   this experiment's coarse candidate grid, not the October 0.5m/full-orientation
   archive or a continuous mounting domain.

4. **Interpretation limitations, not detected numerical errors.**
   A uses 110 to 117 geometry-fill candidates out of Q=256; it is a library-informed
   hybrid. The latest target profiles have **zero minimum overlap constraints**;
   measured overlap is not a mandated handoff ratio. Cost is a synthetic cap,
   not a minimized objective, routed cable length or a verified service network.
   Runtime uses shared hardware, fixed arm order and no repeated cold measurement.
   The B road is a single straight/arc/straight corridor, not an arbitrary road graph.

5. **Documentation and local environment.**
   README and the research index still described the completed evaluation as
   pending; these are updated. One initial regression failed its disk-space guard
   because `/tmp` had only about 1.5 GiB available. Using an HDD temporary directory
   resolved it without changing test expectations or experiment results.

No objective/constraint mismatch, missing planned trial, mask mismatch, or
observed use of target reference solutions in source retrieval was found in the
audited scope. This is a bounded verification statement, not a universal absence
of bugs or proof that no unrecorded external experiment ever took place.

## Checks Executed

| Check | Result |
|---|---:|
| Feasible final deployments, online + reference | 1,994 checked |
| Missing solutions retained, not replaced by zero | 30 checked |
| Queried mask rows versus full archive | 163,840 equal |
| Source archives and canonical-coordinate replay | 24 passed |
| Source feasible alternatives independently assessed | 2,748 passed |
| Source selection/transfer replays | 80 passed |
| Final shortlist replays | 640 passed |
| Stored optical surrogate alternatives assessed | 1,004 passed |
| Fresh direct raycast of ALL target candidate masks | 46,400 equal |
| Rays submitted in that fresh audit | 159,382,950 |
| Dense visibility subset of mixed visibility | 8/8 maps |
| Independent method-summary / paired-row recomputation | 6 / 920 passed |
| Hashed inputs unchanged before/after audit | 3,910 files |
| Audit elapsed time, not a deployment benchmark | 265.72 s |

The fresh direct path casts rays after FOV filtering, separately from the run's
XYZ-memoized LOS path. Both reuse the frozen optics and mesh model. The source
archives were assessed from stored masks, not reraycast in this audit.
Source library: 240 feasible profile/K records; 181 exact, 229 gap <= 1%, maximum
gap 40.107%. Saved library layouts are not all certified optimal answers.

Regression: **119 distinct tests passed** across the selected suites (118 in the
full HDD-temporary run, followed by 13 passing focused tests after the new hash
guard, with one new test). The new independent enumeration test covers 45 small
MILPs combining cost, critical coverage, overlap, pole occupancy and spacing.
The full experiment's infeasibility statuses and bounds were consistency-checked;
they were not independently proved by enumerating the large candidate spaces.

## Separation And Access

- Exact source/development/reserved geometry descriptors and seeds are disjoint.
  Renaming a map or changing only a seed/module count does not create a new road
  for the split check. B blocker positions nevertheless follow deterministic
  station rules, so seed separation alone is not occluder diversity.
- The eight evaluation descriptors were reserved in the development protocol.
  Source count 3, alternatives 12 and Q=256 were fixed before this evaluation.
  All common Python files in the two actual frozen snapshots were also compared.
- Source retrieval uses topology compatibility and geometry distances only.
  A uses width/size differences; B uses width, length per module and turn angle.
  It is a heuristic, not a learned retrieval model or a target-performance oracle.
- Only source canonical poses/layouts enter transfer. Source visibility masks do
  not become target masks. All selected target poses are physically queried anew.
- All online plans are saved before physical queries. All online results finish
  before full-domain target references are built. Reference solves do not use
  online deployments as warm starts.
- Proposal replays block query/solver entry points. Optical portfolio shortlists
  are reconstructed from their stored, checked FOV/range-only solutions; the
  time-limited surrogate solves are not repeated. No scene-dependent shortlist
  variation was observed in this run.
- Since these results have now been inspected, subsequent tuning on these maps
  must not be presented as another untouched evaluation.

## Experiment Environment

| Item | Actual setting |
|---|---|
| Source library | 24 synthetic maps, union K1..8 and redundancy K4/K8 |
| A targets | T/cross, 140x140 and 200x200 m, widths 9/13 m, shifted junction |
| B targets | 200/280/360/520 m, widths 9/13 m, turns 22.5/37.5/67.5/82.5 deg |
| B decomposition | 3/4/5/7 declared equal station intervals; one physical bend |
| Scenes | mixed/dense static opaque box surrogates; no moving traffic |
| LiDAR | 30 m range, 360 deg horizontal, 26.9 deg vertical, roll absent |
| Candidate XY | A: first eligible 0.5m cell per 4m bin; B: 4m station spacing |
| Candidate Z / relative yaw / pitch | 3,5 m / -45,-22.5,0,22.5,45 deg / -20,-10 deg |
| Target sampling | A: 0.5m road cells; B: 1m station/lateral sampling; Z=1,1.5,2 m |
| A K | 2,3,4 |
| B K | 3,4,6 for 200/280/360m; 6,8 for 520m |
| Profiles | base; cost; cost+critical60%; cost+critical80% |
| Shared installation constraints | forbidden segments/footprints, one sensor per XY pole, >=4m separation |
| Target overlap floors | global=0, critical=0; overlap still reported |
| Query budget | exactly 256 distinct poses per arm, not equal rays or seconds |
| Source selection | nearest compatible 3; up to 12 layouts per source profile/K including incumbent |
| Seeds | 0,1,2 for random-source and random-pose controls only |
| MILP budgets | queried pool 300 s/K; reference 1,800 s/K; optical portfolio 15 s/K |
| Stopping | exact termination, time limit, or gap<=1% AND minimum elapsed AND stagnation |
| Gap stopping times | min 300s clipped to role limit; stagnation 120s; stagnation alone never certifies |
| CPU / execution | Xeon Gold 6128 3.40GHz, 24 logical CPUs, two case workers, solver 1 thread |
| Memory | 110.33 GiB available at launch; 24GB solver soft limit; worker peak RSS 1.70..9.17 GiB |
| Software | Python 3.12.3, NumPy 2.4.3, SciPy 1.17.1, Open3D 0.19.0, Gurobi 13.0.1 |
| Timing | 2026-11-30 16:54:16 to 12-01 14:40:21 KST, about 21h46m05s |

No MAPPO, detector, policy transfer, backhaul capacity, failure robustness or
multi-scene robust optimization was executed in this evaluation. Coverage is an
unweighted fraction of discrete 3D samples, not detection accuracy or a continuous
area measure; B's station grid is not an area-weighted curved-road quadrature.

## Checked Mathematics

For candidate i, target j, visibility a_ij, selection x_i in {0,1}:

```text
d_j = sum_i a_ij x_i
y_j = 1[d_j >= 1]
z_j = 1[d_j >= 2]
maximize F(x) = sum_j y_j
coverage_pct = 100 F(x) / N
overlap_pct = 100 sum_j z_j / N
overlap_of_covered_pct = 100 sum_j z_j / F(x)  (undefined if F=0)

sum_i x_i <= K
sum_i c_i x_i <= 1.25 K                     (cost profiles only)
sum_{j in critical} y_j >= ceil(gamma Ncrit) (gamma=0, .6 or .8)
sum_{i at same pole} x_i <= 1
x_i + x_l <= 1 when poles are closer than 4m

y_j <= d_j <= K y_j
2 z_j <= d_j <= 1 + (K-1) z_j                (only needed for positive overlap floors)
```

The actual solver compresses targets with identical candidate-visibility columns
AND the same critical flag; each compressed target gets its original count as a
weight. This preserves the objective and regional constraints exactly.

Synthetic costs use nearest geometric service anchors, not routed connections:

```text
c_i = round(1 + .10 max(height_i - 3, 0) + .008 nearest_hub_XY_distance_i, 6)
```

A desired hubs are at 15%/85% of map length on the junction horizontal line;
B desired hubs occur every 160m plus the endpoint. Hubs are projected to eligible
sites. No capacity, maximum connection distance or fault-tolerant network is implied.

A transfer preserves branch/side and fractional station u, then projects to the
allowed target grid. B maps source station s into each declared target interval:

```text
A: u = (s - source_lo)/(source_hi-source_lo)
   target_s = target_lo + u*(target_hi-target_lo)
B: target_s = module_lo + (s/source_length)*(module_hi-module_lo)
```

Source layouts provide candidates, not an asserted target optimum. Target union
coverage and constraints are jointly optimized after querying those candidates.

For reference feasible objective L, upper bound U and online objective f:

```text
relative_gap = (U-L)/L
true optimum-relative coverage loss lies in
[max(0,L-f), U-f] * 100/N
```

The lower end can be zero even if the optimum is unknown. `queried_pool_gap=0`
only certifies the 256-pose problem. All null/infeasible/unknown values remain
distinct from zero loss or zero coverage.

## Results

Quality: all methods/all seeds common-feasible **177 conditions**, seed means
first and then eight equal geometry means. Time: all case/profile executions,
including failures, seed means first; an entire K frontier counted once. The
quality/time columns therefore have different inclusion sets.

| Method | Coverage % | Critical % | Overlap % | Recorded all-K seconds |
|---|---:|---:|---:|---:|
| Library nearest-3 / 12 diverse | 74.343 | 85.963 | 3.791 | 91.09 |
| Library nearest-3 / 12 prefix | 74.185 | 85.502 | 3.975 | 73.84 |
| Library random-3 / 12 diverse | 74.271 | 86.450 | 3.830 | 97.11 |
| Geometry portfolio | 69.954 | 82.179 | 3.585 | 98.38 |
| Geometry union | 67.633 | 81.023 | 2.810 | 53.75 |
| Random target poses | 72.519 | 84.516 | 3.850 | 108.83 |

The preregistered-in-code primary contrast has its own **181 paired-feasible
conditions**: library minus portfolio **+4.498 pp**, 172 wins / 6 ties / 3 losses.
All eight geometry-level means are positive. This denominator differs from the
177-condition table; subtracting its two coverage cells does not reproduce the
primary contrast. The pre-evaluation protocol is not an external preregistration.

- Nearest versus random source: +0.074 pp on 182 pairs. The retrieval heuristic
  adds little on average here; this does not erase the benefit of reusing layouts.
- Diverse versus prefix: +0.167 pp on 182 pairs, at higher recorded time. There
  are 96 conditions with identical query sets, so this is not 184 independent
  tests of different proposals.
- Library versus geometry union: +6.710 pp on 177 pairs; versus random poses:
  +1.849 pp on 180 pairs. These are descriptive, comparator-specific estimates.
- Online outcomes: 1,812 feasible / 27 infeasible / 1 no-feasible-found.
  Reference outcomes: 182 feasible / 2 infeasible. The two full-domain infeasible
  cases are B360/K3/critical80 in mixed and dense scenes. Both are retained.
- The anchor is feasible in 182/184 conditions; portfolio in 181/184; union in
  177/184. Common-feasible quality must be read alongside these counts.
- Mean anchor loss interval is [0.360, 3.202] pp in the 177-condition table.
  It is neither a 0.36% optimality guarantee nor a confidence interval.
- B360/dense/critical80/K4 illustrates feasible reuse: library coverage 60.558%,
  critical coverage 85.048%, cost 4.994853 <= 5. The exact finite-grid reference
  is 60.809%; the geometry-portfolio pool is infeasible. This is one case, not
  evidence of universal superiority.

Online time includes geometry/scene preparation, charged proposal work, queried
visibility and frontier optimization. It excludes process startup/imports,
whole-library integrity checks, full reference construction, final validation and
most result export. Source building is also excluded. No controlled speedup or
amortization claim follows from the table.

## Statistical Fallacy Scan: 11/11

1. Simpson: primary difference positive across all eight map means; retrieval
   differences are weaker and can change sign in B. Do not conflate contrasts.
2. Ecological: eight geometries, not 1,840 independent roads.
3. Selection/Berkson: common feasibility conditions the quality estimand.
4. Collider: feasibility filtering precludes unconditional causal interpretation.
5. Base rates: all failures reported; no detection precision/recall claim.
6. Regression to mean: no improvement claim based on comparing old/new map sets.
7. Survivorship: 30 missing solution records retained, never zero-filled.
8. Look-elsewhere: one fixed primary and four reported secondary contrasts; no
   selective significance tests or p-values.
9. Forking paths: protocol/hash frozen before evaluation; this audit is post hoc.
10. Causation: synthetic controlled code comparison, not real traffic impact or
    causal runtime isolation on shared hardware.
11. Reverse causality: source library precedes target evaluation; no causal
    learning claim. Undocumented external tuning cannot be ruled out by hashes.

No population-level significance or confidence interval is asserted.

## Reproduction

```bash
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 CUDA_VISIBLE_DEVICES='' \
  .venv/bin/python -B library_reserved_audit.py \
  --root /mnt/hdd/hj_ws_results/library_reserved_20261130 \
  --output /mnt/hdd/hj_ws_results/library_reserved_audit_repeat --direct

TMPDIR=/mnt/hdd/hj_ws_results/audit-tests-20261202-J01t5o \
PYTHONPATH=tests OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 CUDA_VISIBLE_DEVICES='' \
  .venv/bin/python -B -m unittest \
  test_library_reserved_audit test_library_reserved test_library_mechanism \
  test_library_budget_study test_library_budget_report test_rsu_coverage \
  test_rsu_stress test_optical_visibility test_connected_corridor \
  test_library_installation test_library_topology_transfer \
  test_library_component_transfer test_pipeline -q
```

Use a new audit output. The temporary directory above is local; create an empty
HDD directory for another machine. The raw arrays and audit JSON remain ignored
local artifacts. No solver or training runs in the audit command; toy solves and
short PPO checks are included in the separate regression command.
