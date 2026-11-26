# Багийн үүрэг (модулиар, 2026.11.26)

| Үүрэг | Хариуцах | Гол файлууд | Эхний долоо хоногийн ажил |
| --- | --- | --- | --- |
| **Вэб** | Frontend + backend, Docker, CI | `frontend/`, `backend/`, `docker-compose.yml`, `.github/` | Самбарын хэрэглэгчийн урсгал, API-ийн гэрээ |
| **ML1** | Өгөгдлийн урсгал (GEE, ingest) + 01 Ойн зураглал | `pipelines/gee/`, `pipelines/ingest/`, `pipelines/models/m01_*` | GEE эрх, S2 композит, лавлах шошгоны төлөвлөгөө |
| **ML2** | 02 Өөрчлөлт илрүүлэх | `pipelines/models/m02_*`, LandTrendr/CCDC | Landsat/S2 NBR цуваа, Hansen-тай харьцуулах арга |
| **ML3** | 03 Эрсдэл + баталгаажуулалт | `pipelines/models/m03_*`, `pipelines/validation/` | FIRMS түүх, блок CV, Olofsson талбайн үнэлгээ |

Хамтын дүрэм:

- Жижиг commit, PR бүр CI ногоон байх (ruff, mypy, pytest, eslint, tsc, vitest, e2e).
- Тоо бүр нэгж, итгэх завсар, итгэлийн түвшин, эх сурвалж, огноотой (CLAUDE.md §9).
- Лавлах цэгийг хоёр хүн бие даан тэмдэглэнэ (§5.4, §8).
- Албан хүсэлтүүдийг эхний долоо хоногт илгээнэ: [docs/requests/](requests/).
