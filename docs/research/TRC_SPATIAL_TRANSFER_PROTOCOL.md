# Cold transfer to four new Incheon windows (2026-12-05)

Prospective specification for this spatial replication, after seeing the synthetic
factorial, original Yeongjong/Cheongna and east-Yeongjong development results.
Not a preregistration or an independent-city sample. No performance-based
substitution, boundary changes, source choice or threshold tuning.

|window|OSM bbox (west,south,east,north)|
|---|---|
|cheongna_east|126.6565,37.5280,126.6710,37.5406|
|songdo|126.6320,37.3850,126.6465,37.3976|
|bupyeong|126.7170,37.4850,126.7315,37.4976|
|gyesan|126.7200,37.5360,126.7345,37.5486|

These windows have the same angular size and do not intersect any of the three
previous study windows. This is a purposive inventory-based spatial check, not
a random sample of city roads. Use the same city POI release and surface-road
filter. Archive raw inputs and hashes before evaluation. Check nonoverlap of
new facilities, presence of buildings, controller(s), crossings, junctions and
at least 256 poses; report unsupported inputs as missing, never replace them.

Use the east pilot's frozen union-coverage source poses from 12 synthetic roads.
No target masks, target performance, cross-arm cache, retuning or target training
in proposal generation. Each method gets the raw target, same 20 poses per pole,
same optics, selector and physical/cost limits (32 sensors, one per pole,
4 m spacing, relative cost cap 43.2). Cold criterion: observe at least 30%
of crossings. Revised criterion: 60%, unchanged physical scene; each arm reuses
only its own masks. An infeasible heuristic return is not proof of infeasibility.

Arms: library Q256, geometry-spread Q256, uniform random Q256 (0/1/2),
same-library-poles Q256 (0/1/2: retain pole order and occupancy exactly,
random permutation of its 20 pose labels independently at each pole),
progressive full and batched full. Checkpoints 64/128/256, then doubling for
full-progressive; batched full has only its final return. No best-of-seeds.
Two serial shuffled timing repetitions per arm/window in fresh processes on
one CPU, including preparation, proposal, visibility and selection; exclude
imports/download/export/independent validation. Log CPU affinity and load.

Primary: cold library minus geometry and minus random at Q256 in road-sample
coverage percentage points. Report per-map feasibility and losses/wins, not
just pooled means. A random-family comparison requires all three seeds and
library feasible; average seeds first, then weight each jointly eligible map
equally. Secondary: same-pole control, full-minus-library regret
(heuristic reference, signed), queried segments and returned time; time to
first feasible and first actually returned feasible plan reaching 95% of that
map's cold batched-full road coverage. This threshold is computed only after
the run, never used by the search; nonattainment is missing, not zero or a
timeout. Report misses/denominators for the 60% revision and retention of the
original library plan. Collapse timing repeats by median, never treat them as
new maps. No significance/general cost-saving claims. Replay final selected
poses independently with Open3D. Do not combine the pilot with the four windows.
