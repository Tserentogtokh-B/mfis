# Сан, үйлчилгээний лиценз (CLAUDE.md §11)

Шинэ сан нэмэх бүрт энд бүртгэнэ. Хувилбарыг lock файлаар тогтооно (`uv.lock`, `frontend/package-lock.json`).
GPL үйлчилгээг (PostGIS) зөвхөн тусдаа сервис байдлаар ашиглана; кодтой холихгүй.

## Үйлчилгээ (Docker)

| Үйлчилгээ | Image | Лиценз |
| --- | --- | --- |
| PostgreSQL + PostGIS | `postgis/postgis:17-3.6` | PostgreSQL License + GPL-2.0 (PostGIS, сервис байдлаар) |
| Valkey | `valkey/valkey:8.1-alpine` | BSD-3-Clause |
| TiTiler | `ghcr.io/developmentseed/titiler:2.4.1` | MIT |
| Martin | `ghcr.io/maplibre/martin:1.16.1` | MIT OR Apache-2.0 |
| Python base | `python:3.13.15-slim-trixie` | PSF-2.0; GDAL (MIT), GEOS (LGPL-2.1), PROJ (MIT), Pango (LGPL) системийн сан |
| Node base | `node:24.21-alpine` | MIT |
| Суурь зураг | OpenFreeMap (tiles.openfreemap.org) | Өгөгдөл © OpenStreetMap (ODbL), OpenMapTiles схем |
| Фонт | Noto Sans, Noto Serif Display (Google Fonts, `next/font`) | SIL OFL 1.1 |

## Python (backend)

| Сан | Хувилбар | Лиценз |
| --- | --- | --- |
| django | 5.2.19 | BSD-3-Clause |
| djangorestframework | 3.18.3 | BSD-3-Clause |
| djangorestframework-gis | 1.3.0 | MIT |
| django-filter | 26.2 | BSD-3-Clause |
| django-cors-headers | 4.9.0 | MIT |
| drf-spectacular | 0.30.0 | BSD-3-Clause |
| celery (+ redis) | 5.7.0 (8.2.0) | BSD-3-Clause (MIT) |
| psycopg[binary] | 3.3.9 | LGPL-3.0-only (динамик import; өөрчлөхгүй) |
| gunicorn | 27.0.1 | MIT |
| weasyprint | 70.0 | BSD-3-Clause |
| PyYAML | 6.0.4 | MIT |
| pytest, pytest-django | 9.2.0, 4.14.0 | MIT, BSD-3-Clause |
| mypy, django-stubs, djangorestframework-stubs | 1.19.1, 5.2.9, 3.16.x | MIT |

## Python (pipelines)

| Сан | Хувилбар | Лиценз |
| --- | --- | --- |
| geopandas | 1.2.0 | BSD-3-Clause |
| pyogrio | 0.13.0 | MIT |
| shapely | 2.2.0 | BSD-3-Clause |
| pyproj | 3.8.0 | MIT |
| numpy | 2.5.5 | BSD-3-Clause (+ 0BSD, MIT, Zlib, CC0) |
| pandas | 3.1.1 | BSD-3-Clause |
| rasterio | 1.5.2 | BSD-3-Clause |
| requests | 2.34.2 | Apache-2.0 |
| scikit-learn | 1.9.1 | BSD-3-Clause |
| xgboost | 3.4.1 | Apache-2.0 |
| shap | 0.54.1 | MIT |
| scipy | 1.18.1 | BSD-3-Clause |
| joblib | 1.6.0 | BSD-3-Clause |

## Frontend

Нэмэгдсэн (2026-11-28, бүгд §5.1-д бий): `echarts` 6.1 (Apache-2.0), `echarts-for-react` 3.1 (MIT),
`terra-draw` 1.40 (MIT), `terra-draw-maplibre-gl-adapter` 1.5 (MIT), `@turf/area` 7.4 ба
`@turf/bbox` 7.4 (MIT; `@turf/turf`-ийн модуль багцууд). Өгөгдөл: ESA WorldCover v200 tile
(CC BY 4.0), JRC EFFIS/GWIS-ийн FWI ангийн босго (эшлэлтэй ашиглав).

