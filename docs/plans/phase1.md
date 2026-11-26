# 1-р үе шат — Өгөгдлийн урсгал (7 хоног 3–5)

**Хүлээн авах шалгуур (§12):** давхарга бүр TiTiler-ээр legend, attribution-тай харагдана;
`docs/data_sources.md` автоматаар үүснэ (✔ 0-р үед хийгдсэн); pipeline дахин ажиллахад ижил үр дүн.

| # | Ажил | Түлхүүр | Төлөв |
| --- | --- | --- | --- |
| 1a | Hansen v1.13 `lossyear`, `treecover2000` → AOI-р тайрах → EPSG:32649 COG → `layer` бүртгэл → самбарт «Ой хорогдсон он» (оны гулсуураар шүүнэ) | шаардлагагүй (HTTP tile) | ✔ 2026-11-26 |
| 1b | Copernicus DEM GLO-30 → өндөр, налуу, хараас, hillshade COG | GEE (эсвэл AWS Open Data — зөвшөөрөл асууна) | хүлээгдэж буй |
| 1c | Sentinel-2 улирлын медиан композит 2017–2025 (CS+ ≥ 0.6, `n_obs`), индексүүд | **GEE** | таны эрх хэрэгтэй |
| 1d | FIRMS VIIRS NOAA-20/21 (NRT + SP архив) → `fire_event` (ойн маскаар `in_forest`) | **FIRMS MAP_KEY** | таны түлхүүр хэрэгтэй |
| 1e | ERA5-Land цаг тутмын (04:00 UTC) → өдрийн FWI оролт | **GEE** | таны эрх хэрэгтэй |
| 1f | Давтагдах чадвар: кэш, checksum manifest (sha256 ижил гарсныг шалгасан) | — | ✔ 1a-д |

Шалгалт: `pytest` (tile нэрлэлт, тайралт, COG валид — `rio cogeo validate`), TiTiler `/cog/info`,
Playwright: давхаргыг асаахад legend + attribution харагдана.
