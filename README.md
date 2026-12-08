# MFIS — Mongolian Forest Intelligence System

Монгол орны ойн нөөц, өөрчлөлт, эрсдлийг хиймэл дагуулын зураг, ГМС, хиймэл оюун ухаанаар
шинжилж, шийдвэр гаргалтыг дэмжих 2D геоорон зайн самбар. FOREST200 хичээлийн төсөл.

> Энэ нь шийдвэр дэмжих төсөл бөгөөд албан ёсны ой зохион байгуулалтын төлөвлөгөө биш.

Бүрэн техникийн даалгавар: [CLAUDE.md](CLAUDE.md). Багийн үүрэг: [docs/team.md](docs/team.md).

## 30 минутад асаах

### 1. Шаардлага

| Хэрэгсэл | Хувилбар | Тайлбар |
| --- | --- | --- |
| Docker Desktop | 4.x (Compose v2+) | Бүх Python үйлчилгээ Linux контейнерт ажиллана |
| Git | 2.4x+ | |
| Node.js | 24 LTS | Зөвхөн frontend-ийг хост дээр хөгжүүлэх үед |

Windows дээр: Smart App Control / Application Control идэвхтэй бол гарын үсэггүй Python
DLL-уудыг хориглодог. Тиймээс Python-ыг **хост дээр суулгах шаардлагагүй** — бүгд Docker-т.

### 2. Татаж, асаах (нэг команд)

```powershell
git clone <repo-url> mfis
cd mfis
docker compose up -d --build --wait
```

Анх удаа image татах, бүтээхэд 5–10 минут. Дараа нь:

| Үйлчилгээ | Хаяг |
| --- | --- |
| Нүүр хуудас (Next.js) | http://localhost:3000 |
| Самбар | http://localhost:3000/mn/dashboard |
| REST API | http://localhost:8100/api/v1/health |
| API баримт (OpenAPI) | http://localhost:8100/api/docs/ |
| TiTiler (растр хавтан) | http://localhost:8101/docs |
| Martin (вектор хавтан) | http://localhost:8102/catalog |
| PostGIS | `localhost:55432` (mfis / mfis_local_dev) |

Портыг `.env`-д өөрчилнө (`.env.example`-ийг хуулна). Бүх утга аюулгүй анхдагчтай тул `.env`
заавал биш.

### 3. Шалгах

```powershell
docker compose ps
```

7 үйлчилгээ бүгд `healthy` байх ёстой. Самбарт Хэнтийн туршилтын бүс (Батширээт + Биндэр сум)
ногоон хүрээгээр харагдана.

## Хөгжүүлэлт

### Тест, чанарын шалгалт

```powershell
# Python (контейнерт)
docker compose run --rm --no-deps -e MFIS_RUN_MIGRATIONS=0 backend sh -c "mypy . && pytest -q"
docker compose run --rm pipelines sh -c "cd /app && pytest -q pipelines && mypy pipelines --config-file pipelines/pyproject.toml"

# Ruff (хост, uv-ээр)
uvx ruff check backend pipelines
uvx ruff format backend pipelines

# Frontend (хост)
cd frontend
npm ci
npm run lint
npm run typecheck
npm test
$env:PW_CHANNEL = "msedge"; npm run test:e2e   # Windows: гарын үсэгтэй Edge
```

Git hook: `uvx pre-commit install`. Windows Application Control заримдаа `check-json`,
`detect-private-key` hook-ийн Python орчныг хаадаг; тэр үед
`$env:SKIP = "check-json,detect-private-key"; git commit ...` — эдгээр шалгалт CI-д (Linux)
заавал ажилладаг.

### Frontend-ийг хост дээр хурдан хөгжүүлэх

```powershell
docker compose stop frontend
cd frontend; npm run dev
```

### Давхарга бүтээх (Hansen лавлах)

```powershell
docker compose run --rm pipelines python -m pipelines.layers.hansen_layers
docker compose exec backend python manage.py load_layers
```

### Модуль 01–03 (2-р үе шат)

Бүх алхам кэштэй: дахин ажиллуулахад GEE-г дахин тооцохгүй. Загварын картад кодын хувилбар
бичигдэхийн тулд эхлээд `$env:MFIS_GIT_COMMIT = git rev-parse --short HEAD`.

