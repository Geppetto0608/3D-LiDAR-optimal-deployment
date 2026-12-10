# Geometry-aware reuse of deployment libraries for constrained roadside LiDAR placement

**Working manuscript, 2026-12-05. Target: Transportation Research Part C:
Emerging Technologies. Not submission-ready.**

Authors and affiliations: TBD by the authors.

## Material Passport and Evidence Status

This draft separates the reserved synthetic study, a completed development timing comparison and density ladder, and mapped decisions in two Incheon districts. Results concern geometric coverage and proxy installation costs. Independent field measurements and author declarations are not available. The literature comparison is not a systematic novelty review.

## Abstract

Which roadside LiDAR sites and orientations should a planner evaluate when only a limited number can be tested? We transfer feasible sensor layouts from synthetic roads in road-relative coordinates, evaluate their visibility on the target map, and select poses subject to spacing, cost and service requirements. In a reserved eight-map evaluation using 24 source geometries, the library hybrid and a geometry-only portfolio each proposed 256 poses to the same optimizer. On 181 jointly feasible conditions, map-balanced coverage favored the library by 4.498 percentage points. In a separate eight-map development comparison with the same greedy repair and exchange procedure, its 60-second advantage was 1.739 points over random proposals and 0.024 points over searching all candidates. The library returned sooner on most matched runs but did not generally reach the same coverage sooner. Across four additional Incheon windows with no precomputed target visibility, transferred proposals gained 2.79 points over geometry-only proposals and 1.33 over randomized poses on the same poles at the same 256-query budget. For two pairs of connected intersections, however, a simple low-cost-first shortlist achieved the same minimum modeled installation cost as the library and full enumeration of candidate poses under all four service settings. The evidence supports prioritizing poses for evaluation, not a general reduction in construction cost or a substitute for verifying mounts and sight lines in the field.

Keywords: roadside LiDAR; sensor placement; deployment reuse; geometric
coverage; constrained optimization; infrastructure planning.

## 1. Introduction

Infrastructure light detection and ranging (LiDAR) sensing requires decisions about where sensors can be installed,
how many are available, and which road regions must remain observable. A useful
deployment procedure must distinguish physical visibility from installation
feasibility and from the eventual accuracy of a perception system. This paper
addresses the first two stages. Detection, tracking and traffic safety outcomes
are outside the evaluated objective.

The computational task recurs across geometrically related road segments and
intersections. Treating each scene independently discards previously computed
placement information. Conversely, copying a previously successful absolute
pose can violate the target road's mounting geometry or overlook new occlusions.
The research question is whether reusable, road-relative deployment alternatives
can narrow target-map candidate evaluation while retaining useful constrained
solutions. The question concerns the value of prior deployment information,
not a replacement for target-scene visibility verification.

Two reuse tracks are considered. Track A transfers complete deployment
alternatives within a compatible topology. Track B transfers component
alternatives to prescribed intervals of a connected corridor and jointly selects
their candidate poses. The present Track B implementation does not automatically
decompose arbitrary street networks. Both tracks reconstruct target poses,
project them to a declared eligible domain and evaluate the resulting coverage
under the target geometry.

The current work provides an auditable library/transfer/selection implementation,
a fixed-query experiment isolating candidate-generation choices under a common
optimizer, and a bounded evaluation of feasibility and coverage loss. These
are implemented research contributions, not claims that storing configurations,
greedy coverage or mixed-integer programming is intrinsically new. A detailed
comparison with the closest reuse and surrogate-optimization literature is
still required before asserting methodological novelty.

The intended transportation contribution is a decision-support procedure for
reusing deployment knowledge under local installation and service requirements.
We test three separate consequences: better poses at fixed query count, earlier usable coverage, and a lower modeled cost for the same approach and crossing service. A gain in one does not imply either of the others.

## 2. Related Work and Positioning

