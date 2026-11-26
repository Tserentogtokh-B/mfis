"""AOI and admin-unit endpoints."""

from __future__ import annotations

import pytest
from conftest import square
from rest_framework.test import APIClient

from apps.aoi.models import AdminUnit, Aoi
from apps.aoi.services import clean_aoi_geometry

pytestmark = pytest.mark.django_db


def test_create_aoi_from_geojson(api: APIClient) -> None:
    resp = api.post(
        "/api/v1/aoi", {"name_mn": "Туршилт", "geometry": square(110, 48, 0.2)}, format="json"
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["type"] == "Feature"
    assert body["geometry"]["type"] == "MultiPolygon"
    assert body["properties"]["source"] == "drawn"
    assert body["properties"]["area_ha"] > 30_000
    assert len(body["bbox"]) == 4


def test_create_aoi_accepts_feature_wrapper(api: APIClient) -> None:
    feature = {"type": "Feature", "properties": {}, "geometry": square(110, 48, 0.1)}
    resp = api.post("/api/v1/aoi", {"geometry": feature, "source": "upload"}, format="json")
    assert resp.status_code == 201
    assert resp.json()["properties"]["source"] == "upload"


def test_create_aoi_from_admin_unit(api: APIClient, khentii_units: dict[str, AdminUnit]) -> None:
    unit = khentii_units["batshireet"]
    resp = api.post("/api/v1/aoi", {"admin_unit": unit.pk}, format="json")
    assert resp.status_code == 201
    props = resp.json()["properties"]
    assert props["source"] == "admin"
    assert props["name_mn"] == "Батширээт сум"
    assert props["area_ha"] == 700_000
    again = api.post("/api/v1/aoi", {"admin_unit": unit.pk}, format="json")
    assert again.status_code == 200
    assert again.json()["id"] == resp.json()["id"]


def test_create_aoi_error_envelope(api: APIClient) -> None:
    resp = api.post("/api/v1/aoi", {"geometry": square(100, 45, 5)}, format="json")
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == "aoi_too_large"
    assert body["params"]["max_km2"] == 15000.0


def test_create_aoi_requires_geometry_or_unit(api: APIClient) -> None:
    resp = api.post("/api/v1/aoi", {"name_mn": "x"}, format="json")
    assert resp.status_code == 400


def test_aoi_list_puts_pilot_first(api: APIClient) -> None:
    api.post("/api/v1/aoi", {"geometry": square(110, 48, 0.1)}, format="json")
    clean = clean_aoi_geometry(square(109, 48, 0.1))
    pilot = Aoi.objects.create(
        key="pilot_test",
        name_mn="Пилот",
        source="admin",
        is_pilot=True,
        geom=clean.geom,
        area_ha=clean.area_ha,
    )
    features = api.get("/api/v1/aoi").json()["features"]
    assert features[0]["id"] == pilot.pk


def test_admin_unit_search_cyrillic_and_latin(
    api: APIClient, khentii_units: dict[str, AdminUnit]
) -> None:
    by_mn = api.get("/api/v1/admin-units", {"q": "батш"}).json()
    assert [r["code"] for r in by_mn] == ["KH-BAT"]
    assert by_mn[0]["parent_name_mn"] == "Хэнтий"
    by_en = api.get("/api/v1/admin-units", {"q": "Khen"}).json()
    assert by_en[0]["code"] == "KH"
    sums = api.get("/api/v1/admin-units", {"level": "sum"}).json()
    assert {r["code"] for r in sums} == {"KH-BAT", "KH-BIN"}


def test_admin_unit_detail_is_geojson(api: APIClient, khentii_units: dict[str, AdminUnit]) -> None:
    unit = khentii_units["binder"]
    body = api.get(f"/api/v1/admin-units/{unit.pk}").json()
    assert body["type"] == "Feature"
    assert body["properties"]["name_mn"] == "Биндэр сум"
