# New-map road-relative deployment pilot (2026-12-05)

Freeze before inspecting this window's outcomes. This is a one-window development
check, not a preregistration, a new municipality, or a time-to-quality guarantee.

- Target: translate the original Yeongjong window east by its width plus 0.001
  longitude, without changing latitude or size: OSM bbox
  **126.5690,37.4875,126.5835,37.5001**. No overlap with the prior Yeongjong or
  Cheongna window. No substitution on missing data or poor results. Use the
  existing Incheon facility survey and the existing at-grade road filter. Do not
  supply any stored target masks, target plans or reference solutions.
- Freeze two source priors separately: previously saved union layouts, and
  previously saved redundancy layouts (12 synthetic junction sources each).
  The latter is a diagnostic alternative, not an oracle that knows which
  profile wins on the target. Union is primary. Do not call source redundancy
  training on the target crossing requirement. Source records are pinned;
  no retraining or source optimization.
- Compare these priors at Q=256 against geometry-spread 256, random 256 (seeds
  0/1/2 separately), geometry-spread progressive full and conventional batched
  full. Common selector: the existing greedy addition and exchange. Same cost
  cap (1.35 K), K<=32, 4 m spacing and one per site. First require 30% of
  crossing points; then increase to 60% with unchanged optics. Do not change
  thresholds after seeing results. Less than 256 poses or missing mandatory
  inputs invalidates the pilot.
- Each arm/repeat starts in a fresh worker. Time starts before surface-map
  parsing/filtering, site generation and, for library arms, source reading.
  Exclude imports, raw input acquisition, independent validation and output I/O
  (except temporary map creation during preprocessing). OS page cache is not
  flushed. Three serial timing repeats per arm in seeded shuffled order.
- Fix proposal order before visibility. Transfer order first, then the existing
  geometry fill as necessary; retain the first 256 **distinct** poses. Query
  visibility only on new rows, memoize LOS per position and height inside that
  worker only. Progressive checks at 64, 128, 256 and subsequent doublings up
  to the method limit. Batched full performs just one check. Keep the best
  feasible incumbent between checks. Time of first feasible is when a selector
  pass actually returns an admissible plan; not an estimate of an internal
  solver event. Also report final coverage, feasibility, response time, queried
  poses/sites, unique XYZ and LOS work. Do not turn nonattainment into zero.
- For the 60% revision every arm keeps its own queried rows and may retain an
  already admissible plan or reselect over its whole queried pool. Record extra
  query work and revision latency separately; do not give full's cached rows
  to the shortlists. This tests a service-only change, not physical scene change.
- After all decisions, independently evaluate the chosen poses at both floors.
  Compare repeat identities and outputs. No tuning, best-of-seeds, inferred
  survey costs, construction savings or claims of generalization from one map.
