# Learning when to reuse a placement (development protocol, 2026-12-07)

Question: after a small paid reconnaissance on a new road, should the next
poses come from a transferred source pair or from the new road's own geometry?
The learned output is a routing decision, not coordinates, a detector or an RL policy.
Earlier Incheon results were known when this protocol was written.

- Use the frozen 12-map source pair-role book. The seven previously scored
  windows (three condition-transfer, four pair-role) are **development**.
  For a separate evaluation, use the four boxes fixed in
  `scripts/acquire_gate_windows.py`: Dongchun, Simgok, Ganseok and Samsan.
  Retain at most the first two eligible junctions per box by the existing
  inventory/geometry rule. No replacement for empty windows. No use of
  test visibility to pick sites, learn coefficients or change thresholds.
  If new snapshots cannot be obtained, report only leave-one-development-window-out
  results as exploratory; do not present those as new test sites.
- Primary: busiest installation line unavailable, 32 distinct queries including
  eight common geometry-selected probes. Secondary: Q=16,64 and open line.
  Retain the existing road >=20%, designated approach >=50% two-view coverage
  with >=60-degree separation, at most two distinct poles >=4 m apart,
  cost index <=2.7, same 20 poses/pole and exact in-list selector.
- Partition the priority approach at 5,10,...,30 m. In each nonempty bin
  rank transferred co-members by their source directional frequency times
  target geometric opportunity; rank local pairs by target geometric opportunity
  adjusted by the common probes' observed visible fraction. For supervision,
  compare the first proposed pair of each kind that adds an unqueried pose.
  Label = difference in the two pairs' actual directional coverage fractions
  in this bin (development masks only). Missing alternatives are deterministic
  fallbacks, not zero labels.
- Fit one linear ridge model on normalized geometric and probe features,
  fixed penalty 0.1, unpenalized intercept and equal weight per development
  window. Positive predicted difference routes to source. Compare against
  source-first, local-first, alternating source/local, and a fixed rule:
  use source if normalized projection station error <=0.2 and absolute
  source-frequency vs probe exposure difference <=0.25. Probe exposure is
  a noisy proxy including range and field of view, not a measurement of
  occlusion in isolation. No model or threshold selection on evaluation.
- Cycle distance bins in increasing order. Add only new poses, falling back
  to the other route if exhausted, then to the same geometry fill. Use nested
  prefixes. Freeze model and query orders before using non-probe evaluation
  masks. Report actual membership changes, feasible junction counts and
  comparable costs, full finite-domain feasibility and independent mask replay.
  The full replay is for validation, not an online runtime experiment.
- Primary unit: junction (also report windows), not bins, arms or budget rows.
  A different shortlist is not a better installation. A feasibility gain only
  exists where the same-budget control fails and the learned arm succeeds;
  report losses as well. No field saving, global optimality or speed claim.
