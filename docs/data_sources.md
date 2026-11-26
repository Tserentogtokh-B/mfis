# Өгөгдлийн эх сурвалж (автоматаар үүсгэсэн)

> Энэ файлыг `python -m pipelines.common.gen_data_sources` үүсгэнэ — гараар бүү засаарай.
> Үнэн эх: `pipelines/config/datasets.yaml`. «Шалгасан» = хувилбарыг каталогоос баталгаажуулсан.

| Өгөгдөл | Хандах зам | Нарийвчлал | Модуль | Лиценз | Шалгасан |
| --- | --- | --- | --- | --- | --- |
| Sentinel-2 MSI Level-2A (harmonized) | `COPERNICUS/S2_SR_HARMONIZED` | 10 м | m01, m02, m04, m05 | Copernicus Sentinel data terms (free, full and open) | ✔ 2026-11-26 |
| Cloud Score+ for Sentinel-2 (harmonized) | `GOOGLE/CLOUD_SCORE_PLUS/V1/S2_HARMONIZED` | 10 м | m01, m02, m04, m05 | CC BY 4.0 | ✔ 2026-11-26 |
| Sentinel-1 SAR GRD | `COPERNICUS/S1_GRD` | 10 м | m02, m03 | Copernicus Sentinel data terms | ✔ 2026-11-26 |
| Landsat 5/7/8/9 Collection 2 Level-2 | `LANDSAT/LT05/C02/T1_L2`<br>`LANDSAT/LE07/C02/T1_L2`<br>`LANDSAT/LC08/C02/T1_L2`<br>`LANDSAT/LC09/C02/T1_L2` | 30 м | m02 | Public domain (USGS) | ✔ 2026-11-26 |
| Hansen Global Forest Change v1.13 (2000-2025) | `UMD/hansen/global_forest_change_2025_v1_13` | 30 м | m02 | CC BY 4.0 | ✔ 2026-11-26 |
| Drivers of forest loss (WRI/GDM v1.3) | `projects/landandcarbon/assets/wri_gdm_drivers_forest_loss_1km/v1_3_2001_2025` | 1000 м | m02 | CC BY 4.0 | ✔ 2026-11-26 |
| ESA WorldCover 10 m (2020 v100, 2021 v200) | `ESA/WorldCover/v100`<br>`ESA/WorldCover/v200` | 10 м | m01 | CC BY 4.0 | ✔ 2026-11-26 |
| Dynamic World V1 | `GOOGLE/DYNAMICWORLD/V1` | 10 м | m01 | CC BY 4.0 | ✔ 2026-11-26 |
| NASA FIRMS active fire (VIIRS 375 m) | `https://firms.modaps.eosdis.nasa.gov/api/area/csv/{MAP_KEY}/{SOURCE}/{AREA}/{DAYS}/{DATE}` | 375 м | m03 | NASA open data | тодруулах |
| MODIS Burned Area MCD64A1 v6.1 | `MODIS/061/MCD64A1` | 500 м | m03 | NASA open data | ✔ 2026-11-26 |
| ERA5-Land reanalysis | `ECMWF/ERA5_LAND/HOURLY`<br>`ECMWF/ERA5_LAND/DAILY_AGGR` | 0.1° | m03, m04, m05, m06 | Copernicus C3S licence | ✔ 2026-11-26 |
| SoilGrids 2.0 | `https://files.isric.org/soilgrids/latest/data/` | 250 м | m05, m06 | CC BY 4.0 | тодруулах |
| Copernicus DEM GLO-30 (release 2024_1) | `COPERNICUS/DEM/GLO30_2024_1` | 30 м | m01, m02, m03, m04, m05, m06 | Copernicus WorldDEM-30 licence (free; CDSE terms) | ✔ 2026-11-26 |
| GEDI L2A / L4A / L4B | `LARSE/GEDI/GEDI02_A_002_MONTHLY`<br>`LARSE/GEDI/GEDI04_A_002_MONTHLY`<br>`LARSE/GEDI/GEDI04_B_002` | — | m06 | NASA open data | ✔ 2026-11-26 |
| OpenStreetMap (Geofabrik Mongolia extract) | `https://download.geofabrik.de/asia/mongolia-261125-free.shp.zip` | — | m03, m05, basemap | ODbL 1.0 | ✔ 2026-11-26 |
| geoBoundaries Mongolia ADM0-ADM2 (gbOpen) | `https://www.geoboundaries.org/api/current/gbOpen/MNG/{level}/` | — | aoi | ADM0: ODbL 1.0; ADM1: ODbL 1.0; ADM2: CC BY 3.0 IGO | ✔ 2026-11-26 |

