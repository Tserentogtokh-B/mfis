# data/

Large data is **not** committed (see `.gitignore`); pipelines regenerate it.

| Folder | Contents | In git |
| --- | --- | --- |
| `aoi/` | Pilot AOI + admin-unit search layer | `pilot.geojson`, `admin_units.geojson`, `pilot_candidates.csv` |
| `cog/` | Cloud-Optimized GeoTIFFs served by TiTiler | no |
| `reference/` | Cached third-party downloads (geoBoundaries, Hansen tiles, OSM names) | no |