Нэмэгдсэн (2026-11-29, хэрэглэгчийн зөвшөөрлөөр): `lenis` 1.3.29 (MIT; нүүр хуудасны зөөлөн
гүйлгээ), `motion` 14.14.0 (MIT; React-ийн animation), фонт Noto Serif Display (OFL 1.1). Hero
зураг (Тэрэлж, Мэлхий хад) — хэрэглэгчийн өөрийн/эрхтэй зураг; зургийн одны зургууд нь түүний
хэсгүүд байсан; 2026-11-29-нөөс hero-г Google Gemini-ээр сэргээж 21:9 ба 9:16 хувилбар гаргасан («Gemini-ээр сайжруулсан» гэж тэмдэглэв), зургийн одны 8 зураг бүхэлдээ Gemini-ээр үүсгэсэн («AI-аар үүсгэсэн — бодит газрын зураг биш» гэж тэмдэглэв; эх файл data/reference/gemini/). 3D рельеф:
Copernicus DEM GLO-30 (§4.3-ын мэдэгдэлтэй).


| Сан | Хувилбар | Лиценз |
| --- | --- | --- |
| next | 16.4.6 | MIT |
| react, react-dom | 19.3.0 | MIT |
| maplibre-gl | 6.19.0 | BSD-3-Clause |
| react-map-gl | 8.1.3 | MIT |
| @tanstack/react-query | 5.108.4 | MIT |
| zustand | 5.1.0 | MIT |
| zod | 4.6.7 | MIT |
| next-intl | 4.16.2 | MIT |
| radix-ui (shadcn/ui) | 1.8.1 | MIT |
| cmdk | 1.1.1 | MIT |
| sonner | 2.0.8 | MIT |
| next-themes ¹ | 0.4.6 | MIT |
| lucide-react | 1.81.0 | ISC |
| class-variance-authority | 0.7.1 | Apache-2.0 |
| clsx, tailwind-merge | 2.1.1, 3.7.1 | MIT |
| tailwindcss, tw-animate-css | 4.3.3, 1.4.0 | MIT |
| shadcn (CLI, dev) | 4.23.1 | MIT |
| vitest, @testing-library/*, jsdom (dev) | 5.1.2, …, 31.0.1 | MIT |
| @playwright/test (dev) | 1.65.1 | Apache-2.0 |
| eslint, typescript (dev) | 9.39.5, 5.9.3 | MIT, Apache-2.0 |

¹ shadcn/ui-ийн `Sonner` бүрэлдэхүүн өнгөний горимд хэрэглэдэг; §5.1-ийн жагсаалтад шууд байгаагүй.

## Өгөгдөл — «шилдэг бэлэн шийдэл» (2026-11-30, хэрэглэгчийн баталсан төлөвлөгөө)

| Өгөгдөл | Ашиглалт | Лиценз | Эшлэл / анхааруулга |
| --- | --- | --- | --- |
| AlphaEarth Foundations Satellite Embedding V1 (Google / Google DeepMind) | 01 загвар v2-ийн шинж | CC BY 4.0 | «The AlphaEarth Foundations Satellite Embedding dataset is produced by Google and Google DeepMind.» |
| ETH Global Canopy Height 2020 (Lang нар) | Улсын модны өндрийн давхарга | CC BY 4.0 | Lang, Jetz, Schindler, Wegner — A high-resolution canopy height model of the Earth |
| ESA CCI Above-Ground Biomass v6.0 (Santoro & Cartus) | Улсын биомассын давхарга | ESA CCI нээлттэй өгөгдөл, эшлэх | doi:10.5285/95913ffb6467447ca72c4e9d8cf30501 |
| GABAM 30 м (Long нар 2019) | Улсын шатсан оны давхарга | CC0 1.0 | Remote Sensing 11(5): 489; doi:10.7910/DVN/3CTMKP |

Шинэ код сан нэмэгдээгүй (scikit-learn, xclim, rasterio, earthengine-api стект бий).

**Харуулах зураг (шинжилгээнд ашиглахгүй):** Esri World Imagery — зөвхөн лавлах түүврийн харааны тайлалд суурь зураг; «Imagery © Esri, Maxar, Earthstar Geographics, and the GIS User Community» гэж тэмдэглэнэ (2026-12-01).
