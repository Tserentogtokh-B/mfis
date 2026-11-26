# MFIS pipelines image: ETL, features, training, prediction (Linux; see CLAUDE.md §14).
# Build context: repository root.
FROM python:3.13.15-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    MFIS_DATA_DIR=/data

# rasterio/pyogrio wheels bundle GDAL but link the system expat library
RUN apt-get update  && apt-get install -y --no-install-recommends libexpat1 ca-certificates  && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY backend/pyproject.toml backend/pyproject.toml
COPY pipelines/pyproject.toml pipelines/pyproject.toml
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --package mfis-pipelines --no-install-workspace

COPY pipelines/ pipelines/

CMD ["python", "-m", "pipelines.aoi.make_pilot_aoi", "--help"]