```powershell
# 01 ой/ой бус: мөнгөн шошго + RF + 10 км блок CV, дараа нь 30 м газрын зураг, лавлах түүвэр
docker compose run --rm pipelines python -m pipelines.models.m01_train
docker compose run --rm pipelines python -m pipelines.models.m01_predict
docker compose run --rm pipelines python -m pipelines.validation.reference_sample
# 2 хүн тэмдэглэсний дараа (docs/reference_protocol.md): нарийвчлал, талбай ± 95% CI
docker compose run --rm pipelines python -m pipelines.validation.m01_accuracy
docker compose run --rm pipelines python -m pipelines.models.registry
# 02 өөрчлөлт: dNBR хүнд байдал, LandTrendr эвдрэлийн он
docker compose run --rm pipelines python -m pipelines.layers.m02_layers severity
docker compose run --rm pipelines python -m pipelines.layers.m02_layers disturbance
# 03 эрсдэл: сургалтын бүс (Хэнтий, Сэлэнгэ, Төв) — FIRMS, OSM зай, GEE түүвэр, XGBoost
# (газрын зургийг зөвхөн шалгалт санамсаргүйгээс илүү гарвал нийтэлнэ)
docker compose run --rm pipelines python -m pipelines.ingest.firms --region m03
docker compose run --rm pipelines python -m pipelines.ingest.osm
docker compose run --rm pipelines python -m pipelines.ingest.osm --region m03
docker compose run --rm pipelines python -m pipelines.models.m03_region
docker compose run --rm pipelines python -m pipelines.models.m03_train
docker compose run --rm pipelines python -m pipelines.models.m03_predict
# 04 эрүүл мэнд: NDVI/NDMI аномали (z), NDVI-ийн чиг хандлага
docker compose run --rm pipelines python -m pipelines.layers.m04_health health
docker compose run --rm pipelines python -m pipelines.layers.m04_health trend
# 06 биомасс: GEDI L4A + S2 XGBoost, 30 м газрын зураг
docker compose run --rm pipelines python -m pipelines.models.m06_agb
# Улсын хэмжээ (GEE-гүй): WorldCover модны бүрхэвч + Hansen хорогдол, аймаг/сумын статистик
docker compose run --rm pipelines python -m pipelines.layers.national
# Улсын FIRMS архив (2012–), ой = WorldCover-ийн 375 м мөрийн ≥ 50%
docker compose run --rm pipelines python -m pipelines.ingest.firms --region national
# Улсын өдөр тутмын FWI (ERA5-Land, EFFIS/GWIS анги) ба туршилтын бүсийн өдрийн адгийн анги
docker compose run --rm pipelines python -m pipelines.features.fwi_national
# API-д бүртгэх
docker compose exec backend sh -c "python manage.py load_layers && python manage.py load_models && python manage.py load_national_stats && python manage.py load_fires --replace"
```

### Шууд шинэчлэл (scheduler)

`docker compose up` нь `scheduler` үйлчилгээг (pipelines image) хамт асаана: 15 мин тутам NASA
FIRMS VIIRS NRT (NOAA-20/21), өдөр бүр 06:00 UTC-ээс хойш FWI. `.env`-д `FIRMS_MAP_KEY`, GEE-ийн
нэвтрэлт (`.secrets/earthengine`) хэрэгтэй; байхгүй бол төлөв `/api/v1/fires/status`-д «тасарсан»
гэж харагдана. Worker-ийн beat 2 мин тутам шинэ илрэлийг ачаална.

### Туршилтын бүсийг дахин үүсгэх / солих

```powershell
docker compose run --rm pipelines python -m pipelines.aoi.make_pilot_aoi --aimag Khentii --target-km2 10000
docker compose restart backend
```

Арга: [data/aoi/README.md](data/aoi/README.md). Код өөрчлөхгүйгээр өөр аймаг сонгож болно.

## Бүтэц

```text
backend/     Django + DRF + GeoDjango API, Celery worker (apps: aoi, layers, analysis, reports, fires)
frontend/    Next.js 16 + MapLibre + shadcn/ui самбар (mn/en)
pipelines/   Python ETL, шинж чанар, загвар, баталгаажуулалт; config/datasets.yaml, config/mfis.yaml
infra/       Martin тохиргоо
data/        aoi/ (git-д), cog/, reference/ (git-гүй)
docs/        methods, data_sources (автомат), licenses, accuracy_report, model_cards, requests
```

## Үе шат

| Үе | Төлөв |
| --- | --- |
| 0. Суурь | ✔ Docker Compose 7 үйлчилгээ, AOI, самбар, CI |
| 1. Өгөгдлийн урсгал | ✔ Hansen, GLO-30, S2 NDVI 2017–2025 (2017–2018 Landsat-аар нөхсөн), 10 м бодит өнгө, FIRMS, ERA5-Land FWI — [төлөвлөгөө](docs/plans/phase1.md) |
| 2. Модуль 01–03 | 01 ✔ OA 88.3% (85.9–90.8), нэг тэмдэглэгч; 02 ✔; 03 ◐ AUC 0.68 (0.62–0.74) < 0.80, «Бага» итгэлтэй — [төлөв](docs/plans/phase2.md) |
| 3. Нэгтгэл | ✔ Бүх аймаг/сум (улсын давхарга), шууд гал, өдрийн FWI, полигон зурах, график, PDF тайлан (07), animation |
| 5. Өргөтгөл (эрт эхэлсэн) | 04 ✔ эрүүл мэндийн аномали + чиг хандлага; 06 ✔ газар дээрх биомасс (GEDI); 05 — AHP жин хүлээгдэж байна |
| 4. Баталгаажуулалт | — |

## Лиценз, эх сурвалж

Кодын лиценз: [MIT](LICENSE). Өгөгдөл тус бүр өөрийн эх сурвалжийн лицензтэй (доорх холбоос).
Зөвхөн үнэгүй, нээлттэй өгөгдөл. Заавал харуулах эшлэл: [docs/data_sources.md](docs/data_sources.md),
сангийн лиценз: [docs/licenses.md](docs/licenses.md).