Roadside placement has been addressed using perception-oriented objectives and
optimization. Jiang et al. (2023) describe sequential greedy placement based on
perceptual gain and a learned placement evaluator in a benchmark using the CARLA simulator.
Their objective is not the geometric target-union objective used here, so an
implementation of ordinary union greedy is not a reproduction of their full
method. [Jiang et al., arXiv version](https://arxiv.org/abs/2310.07247)

Chen et al. (2024) formulate roadside LiDAR placement using stochastic simulation
and a chance constraint on recall under traffic uncertainty. The present static
coverage constraints do not reproduce that uncertainty or perception guarantee.
Our critical-region floor instead specifies a geometric service proxy.
[Publisher abstract and metadata](https://www.sciencedirect.com/science/article/pii/S0968090X24003590)

Ma et al. (2022) use point-cloud road backgrounds for roadside LiDAR placement
at constructed highways. This motivates distinguishing a parametric synthetic
scene from an as-built case. Merely attaching a real district name to the former
does not establish geographical validity.
[Publisher abstract and metadata](https://www.sciencedirect.com/science/article/pii/S092658052200499X)

Y. Jiang et al. (2025) propose an entropy-guided visibility surrogate using
traffic occupancy information to reduce costly perception evaluation. Thus,
accelerating placement by substituting or prioritizing evaluations is already
an active research direction. The present hypothesis is specifically about
reusing deployment alternatives through road-relative coordinates, followed by
new physical target-scene evaluation.
[arXiv version](https://arxiv.org/abs/2504.06772)

The [single-frame predictor](https://arxiv.org/pdf/2310.07247v1) estimates a
placement's perception value. The [entropy-guided score](https://arxiv.org/pdf/2504.06772v1)
reuses a traffic-occupancy grid across placements within one scene. Here, poses
from other roads determine which candidates merit a new visibility query;
they do not replace that query or predict precision. A numerical ranking
against either perception method would require a common sensing endpoint.
Priority over all layout-transfer methods has not been established.

## 3. Problem Formulation

### 3.1 Finite-domain geometric coverage

Let G describe a road scene, T(G) its N target samples and C(G) its M eligible
candidate poses. A pose p_i=(x_i,y_i,z_i,psi_i,theta_i) specifies location, yaw
and pitch; roll is not optimized. Let a_ij(G) be one when target j satisfies
range, angular field-of-view and mesh line-of-sight tests from candidate i.
For a selected set S, define

\[
d_j(S)=\sum_{i\in S}a_{ij},\qquad
F(S;G)=\sum_{j=1}^{N}\mathbf{1}\{d_j(S)\geq1\}.
\]

Coverage is 100F/N. Double coverage is
100/N times the number of targets with d_j at least two. The latter is not the
fraction of already-covered targets that are doubly observed, and neither
metric is an empirical detection or handoff success rate. The current objective
uses equal target weights, not traffic-volume or risk weights.

### 3.2 Installation and service constraints

The mixed-integer linear programming (MILP) model uses binary x_i to select
candidate i; y_j denotes coverage, and z_j denotes double
coverage when double-coverage constraints are active. Let R be the critical
target subset, c_i a nonnegative installation-cost proxy and E a set of
incompatible candidate pairs. The finite problem is

\[
\begin{aligned}
\max_{x,y,z}\quad &\sum_j y_j\\
\text{s.t.}\quad &\sum_i x_i\leq K,\quad \sum_i c_i x_i\leq B,\\
&y_j\leq\sum_i a_{ij}x_i\leq K y_j,\\
&\sum_{j\in R}y_j\geq\lceil\rho_c|R|\rceil,\\
&x_i+x_l\leq1\quad ((i,l)\in E),\\
&x_i,y_j\in\{0,1\}.
\end{aligned}
\]

Candidates at one XY pole are mutually exclusive, including different heights
and orientations. E also excludes pairs closer than the minimum installation
spacing. Forbidden locations are removed before optimization. Optional
redundancy constraints use binary z_j and

\[
2z_j\leq d_j\leq1+(K-1)z_j,\quad
\sum_j z_j\geq\lceil\rho_oN\rceil,\quad
\sum_{j\in R}z_j\geq\lceil\rho_{oc}|R|\rceil.
\]

The latest target experiment sets rho_o=rho_oc=0; it measures overlap but does
not require it. Some source-library configurations were computed under positive
redundancy floors. Positive critical/overlap lower bounds prevent a blanket
application of the standard unconstrained/cardinality-only greedy guarantee.
No approximation ratio is claimed for the proposed constrained heuristics.

### 3.3 Certificates and minimum sensor counts

A feasible reference value L_ref is a lower bound on the full finite-domain
optimum F*. A valid solver/analytic upper bound U_ref provides F*<=U_ref. For a
feasible online value L_online, the optimum-relative coverage loss is bounded by

\[
\frac{100\max(0,L_{ref}-L_{online})}{N}
\leq \frac{100(F^*-L_{online})}{N}
\leq \frac{100(U_{ref}-L_{online})}{N}.
\]

This requires identical targets, installation constraints, cost budget and a
candidate domain containing the online deployment. The solver-relative gap
(U-L)/L is not a percentage-point coverage loss. Certificates concern the
specified finite grid only. A flat incumbent curve is not an optimality proof.

For fixed constraints and service level eta, the minimum-count question is the
smallest K with feasible coverage at least eta*N. A witnessed deployment gives
an upper bound on that K. A smaller-K infeasibility certificate, or an upper
coverage bound below eta*N, gives a lower bound. Heuristic failure, skipped K
values and changing cost budgets cannot be silently treated as such proofs.

## 4. Deployment Library and Target Adaptation

### 4.1 Stored information

Each source entry stores its geometry descriptor, candidate poses, road-relative
coordinates, K-indexed feasible layouts, alternatives, constraints, objective,
solver bounds/status, and provenance hashes. Alternatives are retained feasible
solutions, not a certified ranking of the globally best configurations. The
source library supports K=1 through 8. Not every profile/K combination is feasible
or certified optimal. Original source visibility is not target visibility.

### 4.2 Retrieval and geometric transfer

Topology compatibility restricts retrieval. Track A ranks source maps using
width and map-size differences. Track B uses width, component length and turn
angle differences. Three source entries and up to twelve alternatives per
source profile/K record define the evaluated anchor. Retrieval is a geometry
heuristic, not a learned model or an oracle selected using target coverage.

The ranking distances are \(D_A=|w_s-w_t|/4+|h_s-h_t|/100\) and
\(D_B=|w_s-w_t|/4+|\ell_s-\ell_t/m_t|/80+|\alpha_s-\alpha_t|/60\).
Widths, square-map sides and lengths are in metres; angles are in degrees.
The target has \(m_t\) prescribed modules. Source name breaks ties. The
target solver can combine individual poses from different stored layouts.

In Track A, a mounting position is represented by a branch, installation side,
normalized station u, lateral offset, height and relative orientation. If a
target installation interval is [s_min,s_max], the transferred station is

\[
s'=s_{min}+u(s_{max}-s_{min}).
\]

Target road frames reconstruct world poses, which are projected to compatible
eligible candidates. Track B rescales a source station into each prescribed
target component interval, retaining side and supported relative orientation.
Transferred candidates are deduplicated and selected jointly over the target
budget. Local source coverage scores are not summed as a network objective;
target-mask union accounts for cross-component overlap.

### 4.3 Fixed-query proposals and physical evaluation

Transferred alternatives are combined into a candidate pool. A geometry-only
diversity ranking reduces a pool larger than Q. If fewer than Q distinct poses
are available, a disclosed geometry-union fill reaches the common query budget.
Consequently, the evaluated method is a library-informed hybrid. In the latest
Track A cases, 110--117 of the 256 poses are fill candidates.

The shortlist is finalized before querying physical target visibility. Queried
masks are passed to the final constrained optimizer. An independently computed
full-domain reference does not receive the online result as a warm start. The
pipeline transfers deployment knowledge, not a trained policy. No reinforcement
learning is used in the reported experiment.

## 5. Experimental Design

### 5.1 Completed reserved evaluation

The fixed source library contains 24 geometries. Eight additional geometry
descriptors were reserved before the evaluated source/layout/query settings
were applied. Track A uses T and cross intersections in 140 m and 200 m square
maps, with road widths 9 m and 13 m and displaced junctions. Track B uses
connected corridors of 200, 280, 360 and 520 m, prescribed component counts
3/4/5/7, and turn angles 22.5/37.5/67.5/82.5 degrees.

Track A target sampling uses 0.5 m XY road cells; Track B uses 1 m station/lateral
sampling. Both use target heights 1/1.5/2 m. Candidate positions use a 4 m
installation step, heights 3/5 m, relative yaw -45/-22.5/0/22.5/45 degrees and
pitch -20/-10 degrees. This is not the earlier exhaustive 0.5 m candidate domain.
The LiDAR profile has 30 m range, 360-degree horizontal field of view and
26.9-degree vertical field of view.

Each geometry has mixed and dense static-box occlusion scenes. All box footprints
are removed from candidate and target support before planning, including boxes
inactive in the mixed scene. This keeps the denominator fixed but gives every
method footprint-related information; it is not an unknown-occlusion experiment.
Roadside boxes are opaque surrogates, not simulated moving vehicles.

Sensor budgets are 2/3/4 for A, 3/4/6 for the shorter B corridors, and 6/8 for
the 520 m corridor. Four profiles use base installation rules, a synthetic cost
cap, or that cap with 60%/80% critical-region coverage. Cost-capped profiles use
B=1.25K and

\[
c_i=1+0.1\max(z_i-3,0)+0.008\,\mathrm{dist}(p_i,\text{nearest service anchor}).
\]

Distances are Euclidean XY distances, not routed cable lengths. These units are
not currency and do not imply power/backhaul capacity. Minimum spacing is 4 m.

The campaign contains 16 geometry/scene cases, 1,840 online rows and 184
full-domain reference rows. Random proposal and random-source arms use three
seeds. Timing uses CPU workers on a shared Xeon Gold 6128 server, with one
Gurobi thread per solve. Source snapshots, input hashes and package versions
are retained; there is no exclusive-hardware timing claim.

### 5.2 Estimands and validation

Random seeds are averaged within each condition, and geometry-level values are
weighted equally in the map-balanced summaries. The all-method table uses 177
conditions feasible for every compared method/seed. Pairwise contrasts use their
own explicitly reported feasible intersections. Feasibility rates use all
planned rows. Seed repetitions, profiles and K values are not independent maps.
No inferential significance claim is made from these descriptive results.

The audit re-evaluated all 46,400 target candidate masks by fresh direct raycasting,
checked 1,994 feasible final deployments, retained 30 missing-solution records,
replayed candidate proposals and verified 3,910 input files remained unchanged.
The direct path differs from the run's XYZ-memoized line-of-sight path but shares
the same optics, geometry and Open3D implementation. It establishes numerical
consistency, not a field-measurement validation.

### 5.3 Matched-time development comparison

The development comparison crossed library, random and geometry-union shortlists with greedy repair and exchange or MILP selection. Each single-budget run paid for preparation, proposals, visibility and selection. An initial campaign stopped after 27 jobs on a cost-summation replay discrepancy. After correcting summation order, a fresh run completed 7,176 online jobs and 184 separate 1,800-second references on eight development maps. The failed campaign contributes no observations. These are not the eight reserved maps. The analysis specification was frozen after some interim results were known; it was not a preregistration.

The primary comparisons used the best feasible coverage observed by 60 seconds from the start of preparation. Methods were paired by map, occlusion, constraint profile, budget, timing repeat and concurrent-worker cohort, holding the selector fixed. We report feasibility before comparing coverage among jointly feasible pairs. Random seeds were averaged within repeat, then repeats within condition, conditions within map, and maps equally; no best seed was selected. The separate installation-width ladder widened admissible sidewalk sites while preserving the target set and direction grid. Its 300-second results are not pooled with the factorial comparison.

### 5.4 Yeongjong Haneul City case

The [IFEZ project announcement](https://www.ifez.go.kr/main/pst/view.do?pst_id=noti03&pst_sn=271821)
identifies pedestrian activity and child protection as reasons for selecting four
Yeongjong sites but does not identify them by registry ID or establish an installed
LiDAR system. [New York City and Tampa connected-vehicle pilots](https://www.fhwa.dot.gov/publications/rtnow/18jul_aug_rtnow.cfm)
provide examples of roadside communications, not a calibration for optical coverage.

We matched four junctions in Incheon's smart-crosswalk register to actual mapped
centrelines (one T-junction and three four-arm junctions). We sampled the first
50 m of each approach in 1 m bins and treated mapped crosswalk points within
35 m of each registry location as critical. Exactly two sensors must observe at
least 60% of these points, at sites at least 4 m apart. We optimized the number
of observed approach bins. The longest unobserved stretch on any single approach
was a diagnostic, not the objective. This is not a crosswalk path or a detection
test. See the [input provenance and replay instructions](../data/public/yeongjong_20261202/README.md).

We compared existing lamp proxies with permission for at most one hypothetical
infill pole. Both proposal methods received 24 existing poses and the same
additional eight-pose allowance in the infill regime. The library hybrid uses
six synthetic Track A source entries, aligned by topology, branch, side, station
and yaw; geometry-only uses farthest-point sampling. Both enumerate all valid
pairs inside their shortlists. Full greedy/exchange and exhaustive pairs are
library-free controls. The municipal survey does not approve mounts or specify
height, electricity, load or backhaul. The optical model assumes 4 m installations
and 1.5 m targets on flat ground; closed building footprints are extruded to an
assumed 9 m.

## 6. Completed Results

### 6.1 Candidate reuse under a common final optimizer

| Proposal method | Coverage (%) | Critical coverage (%) | Double coverage (%) |
|---|---:|---:|---:|
| Nearest-source diverse library hybrid | 74.343 | 85.963 | 3.791 |
| Nearest-source prefix library hybrid | 74.185 | 85.502 | 3.975 |
| Random-source diverse library hybrid | 74.271 | 86.450 | 3.830 |
| Geometry portfolio | 69.954 | 82.179 | 3.585 |
| Geometry union | 67.633 | 81.023 | 2.810 |
| Random poses | 72.519 | 84.516 | 3.850 |

All rows use the same final constrained MILP and the same 177-condition feasible
intersection. Geometry union uses greedy proposal ranking, not greedy final
deployment. Random refers to the proposal pool, not random final installations.
This table identifies an association between candidate-generation policy and
achieved constrained coverage within the declared evaluation.

The prespecified nearest-diverse versus geometry-portfolio pairwise contrast is
+4.498 percentage points over 181 feasible pairs, with 172 wins, six ties and
three losses. Its denominator differs from the table, whose corresponding
difference is +4.389 percentage points. Nearest-source versus random-source
selection gives only +0.074 percentage points over 182 feasible pairs. Thus,
the larger candidate-reuse benefit does not establish a strong advantage for the
particular nearest-source retrieval heuristic.

**What accounts for the difference?** For feasible pools \(H\subseteq C\),
\[
F^*(C)-\widehat F(H)=[F^*(C)-F^*(H)]+[F^*(H)-\widehat F(H)] .
\]
The first term is loss from excluding poses; the second is loss inside the
shortlist. In a post hoc check the second term is zero within solver tolerance
for both methods on 179 of the 181 feasible pairs. Here the map-balanced
difference is +4.532 pp (170 wins, 6 ties, 3 losses). This is a comparison
of attainable pool values, not a full-domain optimality claim. The primary
map means range from +2.298 to +6.864 pp. Dropping one geometry at a time
gives +4.160 to +4.812 pp, not a confidence interval. The portfolio wins by
0.138 pp on the mixed 140 m cross at K=4 under both critical-region floors.
[Eight-geometry effect plot](latex/reserved_geometry_effects.pdf).

### 6.2 Feasibility and certification

The nearest-diverse arm is feasible in 182/184 conditions, the geometry portfolio
in 181/184 and geometry union in 177/184. The latter has six infeasible statuses
and one no-feasible-found result. Random poses are feasible in 544/552 trial rows.
The full-domain references have 182 feasible cases and two solver-infeasible
cases. Infeasibility remains relative to the declared finite domain and profile.

Among the 182 feasible full references, 120 are certified exact within numerical
tolerance and 164 have relative gap at most 1%, including the exact cases.
Eighteen exceed 1%; the largest gap is 151.757%. These weak certificates prevent
a universal near-optimality conclusion. The library anchor's mean lower bound
on optimum-relative coverage loss is 0.360 percentage points and its upper bound
is 3.202 percentage points on the common summary conditions. The lower number
alone must not be reported as exact regret.

**Planning example (synthetic):** On the dense 360 m corridor at K=4 and cost
cap 5, the library reaches 1,786/2,100 critical samples (85.048%, floor 80%)
and 4,818/7,956 total samples (60.558%) at cost 4.994853. The geometry portfolio
is certified infeasible on its own shortlist. The exact full-grid result covers
4,838 samples (60.809%), 20 more than the library. This demonstrates a feasible
four-sensor option, not a real-road or fixed-cost minimum sensor count.

### 6.3 Computational interpretation

Historical mean online all-K times are 91.09 s for the nearest-diverse library
hybrid, 98.38 s for geometry portfolio, 53.75 s for geometry union and 108.83 s
for random proposals. These times include all profiles/cases, including failures,
and refer to multi-K executions rather than one independently timed K. They
were measured with shared hardware and no repeated randomized execution order.
They therefore do not establish a controlled speedup. Q=256 also does not mean
equal ray counts or equal scene-construction cost.

At 60 seconds, with the same greedy repair and exchange selector, library minus random was +1.739 percentage points (1,526 jointly feasible seed pairs); library minus full was +0.024 points (502 pairs). The map-balanced full contrast ranged from -0.145 to +0.157 points when one map at a time was omitted. The 95th percentile of paired loss against full was 1.695 points; the maximum, 4.011, occurred on a densely occluded T-junction with two sensors. These are comparisons to a full-domain heuristic, not to the optimal coverage.

Across all 509 matched library/full pairs, median return times were 7.86 and 13.03 seconds, respectively. Only 352 pairs reached 70% feasible coverage with both methods by 60 seconds; the library reached it first in 146. At least one method was censored in the other 157 pairs. Using 68,382 worker-seconds as the historical source construction cost, no pair recovered this cost within 1,000 reuses at matched 50%, 70% or 90% coverage. Widening the mounting strip did not reverse the finding. In the 270-run development ladder, at the highest density the median full-minus-library time to 70% coverage was -1.283 seconds on the primary conditions, while the median coverage loss at 300 seconds was 1.119 points. The ladder did not meet its decision rule for a promising speed advantage.

### Public-map infrastructure decision

Existing lamps only; each entry is approach coverage (%) / longest unobserved stretch (m).

| Site | Geometry | Library | Full greedy + exchange | Full exact |
|---|---:|---:|---:|---:|
| 11305 | 86/13 | 88/11 | 86/13 | 88/11 |
| 11313 | 62.5/29 | 80/19 | 80/19 | 80/19 |
| 11319 (school) | 76/26 | 78.5/16 | 78.5/16 | 78.5/16 |
| 11343 | 77/27 | 80.5/20 | 80.5/20 | 80.5/20 |

At the school both proposals observed all five crosswalk points, but continuity
along the approaches differed. No full-domain optimum increased with infill.
At 11313 geometry alone improved to 68.5% using infill, yet 80% was attainable
on existing lamps. A shortlist improvement does not justify construction.
Removing mapped buildings changed no visibility decisions, so this pilot does
not test resilience to urban occlusion. [School map](latex/yeongjong_school.pdf)
and [all 32 decisions](../data/public/yeongjong_20261202/decision_pilot_v1/decisions.csv).

### District-wide shortlists and minimum-cost junction pairs

We distinguished two planning decisions: which poses to evaluate across a district, and which poles to equip for a specified service. We transferred poses from 12 synthetic junction sources to lamp and signal-pole proxies in Yeongjong (678 poles, 6,734 road samples and 84 crossing points) and Cheongna (602 poles, 11,919 samples and 122 crossing points). The mapped areas have no common facility IDs and are 7.159 km apart at their nearest boundaries, but share the same Incheon inventory and optical model. Cheongna is a spatial check, not a second city. For the district-wide comparison, masks were computed before shortlists were applied: the experiment measures candidate quality at 256 allowed poses, not online raycasting time.

The library met the cost and crossing requirements in three of four settings in each district. Against random poses on the same target poles with the same number per pole, its mean road-coverage advantage was 0.843 points in Yeongjong (three jointly feasible settings) and 0.909 in Cheongna (two). Randomizing source poses within branch and side before the same transfer gave library advantages of 0.693 and 1.011 points, respectively (two settings each). Each contrast requires all three control seeds to be feasible. These small conditional comparisons do not estimate a population effect. In Cheongna with up to 32 sensors and a 60% crossing requirement, both library and full-domain exchange observed 74 of 122 crossing points, just meeting the requirement; geometry-only observed 62.

We next minimized a cost index on one connected junction pair per district. The plan had to cover at least 60% of crossing points at each junction and meet the specified floor on every approach. The index includes equipment, mounting, cabinets and connection lengths, counting shared modeled conduit once; routing to a cabinet was fixed and capacity assumed. The full finite domains contained 940 poses in Yeongjong and 740 in Cheongna. The table gives the certified costs within the declared finite domains. In all four settings the library, a low-cost-first shortlist and the full domain achieved the same minimum; the union of independently optimized junction plans was feasible and equally inexpensive. The number of sensors is that of a cost-optimal solution, not a certified minimum count. In Cheongna, 103 of the 256 pair-study proposals came from geometry-based supplementation. Neither construction savings attributable to transfer nor a necessary advantage of joint planning follows from these cases.

| District | Approach floor | Library cost index | Low-cost-first | Full | Library sensors |
|---|---:|---:|---:|---:|---:|
| Yeongjong | 40% | 47.99 | 47.99 | 47.99 | 3 |
| Yeongjong | 60% | 60.26 | 60.26 | 60.26 | 4 |
| Cheongna | 40% | 39.08 | 39.08 | 39.08 | 2 |
| Cheongna | 60% | 49.53 | 49.53 | 49.53 | 3 |

Direct raycasting reproduced the selected network masks and all 940 and 740 junction-pair masks on the same maps. This checks numerical consistency, not physical visibility. For independent inspection we froze eight distinct library-selected assets and eight matched never-selected controls, plus eight modeled sight-line endpoints across the four plans. Street imagery agreed with the mapped lamp type and location in six cases (three selected and three controls); the other ten were indeterminate. This was a desktop comparison at the image date, not a field survey. No asset-level evidence established mount suitability, serviceable cabinet connections or visibility at design height. These remain unknown, not failures or successes.

A street-level image check exposed a limitation of the flat-road model in Cheongna: the nearest panorama for a surface signal proxy was inside an underpass. Two mapped tunnel carriageways account for 1,241 of 11,919 modeled road samples. The evaluator placed them at the same height as surface roads. In an exploratory sensitivity check we replayed all 48 stored plans, removed only these tunnel samples from the road denominator, and kept poses, costs and crossing targets fixed. At up to 32 sensors and the 60% crossing floor, library/full road coverage changed from 16.18%/17.77% to 15.63%/14.71%, reversing their order. The library advantage over randomized orientations on the same poles remained positive on average (1.066 points, two jointly feasible settings). These are fixed-plan scores, not new optima or calibrated multilayer visibility. The flat-map full-versus-library ordering is not a reliable basis for choosing a surface deployment here. Source: [August 2026 panorama](https://map.kakao.com/link/roadview/37.5358166,126.6498447) and [audit and all 48 fixed-plan scores](../docs/research/TRC_FIELD_EVIDENCE_20261205.md).

We then re-optimized rather than merely rescoring the old plans. In the primary Cheongna service definition we excluded tagged tunnel and bridge links before reconstructing the road graph, mounting poses, cabinet routes and visibility. This left 10,567 road samples, 601 candidate poles and the same 122 crossing points. At up to 32 sensors with a 60% crossing floor, the library and full search each observed 74 crossing points, compared with 65 for geometry alone. Full search also covered more road samples than the library (16.438% versus 15.454%). Across jointly feasible settings, the library gained 2.309 points over geometry and 0.737 over random orientations on the same poles (two settings each), but lost 1.394 points against the full heuristic (three settings). In a second definition retaining bridges but excluding tunnels, the corresponding differences were +2.608, +0.729 and -1.380 points. In both definitions the low-cost-first shortlist, library and full domain still attained the same junction-pair costs (39.08 and 49.53). This development check changes the road network used for planning; it does not simulate bridge decks or establish which real poles have power. [Protocol, all methods and replay](../docs/research/TRC_CHEONGNA_REOPT_RESULTS.md).

[Results, input sources and replay](../docs/research/TRC_THREE_STAGE_RESULTS_20261205.md) · [Independent inspection packet](../docs/research/TRC_FIELD_CHECK_PROTOCOL.md)

In a separate development pilot on a previously unused area directly east of the Yeongjong window, each method started with an empty visibility cache and queried only its own poses. With 6,366 road samples, 101 crossing points and at most 32 sensors, the union-coverage library evaluated 256 of 9,580 poses and returned 23.09% road coverage in 2.04 s, compared with 19.34% for 256 geometry-only poses and 23.45% in 2.26 s for full-domain batch greedy with exchange. Progressive full search returned its first admissible plan sooner than the library (1.76 versus 1.99 s), but with lower road coverage (15.10% versus 21.74%). When we raised the crossing requirement from 30% to 60%, the original library plan already observed 61 crossings; full search reselected a plan observing 62 without new visibility queries. Times are medians of three repetitions on one area, not three spatial replicates or evidence of general speed superiority. [Pilot protocol and results](../docs/research/TRC_COLD_TRANSFER_RESULTS.md).

We next fixed four additional, nonoverlapping Incheon windows before inspecting their outcomes: eastern Cheongna, Songdo, Bupyeong and Gyesan. We kept the same layout libraries from twelve synthetic roads, sensor model, budget, crossing floors and selector, and again started each arm with no target visibility cache. Each window had 10,020 to 14,180 eligible poses. All methods met the 30% crossing floor. With 256 queried poses, the library improved road-sample coverage over geometry-spread proposals in all four windows (equal-window mean, 2.79 percentage points) and over uniform random proposals (2.70 points, three seeds averaged within each window). Holding the library's pole order and the number of poses per pole fixed, but drawing new height and orientation labels, reduced coverage by 1.33 points on average. Batched full search still exceeded the library by 0.87 points on average. Progressive full search returned the first admissible deployment sooner in all four windows and reached 95% of the batched-full coverage in all four, versus two for the library. After increasing the crossing floor to 60%, none of the original library plans remained admissible; selecting again without new visibility queries found admissible plans in three windows for both the library and batched full search, versus one for geometry-spread proposals. In Bupyeong neither heuristic found a plan covering the required 101 of 167 crossing points. This is not an infeasibility certificate. These are geometric service proxies in four selected areas of one city, not verified installations or four independent cities. [Fixed protocol and per-window results](../docs/research/TRC_SPATIAL_TRANSFER_RESULTS.md).

We also tested a different planning decision: which eight distinct poles to inspect, rather than which 256 poses to evaluate. On the previously studied Yeongjong junction pair, we locked an eight-pole transfer list and an eight-pole list prioritizing proximity to crossing and approach samples. They shared only two poles. Allowing both methods the same 20 poses per shortlisted pole and at most two sensors, exhaustive selection covered five of seven crossing points and met the 60% floor on four of seven approaches for either list. Transfer covered 88 of 140 approach samples versus 95 for service priority; the longest blind stretch was 32 versus 28 m. Neither met all requirements. A separate post-hoc enumeration over all 47 modeled poles found no admissible service plan with two or fewer sensors (429,741 layouts), irrespective of which eight poles were shortlisted. A previously stored four-sensor deployment remained feasible on replay. Thus the two-sensor cap, not simply the inspection list, prevented full service in this model. Street imagery was reviewed for the 14 distinct nominated sites: three lighting columns were visually consistent with their inventory position and type, while the other eleven supports were unresolved. Neither mounting authorization nor sight lines at the designed poses were verified. Eight poles is an assumed inspection budget; we did not measure visits, installation cost savings or field service. [Pole-budget protocol, evidence and replay](../docs/research/TRC_POLE_SURVEY_RESULTS.md).

## 7. Discussion

The results indicate that prior feasible deployment alternatives can supply
useful candidate poses when geometry changes, even though the alternatives
are not all certified optimal. This interpretation is narrower than claiming
an optimal placement policy: the target scene still determines actual visibility,
and the final constrained optimizer decides which proposals to retain.

The near equality of nearest-source and random-source library performance
suggests that having reusable alternatives may matter more than the current
retrieval distance. It does not prove that geometry-aware retrieval is unnecessary
outside this small source pool. Similarly, weak gains from library-size expansion
in earlier development work motivate reporting source/query saturation rather
than assuming more offline computation always helps.

For infrastructure decisions, a coverage improvement is useful only if it occurs
under an appropriate installation and service definition. A 60% critical-region
floor is a scenario parameter here, not an operationally validated safety
requirement. The Yeongjong case illustrates how an approach can still have a
long blind stretch when every crosswalk point is visible. Power, backhaul, load
and line of sight need on-site verification before procurement.

Limitations include synthetic static geometry; footprint-aware support; coarse
candidate discretization; limited topology families; synthetic costs; zero target
overlap floors in the latest evaluation; incomplete full-reference certificates;
and absent field validation, detection, dynamic traffic, calibration and
hardware-failure experiments. The evaluation geometries have now been inspected
and cannot remain an untouched test set for subsequent tuning. Independent future
cases and literature comparisons are required before broader claims.

## 8. Conclusions

Reusing road-relative layouts improved the quality of the poses considered under a fixed evaluation budget. The reserved geometries distinguish this effect from an unfinished shortlist solve, and matched development runs distinguish it from drawing 256 random poses. Searching the full domain remained competitive, especially for time to the first usable layout. The mapped cases show where the choice of candidates changes whether a crossing requirement is met, but a low-cost-first shortlist was sufficient for both junction pairs at both service levels. We recommend the library for prioritizing alternatives in comparable planning studies, not as evidence of lower construction costs, verified mounts or better detection.

The planner's decision depends on what is scarce. When all poses can be evaluated cheaply, our results give no general reason to restrict search to library poses. When only a fixed number can be evaluated, transferred layouts can change whether an admissible crossing-service plan is found. A limit of 256 computational poses is not evidence of a limit on unique pole inspections or engineering hours. Actual inspection effort would need to be measured before claiming savings in field work.

## Reproducibility and Declarations

- Completed results: `/mnt/hdd/hj_ws_results/library_reserved_20261130/`.
- Numerical audit: `/mnt/hdd/hj_ws_results/library_reserved_audit_20261202/`.
- Audit description: `docs/research/RESERVED_AUDIT_20261202.md`.
- Read-only paper-table and post hoc checks (no solver or raycast):
  `.venv/bin/python paper/latex/verify_reserved.py /mnt/hdd/hj_ws_results/library_reserved_20261130`.
- Reproduce historical method/map tables from saved rows (rewrites derived CSVs, no solve):
  `.venv/bin/python -c "from pathlib import Path; from library_reserved_report import summarize; summarize(Path('/mnt/hdd/hj_ws_results/library_reserved_20261130'))"`.
  Raw results are git-ignored, not included in a normal clone. Use the archived
  source snapshot for the exact historical aggregation version.
- Completed development results and replay: [factorial analysis](../docs/research/TRC_FACTORIAL_FINAL_ANALYSIS_20261204.md), [density ladder](../docs/research/TRC_SIDEWALK_WIDTH_LADDER_RESULTS_20261204.md), and [district planning](../docs/research/TRC_THREE_STAGE_RESULTS_20261205.md).
- Source-code/data release and licensing: TBD by repository owner; the existing
  license is not assumed to permit unrestricted redistribution.
- Funding, competing interests, author contributions: TBD by authors.
- Artificial intelligence assistance: this draft and new experiment implementation were prepared with
  a coding assistant. Authors must verify claims, calculations and references;
  journal-specific disclosure wording remains TBD.

## References

Chen, Y., Zheng, L., Tan, Z. (2024). Roadside LiDAR placement for cooperative
traffic detection by a novel chance constrained stochastic simulation optimization
approach. Transportation Research Part C: Emerging Technologies, 167, 104838.
https://doi.org/10.1016/j.trc.2024.104838.

Jiang, W., Xiang, H., Cai, X., Xu, R., Ma, J., Li, Y., Lee, G. H., Liu, S. (2023).
Optimizing the Placement of Roadside LiDARs for Autonomous Driving.
arXiv:2310.07247v1. https://doi.org/10.48550/arXiv.2310.07247.

Jiang, Y., Javanmardi, E., Tsukada, M., Esaki, H. (2025). Towards Efficient
Roadside LiDAR Deployment: A Fast Surrogate Metric Based on Entropy-Guided
Visibility. arXiv:2504.06772v1. https://doi.org/10.48550/arXiv.2504.06772.

Ma, Y., Zheng, Y., Wang, S., Wong, Y. D., Easa, S. M. (2022). Point cloud-based
optimization of roadside LiDAR placement at constructed highways. Automation
in Construction, 144, 104629. https://doi.org/10.1016/j.autcon.2022.104629.

Reference scope: the two cited arXiv v1 texts were consulted for the
predictor-versus-proposal distinction. The other two studies are used at
metadata/abstract level; this is not a systematic novelty search.
