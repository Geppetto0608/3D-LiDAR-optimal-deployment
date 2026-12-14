# Incheon spatial replication inputs

Map XML snapshots © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
licensed under the [Open Database License 1.0](https://opendatacommons.org/licenses/odbl/1-0/),
not the repository code license. [sources.json](sources.json) records the exact API requests,
bounding boxes and SHA-256 of the compressed snapshots. Re-downloading is not
expected to reproduce historical OSM bytes. The four fixed extents are in the
[study protocol](../../../docs/research/TRC_SPATIAL_TRANSFER_PROTOCOL.md).
Use archived bytes for replication. No target masks, costs or solutions here.
The evaluator also uses the [separate Incheon facility inventory](../yeongjong_20261202/README.md);
an inventoried facility is not evidence of permission to mount a sensor.

Acquisition command for a **fresh** directory:
`python scripts/acquire_spatial_windows.py NEW_DIRECTORY`.
