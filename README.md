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
| Самбар (Next.js) | http://localhost:3000 |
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
| 1. Өгөгдлийн урсгал | 1a ✔ Hansen хорогдлын он; 1b–1e GEE, FIRMS хандалт хүлээж байна — [тохируулах заавар](docs/setup_access.md), [төлөвлөгөө](docs/plans/phase1.md) |
| 2. Модуль 01–03 | — |
| 3. Нэгтгэл | — |
| 4. Баталгаажуулалт | — |

## Лиценз, эх сурвалж

Зөвхөн үнэгүй, нээлттэй өгөгдөл. Заавал харуулах эшлэл: [docs/data_sources.md](docs/data_sources.md),
сангийн лиценз: [docs/licenses.md](docs/licenses.md).
