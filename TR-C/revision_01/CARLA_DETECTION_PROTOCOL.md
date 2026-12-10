# Detection endpoint in CARLA: gates before any method comparison | 2026-12-07

Written before the simulator was started for the first time. Earlier static-coverage
results are known. This is a development protocol, not a preregistration. It replaces
the data-acquisition step of [PERCEPTION_PILOT.md](PERCEPTION_PILOT.md), which stalled
on unavailable recorded datasets, and keeps its rules: separate selection and evaluation
drives, no best-of-seeds, the same batching for every arm, junctions (not frames or seeds)
as units. No result here is field evidence. CARLA towns are simulator maps.

**Question.** When one pose evaluation is expensive (replayed traffic, simulated LiDAR,
a detector, AP), does a library shortlist give a better deployment than non-library
shortlists at the same number of evaluated poses? Is static geometric coverage a usable
proxy for detection?

**Order of work. Stop at the first gate that fails; do not retune to pass it.**

- **G0 environment.** Headless server; maps available; pole and traffic-light sites
  retrievable; 3/4-arm junctions identifiable from OpenDRIVE; recorder replay reproduces
  actor transforms frame by frame; replayed vehicles return LiDAR points inside their
  ground-truth boxes; repeated replays with a fixed `noise_seed` give identical clouds.
  Any failed item is reported with its fallback; none is hidden.
- **G1 cost.** Measure wall seconds per recorded pose (as a function of LiDARs per replay
  pass) and per fused-layout detector pass, on this server. If recording and greedy
  selection over the *whole* pose domain of one junction take under 30 minutes with the
  same batching, the evaluation budget is not binding: do not present H1/H2 as a
  budget result; continue with H3 only.
- **G2 sensitivity and headroom (development junctions only).** Thirty random admissible
  K=2 layouts: median vehicle AP@0.5 at least 40 and interquartile range at least 3 points,
  otherwise placement does not matter at this scale and the study stops there. Then
  measure headroom: full-domain detection-based greedy minus the best cheap baseline
  (static-coverage-ranked shortlist). Under 1 AP point, no method comparison is run.
- **G3 freeze, then evaluation.** Junction list, sensor, detector weights, thresholds,
  proposals and this document are hashed before any evaluation-junction LiDAR is recorded.

**Scenes.** Junctions with three or four arms, arms of at least 40 m, at least eight
distinct pole sites within 55 m, chosen by geometry and ID order only; roundabouts are
excluded; no replacement after outcomes. Development: Town10HD_Opt. Evaluation: classic
towns from the AdditionalMaps pack, at least 16 junctions; the count (16 to 32) is fixed
from the development standard deviation of paired differences before evaluation.
Mounting sites are map poles and traffic lights; 20 poses per site (heights 3/5 m, five
relative yaws, pitches -20/-10 degrees) so the frozen 12-source library projects unchanged.

**Sensing.** `sensor.lidar.ray_cast`, 64 channels, 26.9-degree vertical field, 10 Hz,
synchronous mode. Range and channel count are set on development junctions only and then
frozen; the 30 m cutoff of the static study is a declared sensitivity case. Traffic comes
from the Traffic Manager with cars, buses and trucks; each drive is recorded once and
replayed for every pose. Three selection and three evaluation drives per junction, 20 s
each, different seeds and densities. Ground truth is every vehicle in the junction and
the first 40 m of each arm, occluded or not.

**Detector.** One PointPillars model trained on roadside clouds from junctions disjoint
from the evaluation set, with poses drawn uniformly from the whole pose domain (K=1 to 3,
early fusion in a junction-centred frame). Frozen before evaluation. A second detector
re-scores final layouts only.

**Arms at equal Q recorded poses (primary Q=32; secondary 64, 128).** Library transfer
with disclosed geometry fill; pole-spread geometry; uniform random (seeds 0/1/2, averaged);
library poles with random pose labels (seeds 0/1/2); static-coverage-ranked shortlist over
the full domain; full domain as a reference outside the budget. Same selector for all:
forward selection on selection-drive AP, one sensor per pole, 4 m spacing, K=2 primary,
K=1 and K=3 secondary. All lists are fixed before any target LiDAR frame is recorded.

**Endpoints.** Vehicle 3D AP@0.5 on evaluation drives (primary); per-arm recall and worst
arm; BEV AP. H1: library minus random. H2: library minus coverage-ranked shortlist.
Both co-primary with Holm correction, minimum effect of interest 1.0 AP point, paired
Wilcoxon signed-rank and junction-level bootstrap intervals. H3: Spearman correlation of
static coverage with AP within junction, and AP lost by choosing on coverage. H4: wall
time to equal AP against the full domain; a saved query is not a saved second.

**Interpretation fixed in advance.** Library beats both controls: the budget claim holds
at a detection endpoint. Library beats random but not the coverage-ranked shortlist: the
library is unnecessary and coverage is the cheap proxy. No difference from random: the
reuse claim ends. Low H3 agreement: the coverage endpoint of the existing manuscript
needs qualification before any submission. Null and failed-gate outcomes are reported.
