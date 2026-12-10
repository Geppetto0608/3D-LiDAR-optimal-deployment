# Fixed unique-pole survey decision, 2026-12-06

Development follow-up, not preregistration. Previous pair, imagery and pose-budget
outcomes are already known. Written before calculating either new pole list or
scoring them. Keep the first mapped district (Yeongjong), and the original
connected pair (4391189231,4650337783). Do not substitute a location, source,
budget or scoring rule after seeing the outcome. Prior reserved maps remain closed.

**Decision.** Which eight distinct inventoried poles should a planner inspect?
Eight is a scenario budget, not a measured agency limit. Once inspected, allow
at most two sensors on distinct poles at least 4 m apart, using any of the same
20 heights/yaws/pitches at each pole. Survey cost counts each unique pole once;
no conversion to actual visits, hours, currency or construction savings. No
simulated installation before the list lock. Restrict both methods to the same
pair-domain poles with an existing modeled route (not verified utilities).

- Library list: visit each distinct pole at first occurrence in the existing
  frozen union-prior transfer order; if fewer than eight use the service-priority
  rule for the remaining slots, conditional on the already chosen sites. Disclose fill.
- Nonlibrary service-priority list: use XY only. For target t and proposed pole s,
  proximity is max(0,1-distance(s,t)/30 m). Greedily maximize the marginal
  improvement in weighted maximum proximity across targets; distribute half
  the total weight equally across the two crossing groups and half equally
  across all approach groups, uniform within each group. Tie: lower existing
  site cost index then facility ID. No visibility queries, source or target results.
- Freeze both lists, service target coordinates, all 20 poses per union member
  and source/code/input hashes before mask generation or evidence matching.
  Archive an arm-blind union packet. No replacement after exclusion/missing evidence.
- Same selection for both: enumerate all admissible 0/1/2-pose layouts.
  Require >=60% of crossing POIs **at each junction** and >=60% of samples
  **on each approach**, using integer ceilings. Prefer in order: satisfies all
  groups, number of crossing groups satisfied, number of approaches satisfied,
  total crossing POIs seen, total approach samples seen, lower existing pair
  cost index, fewer sensors, lexicographically smaller sorted pose IDs.
  Report actual crossing counts, approaches meeting the threshold, per-group
  counts and worst contiguous approach gap (m), overlap of shortlists, and poles
  selected for installation. These are ranked service solutions, not unconditional
  minimum-cost solutions. Do not mix proxy crossings with pedestrian detections.
- **Conditional modeled outcome:** assume all not-independently-excluded poles
  available, use declared map obstacles/optics, compare with independent mesh
  masks for the entire union. This is not real occlusion or a verified permit.
- **Strict field outcome:** same union, rubric and supervisor-independent arm names.
  Every site must have dated, attributable evidence of clearance or exclusion.
  For cleared sites require actual permitted pose list plus independent observed
  target visibility at each allowed pose (e.g. surveyed obstruction geometry or
  calibrated scans), covering all target IDs. Unknowns are neither infeasible
  nor visible. Without complete adjudication output not assessable, no winner.
  Legacy imagery may support presence only; previously examined sites were not
  a random sample. Do not treat their verification rate as arm performance.
  Physical exclusion applies to both arms. Service requirements are study
  assumptions, not city operating standards. One pair does not establish generality.
