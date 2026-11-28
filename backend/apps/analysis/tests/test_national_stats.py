"""``GET /stats/national``: country facts for the landing page."""

from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from apps.aoi.models import AdminStat, AdminUnit

pytestmark = pytest.mark.django_db


def test_empty_database_returns_null_sections(api: APIClient) -> None:
    body = api.get("/api/v1/stats/national").json()
    assert body == {
        "tree_cover": None,
        "loss": None,
        "top_aimags": [],
        "accuracy": None,
        "outline": None,
    }


def test_country_and_aimag_statistics(api: APIClient, khentii_units: dict[str, AdminUnit]) -> None:
    AdminStat.objects.create(
        admin_unit=khentii_units["country"],
        stats_json={
            "area_ha": 1_000_000.0,
            "tree_cover_ha": 64_000.0,
            "loss_ha_by_year": {"2001": 10.0, "2008": 300.0, "2024": 90.0},
        },
    )
    AdminStat.objects.create(
        admin_unit=khentii_units["aimag"],
        stats_json={"area_ha": 200_000.0, "tree_cover_ha": 50_000.0},
    )
    body = api.get("/api/v1/stats/national").json()
    tree = body["tree_cover"]
    assert tree["value"] == 64_000
    assert tree["share"] == pytest.approx(0.064)
    assert tree["unit"] == "ha"
    assert tree["sources"] == ["esa_worldcover"]
    loss = body["loss"]
    assert loss["years"][0] == 2001
    assert len(loss["years"]) == len(loss["values_ha"]) == 25
    assert loss["value"] == 400
    assert loss["peak_year"] == 2008
    assert body["top_aimags"] == [
        {"name_mn": "Хэнтий", "name_en": "Khentii", "tree_cover_ha": 50_000, "tree_share": 0.25}
    ]
    assert body["accuracy"] is None  # no module 01 model registered
    outline = body["outline"]
    assert outline["type"] == "MultiPolygon"
    lon, lat = outline["coordinates"][0][0][0]
    assert 80 < lon < 125
    assert 35 < lat < 55
