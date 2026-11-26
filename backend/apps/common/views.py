"""Health, glossary and module registry endpoints."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from django.conf import settings
from django.db import connection
from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.modules import MODULES

GLOSSARY_PATH = Path(__file__).with_name("glossary.json")


@cache
def load_sources() -> list[dict[str, Any]]:
    """Dataset registry (``pipelines/config/datasets.yaml``) reduced to attribution fields."""
    path = settings.MFIS_CONFIG_DIR / "datasets.yaml"
    with path.open(encoding="utf-8") as fh:
        datasets: dict[str, dict[str, Any]] = yaml.safe_load(fh)["datasets"]
    y0, y1 = settings.MFIS_CONFIG["preprocess"]["years"]
    years = f"{y0}–{y1}"
    out = []
    for slug, ds in datasets.items():
        license_ = ds.get("license")
        if license_ is None and isinstance(ds.get("levels"), dict):
            license_ = "; ".join(f"{k}: {v['license']}" for k, v in ds["levels"].items())
        out.append(
            {
                "slug": slug,
                "title": ds["title"],
                "provider": ds.get("provider"),
                "license": license_,
                "attribution": (ds.get("attribution") or "").replace("{year}", years) or None,
                "modules": [str(m) for m in ds.get("modules", [])],
                "verified": bool(ds.get("verified", False)),
            }
        )
    return out


class SourcesView(APIView):
    """``GET /sources`` — every dataset with licence and mandatory attribution (§4.3)."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        """Return the dataset attribution list."""
        return Response({"sources": load_sources()})


@cache
def load_glossary() -> list[dict[str, Any]]:
    """Glossary terms (CLAUDE.md §9.3), bilingual."""
    data: list[dict[str, Any]] = json.loads(GLOSSARY_PATH.read_text(encoding="utf-8"))
    return data


class HealthView(APIView):
    """Liveness + database connectivity (used by Docker healthchecks)."""

    throttle_classes = ()

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        """Return service status."""
        with connection.cursor() as cursor:
            cursor.execute("SELECT postgis_lib_version()")
            postgis = cursor.fetchone()[0]
        return Response(
            {
                "status": "ok",
                "version": settings.MFIS_VERSION,
                "commit": settings.MFIS_GIT_COMMIT,
                "postgis": postgis,
            }
        )


class GlossaryView(APIView):
    """Bilingual glossary used by the "Энэ юу гэсэн үг вэ?" links."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        """Return all glossary terms."""
        return Response({"terms": load_glossary()})


class ModulesView(APIView):
    """Static module registry (ids, MVP flag, delivery phase)."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        """Return the module list."""
        return Response(
            {
                "modules": [
                    {"id": m.id.value, "slug": m.slug, "mvp": m.mvp, "phase": m.phase}
                    for m in MODULES
                ]
            }
        )
