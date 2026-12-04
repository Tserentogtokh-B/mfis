# MFIS — сайжруулах гарын авлага (2026-12-01)

Энэ баримт нь модуль бүрийг **кодын хаана, юу хийж** сайжруулахыг тайлбарлана. Одоогийн тоо
`docs/accuracy_report.md`-д, аргууд `docs/methods.md`-д байна. Бүх Python-ыг Docker-т ажиллуулна
(`CLAUDE.md` §14, Windows).

## 0. Ажлын дүрэм (бүх модульд)

- **Шалгалтын өгөгдлөөр хэзээ ч сургахгүй.**
  - Лавлах түүврийг (`data/reference/m01/reference_2025`, `national_2025`) зөвхөн үнэлгээнд хэрэглэнэ.
  - Сургах бол блок CV-ээр үнэлнэ (`m01_national.py`-ийн жишээ), эсвэл тусдаа шалгалтын багц тэмдэглэнэ.
- **Санамсаргүй пиксел хуваалт хориотой.** `GroupKFold` + блок (10 км пилот, 50 км улс).
- **Талбай, нарийвчлалыг давхаргын жингээр тооцно** (Olofsson / Stehman):
  - `pipelines/validation/m01_accuracy.py` (`stehman_classes`);
  - `pipelines/models/m01_national.py` (`scores`, `stratified_ratio`).
- **Солих дүрэм:** шинэ загвар эсвэл бүтээгдэхүүнийг хуучинтай ижил цэг дээр хосолж харьцуулна (`paired_gain`). 95% CI > 0 бол л солино.
- **Тоо бүр** нэгж, CI, итгэлийн түвшин, эх сурвалжтай. Шинэ текст `frontend/messages/mn.json` ба `en.json`-д.
- **Дуусгахын өмнө:** pytest, mypy, ruff, tsc, eslint, vitest, CI ногоон (§12).

```powershell
docker compose run --rm --no-deps pipelines sh -c "mypy pipelines --config-file pipelines/pyproject.toml && python -m pytest pipelines/tests -q"
```

```powershell
docker compose exec backend sh -c "python -m pytest -q && mypy ."
```

```powershell
cd frontend; npx tsc --noEmit -p .; npx eslint .; npx vitest run
```

## 1. Хэдэн шошго хэрэгтэй вэ?

Одоогийн байдал: улсын 600 хүний шошгоор сургасан загварын PA 73.8% (CI 52–96%), F1 0.820
(`model_cv.json`). Хоёр өөр асуудал байгаа бөгөөд тус бүрт өөр шошго хэрэгтэй:

| Зорилго | Юу тэмдэглэх | Хэдэн цэг (зөвлөмж) | Яагаад |
| --- | --- | --- | --- |
| Загварыг сайжруулах (сургалт) | Хүнд хэсгээс: «холимог», «ойгоос ≤ 3 км» давхарга, загвар эргэлзсэн цэг (магадлал 0.3–0.7) | +400–600, нийт ~1,000–1,200 | Алдаа ойн зах, сийрэг шинэсэнд төвлөрдөг. Энгийн ой, говийн цэг загварт бараг юу ч нэмэхгүй |
| Үнэлгээг нарийсгах (шалгалт) | Шинэ санамсаргүй давхарласан түүвэр, ялангуяа «алслагдсан» давхарга | +150 алслагдсанд; бие даасан эцсийн шалгалтад ~200 | Ойн талбайн CI-ийн ихэнх нь 114 сая га-гийн алслагдсан давхаргаас (50-аас 1 цэг ой) ирдэг |

**Хэдэн цэг хангалттай вэ гэдгийг таамаглалгүйгээр хэмжих арга** — learning curve:

1. `m01_national.py`-д сургалтын хэсгээс 25, 50, 75, 100%-ийг авч блок CV-ийн PA ба F1-ийг зурдаг функц нэмнэ.
   - Давталт бүрт ижил блок хуваалт, ижил seed ашиглана.