## Заавал харуулах эшлэл (§4.3)

- **Sentinel-2 MSI Level-2A (harmonized):** Contains modified Copernicus Sentinel data [{year}].
- **Cloud Score+ for Sentinel-2 (harmonized):** Cloud Score+ (Pasquarella et al., 2023), Google.
- **Sentinel-1 SAR GRD:** Contains modified Copernicus Sentinel data [{year}].
- **Landsat 5/7/8/9 Collection 2 Level-2:** Landsat imagery courtesy of the U.S. Geological Survey.
- **Hansen Global Forest Change v1.13 (2000-2025):** Hansen et al. (2013) Science 342: 850-853; UMD/Google/USGS/NASA.
- **ESA WorldCover 10 m (2020 v100, 2021 v200):** © ESA WorldCover project / Contains modified Copernicus Sentinel data (2020/2021) processed by ESA WorldCover consortium.
- **NASA FIRMS active fire (VIIRS 375 m):** NASA FIRMS (LANCE / EOSDIS).
- **ERA5-Land reanalysis:** ERA5-Land: Copernicus Climate Change Service (C3S).
- **SoilGrids 2.0:** SoilGrids: ISRIC - World Soil Information (CC BY 4.0).
- **Copernicus DEM GLO-30 (release 2024_1):** produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. The organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of the Copernicus WorldDEM-30.
- **OpenStreetMap (Geofabrik Mongolia extract):** © OpenStreetMap contributors (ODbL).
- **geoBoundaries Mongolia ADM0-ADM2 (gbOpen):** Boundaries: geoBoundaries (Runfola et al., 2020); ADM0-1 © OpenStreetMap contributors (ODbL); ADM2 NSO Mongolia / OCHA ROAP (CC BY 3.0 IGO).

## Анхааруулга

- **Sentinel-2 MSI Level-2A (harmonized):** Sentinel-2A operations end 2026-12-31; plan for 2B/2C (~5-day revisit). In Earth Engine the L2A collection is near-empty over the pilot before 2019 (checked 2026-11-26).
- **Landsat 5/7/8/9 Collection 2 Level-2:** Harmonize sensors (OLI vs TM/ETM+) before trend analysis.
- **Hansen Global Forest Change v1.13 (2000-2025):** Stand-replacement loss only. HTTP tiles verified reachable 2026-11-26.
- **ESA WorldCover 10 m (2020 v100, 2021 v200):** Overall accuracy ~77%; labels must be cleaned before training.
- **NASA FIRMS active fire (VIIRS 375 m):** 5,000 transactions per 10 min. Suomi NPP NRT stopped 2026-11-02 (archive only).
- **MODIS Burned Area MCD64A1 v6.1:** Terra/Aqua end 2026-2027 -> historical labels only.
- **ERA5-Land reanalysis:** FWI uses local noon (UTC+8 -> 04:00 UTC; western aimags UTC+7).
- **Copernicus DEM GLO-30 (release 2024_1):** DSM (surface model), not bare-earth. Replaces the deprecated COPERNICUS/DEM/GLO30 (switched 2026-11-26; same bands DEM/EDM/FLM/HEM/WBM).
- **GEDI L2A / L4A / L4B:** Coverage only up to 51.6 N.
- **geoBoundaries Mongolia ADM0-ADM2 (gbOpen):** Licenses read from the geoBoundaries API on 2026-11-26.
