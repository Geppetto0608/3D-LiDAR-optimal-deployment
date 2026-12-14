# Yeongjong east cold-transfer map snapshot

This is a separate, previously unused study window, not an extension of the
original window's targets. The acquisition rule and comparison arms were
written in the [pilot protocol](../../../docs/research/TRC_COLD_TRANSFER_PROTOCOL.md)
before fetching this map. The west boundary is east of the original study's
east boundary (126.5690 vs. 126.5680).

Map data © [OpenStreetMap contributors](https://www.openstreetmap.org/copyright),
available under the [Open Database License](https://opendatacommons.org/licenses/odbl/1-0/).
This snapshot is not subject to the repository's code-use restrictions.
[Original bbox request](https://api.openstreetmap.org/api/0.6/map?bbox=126.5690,37.4875,126.5835,37.5001);
later API responses need not match. The gzip file is the API XML compressed
with `gzip -n`; SHA-256:
`0261d918c5eca857d78944af3fba12d5a79da01d11a5b2e064c3003c7e5dd9ed`.

The cold worker filters this map to at-grade roads and uses the separate
[Incheon facilities data and provenance](../yeongjong_20261202/README.md);
that city-wide ZIP is not duplicated here. Pole locations, critical points
and building extrusions are modeling inputs, not a deployment permission or
measured detector performance. No visibility tables or reference placement
on this window accompany the input.