2. Муруй 75% → 100% хооронд тэгширч байвал шошго нэмэх нь бага үр ашигтай. Өсөөд байвал нэмнэ.
3. **Хүнд цэгийн сургалтын багц (хийгдсэн, 2026-12-04):**
   - `python -m pipelines.validation.national_sample --train` 400 цэг сугалсан (`national_2025_train/`, T-дугаартай).
     Блок CV-ийн 68 алдааны 47 нь mixed давхаргад, орхигдсон ойн ихэнх нь near давхаргад байсан тул mixed 250, near 150 цэг авсан.
   - Лавлах цэгээс ≥ 1 км зайтай. Зөвхөн сургалтад ашиглана, нэг тэмдэглэгч хангалттай.
   - Тэмдэглэх хуудсанд «Улсын загварын сургалтын цэг» багц. Тэмдэглэсний дараа:
     `manage.py export_reference_labels --set m01-national-train` →
     `python -m pipelines.models.m01_national` (embedding татахад GEE хэрэгтэй).
   - Блок CV-д сургалтын цэгийг зөвхөн тестлэгдэж буй блокоос гадуур нэмнэ. Тайлан нь `with_training_labels.vs_reference_only`
     (хосолсон ΔOA, CI) — CI > 0 бол л шинэ загварыг авна.
4. **Сургалт ба шалгалтын шошгыг тусад нь** хадгална: шалгалтын 600 цэгийг сургалтад нэмбэл блок CV-ээр л үнэлнэ.

Зөрүүтэй 28 цэгийг эхлээд хамт шийдэнэ: тэмдэглэх хуудасны «Улсын түүвэр — зөрүүг хамт шийдэх» багц
(`national_labels.py --resolve-set`), дараа нь `export_reference_labels --set m01-national-resolve` →
`national_accuracy.py`. Нөлөө нь маш их (accuracy_report «28 зөрүүтэй цэгийн нөлөө»). Нээлттэй зөрүүгүй болбол итгэл «Өндөр».

Туршилтын бүсийн 40 зөрүүг «Туршилтын бүс — зөрүүг хамт шийдэх» (`m01-resolve`) багцаар мөн адил шийднэ. Дараалал:

1. `export_reference_labels --set m01-resolve`
2. `python -m pipelines.validation.national_labels --pilot` (`consensus.csv` бичнэ)
3. `mfis.yaml`-д `m01_mapping.reference.interpreters: 2`
4. `python -m pipelines.validation.m01_accuracy` → `manage.py load_models`

## 2. Модуль 01 — Ойн зураглал (хамгийн чухал)

**Файлууд:**
- `pipelines/models/m01_gee.py` — шинж: S2 улирал, индекс, рельеф, embedding.
- `m01_train.py` — туршилтын бүсийн RF, мөнгөн шошго.
- `m01_predict.py` — пилот зураг.
- `m01_embedding.py` — шинжийн хувилбаруудыг харьцуулах.
- `m01_national.py` — улсын загвар, блок CV.
- `pipelines/validation/m01_accuracy.py`, `national_sample.py`, `national_accuracy.py`.

**Хийх ажил:**

1. **Улсын ойн зураг v3 гаргах:**
   - Шинэ функцээр GEE дотор `ee.Classifier.smileRandomForest(500)`-ийг 600 цэгийн embedding (`national_2025/embedding_2025.csv`)-ээр сургана.
   - Улсын 30 м EPSG:6933 торонд (`pipelines/layers/national.py`-ийн `national_grid`) uint8 ойн магадлал (0–100) болгон `pipelines/gee/download.py`-ийн `download()`-оор татна (`encode` параметрээр, санах ой бага).
   - **Эхлээд нэг хэсгийг профайлдана**; `m01_predict.py --profile`-ийн загвар. Сарын квот 150 EECU-цаг.
   - COG: `national/forest_v3_2025.tif`; `LayerRecord`-ыг `global_products.py`-ийн загвараар бүртгэнэ.
2. **Түймрийн дохио ба улсын тоонд холбох:**
   - `pipelines/ingest/firms.py`-ийн `forest_at()` болон `pipelines/ingest/fire_alerts.py`-ийн `near_forest_at()` нь `national/tree_cover_2021.tif`-ийг уншдаг. Замыг config-д (`mfis.yaml`) гаргаж v3 руу шилжүүлнэ.
   - Дараа нь `firms --reclassify` → `manage.py load_fires`.
   - Аймаг, сумын статистикийг `pipelines/layers/national.py`-ийн `zone_sums`-аар дахин тооцно.
3. **Шинж нэмэх:** S2 улирлын шинжийг (`m01_gee.s2_features_at`) 600 цэг дээр нэмж харьцуулна. Пилотод S2 + embedding нь embedding-ээс +0.2 пункт.
   - Шинэсийг ялгахад намрын NDVI уналт хамгийн тустай.
