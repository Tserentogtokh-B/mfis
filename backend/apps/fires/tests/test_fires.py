"""Fire detections endpoint."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from django.contrib.gis.geos import Point
from rest_framework.test import APIClient

from apps.fires.models import FireEvent

pytestmark = pytest.mark.django_db


@pytest.fixture
def fires() -> None:
    """Two detections: one in forest (Batshireet), one outside."""
    for i, (lon, lat, forest) in enumerate([(110.1, 48.5, True), (111.5, 48.0, False)]):
        FireEvent.objects.create(
            source="VIIRS_NOAA20_NRT",
            acq_datetime=datetime(2025, 4, 10 + i, 5, 30, tzinfo=UTC),
            confidence="n",
            frp=12.5,
            in_forest=forest,
            geom=Point(lon, lat, srid=4326),
        )


@pytest.mark.usefixtures("fires")
def test_fires_filters(api: APIClient) -> None:
    all_fires = api.get("/api/v1/fires").json()
    assert all_fires["type"] == "FeatureCollection"
    assert len(all_fires["features"]) == 2
    assert len(api.get("/api/v1/fires", {"bbox": "110,48,111,49"}).json()["features"]) == 1
    assert len(api.get("/api/v1/fires", {"in_forest": "true"}).json()["features"]) == 1
    dated = api.get("/api/v1/fires", {"from": "2025-04-11", "to": "2025-04-30"}).json()
    assert len(dated["features"]) == 1


@pytest.mark.parametrize(
    ("params", "code"),
    [
        ({"bbox": "1,2,3"}, "bad_bbox"),
        ({"bbox": "5,5,1,1"}, "bad_bbox"),
        ({"from": "x"}, "bad_date"),
    ],
)
def test_fires_bad_params(api: APIClient, params: dict[str, str], code: str) -> None:
    resp = api.get("/api/v1/fires", params)
    assert resp.status_code == 400
    assert resp.json()["code"] == code
