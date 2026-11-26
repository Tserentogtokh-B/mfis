# Арга зүй (methods)

Томьёо бүр дугаартай; код нь энэ дугаараар холбогдоно. Тогтмолууд `pipelines/config/mfis.yaml`-д.

## 0. Туршилтын бүс сонгох (0-р үе)

**(0.1) Сумын ойн хувь** — Hansen GFC v1.13 `treecover2000` (30 м) дээр, 3 дахин сийрэгжүүлсэн
(~90 м) түүврээр:

```latex
f_s = \frac{\sum_{p \in s} \cos(\varphi_p)\,\mathbb{1}[\mathrm{tc}_p \ge \tau]}{\sum_{p \in s} \cos(\varphi_p)},\qquad \tau = 10\%
```

φ — пикселийн өргөрөг (географ торонд пикселийн талбай cos φ-тэй пропорциональ). τ = 10% нь FAO
FRA-ийн ойн тодорхойлолт; Hansen нь Сибирийн шинэсний сийрэг титмийг дутуу үнэлдэг тул 30% босго
Монголын ойн ихэнхийг алгасдаг (Дадал: 30%-д 5.6%, 10%-д 14.6%).

**(0.2) Сонголт** — Хэнтийн сумдын залгаа (100 м хүлцэлтэй хил) бүх хослолоос (≤ 5 сум), талбай нь
`target × [0.8, 1.3]` мужид орох, `Σ A_s f_s` хамгийн их байхыг сонгоно. Код:
`pipelines/aoi/make_pilot_aoi.py::select_sums`. Үр дүн: Батширээт + Биндэр, 12,438 км².

**(0.3) Талбай** — бүх талбайг тэнцүү талбайт EPSG:6933-д: PostGIS `ST_Area(ST_Transform(g, 6933))`
(API), geopandas `to_crs(6933).area` (pipelines). Хоёр аргын зөрүү < 0.01%.

## 0b. Hansen лавлах давхарга (1-р үе, 1a)

**(0.4)** `lossyear` (1–25 = 2001–2025) tile-уудыг AOI-ийн хүрээгээр (±0.01°) mosaic хийж, EPSG:32649
рүү 30 м-т **nearest** аргаар хөрвүүлнэ (ангилал утга тул интерполяци хийхгүй), AOI-ээс гадуур 0.
Deflate COG, 512 блок, nearest overview (2–16). Дахин ажиллуулахад sha256 ижил (`data/cog/layers.json`).
Самбарт оны гулсуураар `утга ≤ он − 2000` нөхцөлөөр шүүнэ (TiTiler дискрет colormap). Пиксел тоолсон
талбайг тайлагнахгүй (§7.8).

## 0c. Рельеф (1-р үе, 1b)

**(0.5)** Copernicus DEM GLO-30 (2024_1 хувилбар, `COPERNICUS/DEM/GLO30_2024_1`)-ийн tile-уудыг mosaic хийж, AOI-ийн нэгдсэн тор
(`pipelines/common/grid.py::grid_for`, EPSG:32649, 30 м, 300 м хүрээ) руу **bilinear** аргаар
хөрвүүлнэ. `ee.Terrain`: налуу (°), хараас → sin/cos, hillshade (азимут 315°, өндөр 45°;
`mfis.yaml: terrain`). Feature stack: `data/features/terrain_glo30.tif`
(`elevation_m, slope_deg, aspect_sin, aspect_cos`). GLO-30 бол гадаргуун загвар (DSM) — мод,
барилгын өндрийг агуулна. Татахдаа `ee.data.computePixels`-ээр 1024 px хэсэгчлэн, хэсэг бүрийг
кэшлэнэ (§11); дахин ажиллуулахад тооцоо хийгдэхгүй, sha256 ижил. TPI, нарны тусгалын индексийн
параметр — тодруулах (2-р үе).

## 1. Суурь боловсруулалт (§7.1)