4. **Модны зүйлийн зураг (§7.2):**
   - Шошго хэрэгтэй: Ойн газрын ой зохион байгуулалтын зураг, эсвэл ҮОТ-ны талбай.
   - Арга: S2 фенологийн цуваа + RF (Сэлэнгэ/Төвийн 2026 оны судалгаа, OA 96%, *Quaestiones Geographicae*).
   - Шинэ `m01_species.py`, анги бүрийн F1.
5. **U-Net (§7.2 шат 2):** зөвхөн RF-ээс CI-аар илүү гарвал. 600 цэг хангалтгүй; полигон шошго хэрэгтэй.

## 3. Түймрийн дохио (03-ын нэг хэсэг)

**Файлууд:**
- `pipelines/ingest/static_sources.py` — үйлдвэрийн маск.
- `pipelines/ingest/fire_alerts.py` — анги, бөөгнөрөл.
- `pipelines/live/run.py` — шууд урсгал.
- `backend/apps/fires/` — `views.py` (`FireLiveView` анхдагчаар зөвхөн ой), `models.py`.
- `frontend/components/map/live-fires.tsx`.

**Хийх ажил:**
1. **Дохионы нарийвчлал (UA) хэмжих:** шинэ `pipelines/validation/fire_check.py` бичнэ (тохиргоо `mfis.yaml: fire_check`-д бэлэн).
   - `firms_national.csv`-ээс 2019–2025 оны `event_key`-ээр үйл явдлуудыг давхаргаар түүвэрлэнэ: ойд, том түймэр, ойн ойролцоо, маскласан нүд.
   - `pipelines/validation/chips.py`-ийн `Chip`-ээр түймрийн өмнөх ба дараах SWIR зураг (`SWIR_COLOUR`) гаргана.
   - `data/reference/m03/fire_check/`-д `key.csv`, `public.json` (`info`: first, last, detections) бичнэ.
   - Хуудас бэлэн: `m03-fires` багц, хариулт b/n/i/x.
2. **OSM маск:** Geofabrik Mongolia-г татаж (`mfis.yaml: static_sources.osm_tags`), уурхай, станцын полигоныг `static_cells`-д нэмнэ. GDAL-ийн OSM драйвер rasterio/pyogrio-д бий.
3. **UI:**
   - `live-fires.tsx`-д «Бусад илрэл» сонголт нэмнэ: `api.ts`-ийн `fires/live`-д `all=1` дамжуулж, `alert_class`-аар саарал өнгө.
   - Үйл явдлын жагсаалт ба «том түймэр» (`event_pixels ≥ 4`) тэмдэглэгээ.
4. **ОБЕГ-ын бүртгэл** ирвэл илрүүлэх хувийг (recall) аймаг, оноор тооцно.

## 4. Модуль 02 — Өөрчлөлт

**Файлууд:** `pipelines/layers/m02_layers.py` (LandTrendr, хүнд байдал + RBR), `pipelines/gee/landtrendr.py`,
`landsat_c2.py`, `global_products.py` (GABAM).

**Хийх ажил:**
1. **Лавлах түүвэр (зорилт UA, PA ≥ 0.70):**
   - LandTrendr/Hansen ангиар давхарласан түүврийг `national_sample.py`-ийн загвараар үүсгэнэ.
   - Шинэ багц `m02` (хариулт: хорогдол / хорогдолгүй / доройтол).
2. **Шатсан талбайн хил:**
   - `fire_alerts.cluster()`-ийн үйл явдал бүрийн хүрээнд Landsat/S2 RBR (`m02_layers.rbr`) босгоор полигон гаргана; MMU 5 га (MTBS/EFFIS).
   - Улсын хэмжээнд `MODIS/061/MCD64A1`-ийг вектор болгоно.
3. **OPERA DIST-ANN доройтол:**
   - GEE ID `OPERA/DIST/L3_DIST-ANN-HLS/V1` (2023–2024). `datasets.yaml`-д нэмж `verify_catalog`-оор шалгана.
   - `VEG-DIST-STATUS` 6, 8, 10 ангийг ойн маскаар хязгаарлана.
4. **Түймрийн дараах сэргэлт:**
   - `landtrendr.nbr_series`-ийн жилийн NBR-ээс сэргэх хүртэлх жил: 80%, RR = (NBR₍ₜ₎ − NBR_дараа)/(NBR_өмнө − NBR_дараа).
   - Хүнд байдлын COG тус бүрээр.
5. **CBI хээрийн хэмжилт** хийвэл RBR-ийн ангийн босгыг тохируулна (`methods.md` 2.5).

