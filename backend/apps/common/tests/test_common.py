"""Health, glossary, module registry, metric format, Celery task."""

from __future__ import annotations

from typing import Any

import pytest
from rest_framework.test import APIClient

from apps.analysis.tasks import ping
from apps.common.metrics import MetricSerializer

GOOD_METRIC: dict[str, Any] = {
    "key": "forest_area",
    "value": 12450,
    "unit": "ha",
    "ci95": [12080, 12820],
    "confidence": "high",
    "as_of": "2025-08-31",
    "method": "m01_rf_v1 + area-adjusted (Olofsson 2014)",
    "sources": ["sentinel2_l2a", "copernicus_dem_glo30"],
    "explanation_mn": "Бүсийн 38% нь ойгоор бүрхэгдсэн.",
}


@pytest.mark.django_db
def test_health(api: APIClient) -> None:
    body = api.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["postgis"].startswith("3.")


def test_glossary_terms_complete(api: APIClient) -> None:
    terms = api.get("/api/v1/glossary").json()["terms"]
    keys = {t["key"] for t in terms}
    assert {"ndvi", "ndmi", "nbr", "dnbr", "fwi", "agb", "carbon_stock", "ci95"} <= keys
    assert {"stand_replacement_loss", "degradation", "susceptibility"} <= keys
    for term in terms:
        for field in ("term_mn", "definition_mn", "range_mn", "high_means_mn", "term_en"):
            assert term[field], (term["key"], field)


def test_sources_list_attributions(api: APIClient) -> None:
    sources = {s["slug"]: s for s in api.get("/api/v1/sources").json()["sources"]}
    assert sources["sentinel2_l2a"]["attribution"] == (
        "Contains modified Copernicus Sentinel data [2017–2025]."
    )
    assert sources["wri_gdm_drivers"]["attribution"] is None
    assert sources["hansen_gfc"]["license"] == "CC BY 4.0"
    assert "ODbL" in sources["geoboundaries_mng"]["license"]
    assert all(s["title"] for s in sources.values())


def test_modules_registry(api: APIClient) -> None:
    modules = api.get("/api/v1/modules").json()["modules"]
    assert [m["id"] for m in modules if m["mvp"]] == ["m01", "m02", "m03", "m07"]


def test_metric_format_accepts_spec_example() -> None:
    assert MetricSerializer(data=GOOD_METRIC).is_valid()


@pytest.mark.parametrize("missing", ["unit", "as_of", "method", "sources", "confidence"])
def test_metric_format_rejects_missing_provenance(missing: str) -> None:
    data = {k: v for k, v in GOOD_METRIC.items() if k != missing}
    assert not MetricSerializer(data=data).is_valid()


def test_metric_value_must_lie_in_interval() -> None:
    data = {**GOOD_METRIC, "ci95": [1, 2]}
    assert not MetricSerializer(data=data).is_valid()


def test_celery_ping_task() -> None:
    assert ping.apply().get() == "pong"
