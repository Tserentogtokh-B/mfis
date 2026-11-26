# MFIS backend + Celery worker image (Django, GeoDjango, WeasyPrint). Build context: repo root.
FROM python:3.13.15-slim-trixie AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    MFIS_DATA_DIR=/data \
    MFIS_CONFIG_DIR=/app/pipelines/config

# GeoDjango: GDAL/GEOS/PROJ. WeasyPrint: Pango/HarfBuzz. PDF + UI font: Noto Sans (Cyrillic).
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      gdal-bin binutils libproj-dev \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 \
      fonts-noto-core curl \
 && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY backend/pyproject.toml backend/pyproject.toml
COPY pipelines/pyproject.toml pipelines/pyproject.toml

ARG INSTALL_DEV=1
RUN --mount=type=cache,target=/root/.cache/uv \
    if [ "$INSTALL_DEV" = "1" ]; then \
      uv sync --frozen --package mfis-backend --no-install-workspace; \
    else \
      uv sync --frozen --package mfis-backend --no-install-workspace --no-dev; \
    fi

COPY pipelines/config pipelines/config
COPY backend/ backend/
RUN chmod +x /app/backend/docker-entrypoint.sh

WORKDIR /app/backend
EXPOSE 8000
ENTRYPOINT ["sh", "/app/backend/docker-entrypoint.sh"]
CMD ["gunicorn", "config.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]