## 5. Модуль 03 — Түймрийн эрсдэл (зорилт хангаагүй)

**Файлууд:** `pipelines/models/m03_samples.py`, `m03_features.py`, `m03_train.py`, `m03_predict.py`,
`pipelines/features/fwi.py`, `fwi_national.py`.

**Хийх ажил:**
1. **Шошго цэвэрлэх:**
   - Сургалтын түймрийн цэгт `alert_class == "forest"`-ийг ашиглаж, үйлдвэрийн нүдийг хасна.
   - Нэг үйл явдлыг нэг цэг болгоно (`event_key`). Одоо нэг том түймэр олон цэг болж давамгайлдаг.
2. **Өдрийн аюулын загвар (Mesogeos-ийн хэлбэр):**
   - Өдөр тутмын FWI + NDMI + хүний хүчин зүйл (замаас зай: OSM).
   - Цаг хугацааны holdout 2024–2026; блок CV.
3. Зорилт (AUC ≥ 0.80) хүрэхгүй бол FWI-ийн ангид суурилсан аюулыг үлдээж, загварыг UI-аас ил тод хасна. Одоо улаан анхааруулгатай.

## 6. Модуль 04 — Эрүүл мэнд

**Файлууд:** `pipelines/layers/m04_health.py` (NDVI/NDMI z-оноо, Theil–Sen).

**Хийх ажил:**
1. Ойн газрын хортон шавжийн тэмцлийн полигоноор давхцал ба худал дохиоллын хувийг тооцно (§8).
2. NDMI-ийн z-оноог «гангийн стресс» карт болгоно (`backend/apps/analysis/summary.py`, `module-card.tsx`).

## 7. Модуль 05 — Нөхөн сэргээлт (хойшлуулсан)

AHP жин, fuzzy босго, модны зүйлийн зураг хэрэгтэй (`CLAUDE.md` §7.6, §14). Тэрбум модын тариалангийн
амьдралтаар Spearman ρ-ээр шалгана.

## 8. Модуль 06 — Биомасс, нүүрстөрөгч

**Файлууд:** `pipelines/models/m06_agb.py` (GEDI L4A + S2 XGBoost, Monte Carlo), `pipelines/validation/global_checks.py`.

**Хийх ажил:**
1. ҮОТ-ны нэгтгэсэн дүн (forest-atlas.gov.mn, «Биомасс», «Ургаа модны нөөц») эсвэл талбайн өгөгдөлтэй аймгаар харьцуулна.
   - Энэ нь CCI (GEDI-гийн ~50%) ба m06-ийн аль нь зөвийг шийднэ.
2. BGB-д IPCC R-ийг батлах (§14), дараа нь `C = (AGB+BGB)·CF`.
3. Хойд хэсэг (51.6°N-ээс хойш GEDI байхгүй) — тооллогын талбайгаар засна.

## 9. Модуль 07 — PDF тайлан

`backend/apps/reports/` (`rules.py` — дүрэм, `texts.py`). Шинэ үр дүн (улсын ойн загвар, дохионы UA) гармагц
арга зүйн хэсэгт нэмнэ.

## 10. Шинэ давхарга вэбэд нэмэх (бүх модульд ижил)

1. Pipeline: COG бичих (`pipelines/layers/cog.py: write_cog`) → `LayerRecord` → `update_manifest`.
2. Backend:

   ```powershell
   docker compose exec backend python manage.py load_layers
   ```

3. Frontend:
   - `frontend/lib/catalog.ts`-д slug, модуль;
   - `messages/mn.json` ба `en.json`-ийн `layers.items`-д нэр, тайлбар;
   - legend нь `legend_json`-оос (`raster-layers.tsx`).
4. Эх сурвалж, лиценз: `pipelines/config/datasets.yaml`, `docs/licenses.md`.

## 11. Таны гараар хийх өгөгдлийн ажил

- 28 зөрүүтэй цэгийг шийдэх.
- Сургалтын шинэ багц: 400–600 цэг, хүнд хэсгээс.
- Бие даасан шалгалт: ~200 цэг.
- Түймрийн дохионы шалгалт: ~200 үйл явдал.
- Ойн газраас: ойн сангийн хил, ҮОТ-ны координат, хортон шавжийн полигон.
- ОБЕГ-аас: түймрийн бүртгэл.
- Хээрт: 20–30 дохиог шалгах, CBI хэмжилт.
