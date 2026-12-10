# Spatial replication: per-window evidence

At most 32 sensors, cost index at most 43.2, one sensor per pole and 4 m spacing. Cold and revised service require 30% and 60% of crossing points respectively. Coverage denotes the percentage of road samples observed, not detection.

| Window | Poses | Road / crossings | Transferred / 256 | Library cold feasible | Library road % | vs geometry (pp) | vs random (pp) | vs same poles (pp) | vs full batch (pp) |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|
| cheongna_east | 11220 | 8714 / 110 | 256 | True | 21.45 | 1.63 | 2.28 | 0.73 | -0.91 |
| songdo | 10020 | 10288 / 93 | 256 | True | 16.78 | 2.62 | 1.88 | 1.37 | -1.34 |
| bupyeong | 14180 | 7161 / 167 | 256 | True | 21.84 | 5.71 | 5.33 | 2.09 | -0.34 |
| gyesan | 10480 | 18487 / 70 | 256 | True | 9.65 | 1.20 | 1.32 | 1.13 | -0.90 |

Differences require jointly feasible returns from the library and all control seeds. Control seeds are averaged, not selected. NA is not a zero gain.

| Window | Library/full LOS segments | Return seconds: library / batch full | First feasible: library / progressive full | First 95%-of-full: library / progressive full |
|---|---:|---:|---:|---:|
| cheongna_east | 12364 / 53271 | 2.53 / 2.83 | 2.47 / 2.20 | 2.50 / 2.33 |
| songdo | 11268 / 45325 | 2.75 / 2.96 | 2.69 / 2.41 | NA / 2.72 |
| bupyeong | 8663 / 50783 | 3.35 / 3.77 | 3.28 / 3.11 | 3.35 / 3.55 |
| gyesan | 11573 / 50213 | 3.00 / 2.81 | 2.94 / 2.22 | NA / 2.53 |

Times are within-window medians of two serial repetitions. NA: not attained, or no feasible batched-full reference. Full is a heuristic, not an optimality certificate.

| Window | Crossings required (60%) | Original library plan already sufficient? | Revised crossings: library / full | Feasible random seeds / 3 | Feasible same-pole seeds / 3 |
|---|---:|---|---:|---:|---:|
| cheongna_east | 66 | False | 66 / 67 | 3 | 3 |
| songdo | 56 | False | 56 / 56 | 0 | 0 |
| bupyeong | 101 | False | 68 / 86 | 0 | 0 |
| gyesan | 42 | False | 42 / 42 | 0 | 1 |

Missing windows (no replacement): none. Service revision changes only the crossing floor; no new visibility is needed by any arm. The site inventory and projected extruded buildings are proxies, not field verification.
