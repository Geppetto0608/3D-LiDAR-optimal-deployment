# Matched-fill mechanism check | 2026-12-06

Post hoc, prompted by review; existing aggregate outcomes were known. This is not a
new held-out test or a change to the frozen reserved/factorial contrasts.

- All four Track A development geometries in the 2026-11-27 mechanism archive, mixed
  and dense scenes, four archived profiles and all three archived K (2, 3, 4): 96 cells.
- Use the existing nearest-three, twelve-alternative diverse proposal. Preserve its exact
  geometry-fill IDs. Replace only its transferred slots with uniform draws without
  replacement from eligible IDs outside both parts of that shortlist. The negative
  control deliberately excludes coincidental transfer hits; it is not ordinary uniform
  random over the domain. Use seeds 0, 1 and 2. Same candidate count (256) in both arms.
  Sorted global ID order in both selectors. Draws are reused for identical pools within
  a scene across profiles/K. Fix all lists before opening outcome masks for scoring.
- Common greedy/repair/exchange selector (8 starts parameter, 60 s soft selector
  limit per run); all costs, critical floors, spacing and K read from the development
  specification. No MILP, retraining, new raycast or timing/speed comparison. The
  available masks are retrospective scores, not information used to rank replacements.
- Report all 384 returns, feasibility in four categories over 288 matched seed pairs,
  and timing-limit flags. For quality use library minus control coverage in percentage
  points, first averaging jointly feasible seeds within cell, then equally weighting
  cells within road and roads; report each road and the number of contributing cells.
  No feasible seed is missing data, not zero quality. Also report complete-seed cells.
  Validate membership, stored anchor queried masks, union counts, critical floors,
  actual cost, pole uniqueness and spacing independently from saved selected IDs.
- A positive result only favors the actual transferred slots against these replacements,
  conditional on this fill and selector. Do not infer a physical sensing advantage,
  an advantage for nearest-source retrieval, or an optimality/time certificate.
