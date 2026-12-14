# Fixed inputs: adaptive roadside pose queries

Guwol, Yeonsu and Wanjeong are three Incheon study windows for the
[adaptive comparison](../../../TR-C/revision_01/ADAPTIVE_PROTOCOL.md).
Map XML snapshots © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
under [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), separately
from the code. [sources.json](sources.json) pins the API request, WGS84 bounds
and compressed SHA-256. Reuse these bytes for reproduction: the live OSM API
can return different versions. The development window is the earlier Songdo
snapshot. Each window uses the [separate Incheon facility inventory](../yeongjong_20261202/README.md).
Inventory points represent possible mounts, not site permissions.

Acquisition only, into a new directory:
`OPENBLAS_NUM_THREADS=1 .venv/bin/python -B trc_adaptive_query.py --acquire --data NEW_DIRECTORY`.
