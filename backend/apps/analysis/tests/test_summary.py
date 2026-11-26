"""AOI summary contract (CLAUDE.md §9.1, §10)."""

from __future__ import annotations

import pytest
from conftest import square
from rest_framework.test import APIClient

from apps.aoi.models import AdminUnit
from apps.common.metrics import MetricSerializer

pytestmark = pytest.mark.django_db


def _new_aoi(api: APIClient) -> int:
    resp = api.post("/api/v1/aoi", {"geometry": square(110, 48, 0.2)}, format="json")
    return int(resp.json()["id"])


def test_summary_lists_all_modules_without_invented_numbers(api: APIClient) -> None:
    body = api.get(f"/api/v1/aoi/{_new_aoi(api)}/summary").json()
    modules = {m["module"]: m for m in body["modules"]}
    assert list(modules) == ["m01", "m02", "m03", "m04", "m05", "m06", "m07"]
    for mid in ("m01", "m02", "m03", "m07"):
        assert modules[mid]["status"] == "not_computed"
        assert modules[mid]["metrics"] == []
    for mid in ("m04", "m05", "m06"):
        assert modules[mid]["status"] == "planned"


def test_summary_area_metric_has_full_provenance(api: APIClient) -> None:
    area = api.get(f"/api/v1/aoi/{_new_aoi(api)}/summary").json()["aoi"]["area"]
    serializer = MetricSerializer(data=area)
    assert serializer.is_valid(), serializer.errors
    assert area["unit"] == "ha"
    assert area["method"] == "ST_Area in EPSG:6933"


def test_admin_unit_aoi_area_cites_boundaries(
    api: APIClient, khentii_units: dict[str, AdminUnit]
) -> None:
    unit = khentii_units["binder"]
    aoi_id = api.post("/api/v1/aoi", {"admin_unit": unit.pk}, format="json").json()["id"]
    area = api.get(f"/api/v1/aoi/{aoi_id}/summary").json()["aoi"]["area"]
    assert area["sources"] == ["geoboundaries_mng"]


def test_summary_404(api: APIClient) -> None:
    assert api.get("/api/v1/aoi/999999/summary").status_code == 404


def test_model_card_errors(api: APIClient) -> None:
    resp = api.get("/api/v1/models/m01/card")
    assert resp.status_code == 400
    assert resp.json()["code"] == "model_not_registered"
    assert api.get("/api/v1/models/m99/card").json()["code"] == "unknown_module"