- Cloud Score+ `cs ≥ 0.6` (`linkCollection`-оор дүрс бүрт холбоно); цасыг SCL анги 11-ээр хасна.
- Улирлын медиан композит: хавар 05-01–06-15, зун 06-16–08-31, намар 09-01–10-10 (төгсгөл
  багтана); `n_obs` = пиксел бүрийн цэвэр ажиглалтын тоо. Код: `pipelines/gee/s2.py`.
- **Хүртээмж (2026-11-26 шалгасан, `pipelines.gee.s2_availability`):** GEE-ийн
  `S2_SR_HARMONIZED` пилот бүсэд 2017–2018 онд улиралд 3–15 дүрстэй (цэвэр ажиглалтын медиан
  0–3) тул S2 композит **2019 оноос** эхэлнэ. 2019–2025: улиралд 82–218 дүрс, медиан 5–12.
- **Үзүүлэх давхарга (1c):** зуны NDVI жил бүр 30 м (Earth Engine 10 м оролтыг дунджаар
  нэгтгээд композитлоно), int16 = NDVI × 10000, 2-р суваг `n_obs`; 2025 оны зуны бодит өнгө
  10 м, B4/B3/B2 тусгалыг 0–0.3 → 1–255 шугаман сунгалт (`mfis.yaml: preprocess`).
  Загварын бүрэн нарийвчлалтай шинж чанар GEE дотроо үлдэнэ (2-р үе).
- **EECU (profiling):** зуны NDVI + n_obs 30 м ≈ 1.8 EECU-цаг/жил; RGB 10 м ≈ 10.6 EECU-цаг.

**(1.1–1.6) Индекс:**

```latex
\mathrm{NDVI}=\frac{B8-B4}{B8+B4},\ \mathrm{NDMI}=\frac{B8-B11}{B8+B11},\ \mathrm{NBR}=\frac{B8A-B12}{B8A+B12},\ \mathrm{NDRE}=\frac{B8A-B5}{B8A+B5}
```

```latex
\mathrm{EVI}=2.5\,\frac{B8-B4}{B8+6B4-7.5B2+1},\qquad \mathrm{dNBR}=\mathrm{NBR}_{\text{өмнө}}-\mathrm{NBR}_{\text{дараа}}
```

## 2. Модуль 02 — dNBR анги (§7.3, Key & Benson 2006)

**(2.1)** dNBR < 0.10 шатаагүй; 0.10–0.27 бага; 0.27–0.44 дунд-бага; 0.44–0.66 дунд-өндөр; ≥ 0.66 өндөр.
Код: `mfis.yaml: m02_change.dnbr_classes`, `frontend/lib/palettes.ts: DNBR_SEVERITY`.

**(2.2) LandTrendr параметр:** `mfis.yaml: m02_change.landtrendr` (§7.3-тай яг ижил; тест:
`pipelines/tests/test_config.py`).

## 3. Модуль 03 — эрсдэл (§7.4)

**(3.1)** `p(түймэр | x) = σ(f(x))`, XGBoost `binary:logistic`; калибраци isotonic/Platt; 5 квантиль анги.
Цаг хугацааны holdout: сургалт 2012–2023, шалгалт 2024–2026.

## 4. Талбайгаар жинлэсэн үнэлгээ (§7.8, Olofsson нар 2014)

```latex
\hat p_{ij}=W_i\frac{n_{ij}}{n_{i\cdot}},\quad \hat A_j=A\sum_i \hat p_{ij},\quad 95\%\ \mathrm{CI}: \hat A_j \pm 1.96\,A\,S(\hat p_{\cdot j})
```

Хэрэгжүүлэлт: 2-р үе шатанд `pipelines/validation/area_estimation.py`.

## 5. Баталгаажуулалт (§8)

10 × 10 км орон зайн блок, `GroupKFold(k=5)`, seed `20261126` (`mfis.yaml: validation`).
Санамсаргүй пиксел хуваалт хориотой.
