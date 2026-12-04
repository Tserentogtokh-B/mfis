"""Fire detections endpoint."""

from __future__ import annotations

from datetime import UTC, datetime
from io import StringIO
from pathlib import Path

import pytest
from django.contrib.gis.geos import Point
from django.core.management import call_command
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
    outside = api.get("/api/v1/fires", {"in_forest": "false"}).json()["features"]
    assert outside and all(not f["properties"]["in_forest"] for f in outside)
    assert api.get("/api/v1/fires", {"in_forest": "invalid"}).status_code == 400
    dated = api.get("/api/v1/fires", {"from": "2025-04-11", "to": "2025-04-30"}).json()
    assert len(dated["features"]) == 1


@pytest.mark.parametrize(
    ("params", "code"),
    [
        ({"bbox": "1,2,3"}, "bad_bbox"),
        ({"bbox": "5,5,1,1"}, "bad_bbox"),
        ({"from": "x"}, "bad_date"),
        ({"from": "2025-02-30"}, "bad_date"),
    ],
)
def test_fires_bad_params(api: APIClient, params: dict[str, str], code: str) -> None:
    resp = api.get("/api/v1/fires", params)
    assert resp.status_code == 400
    assert resp.json()["code"] == code


def test_fire_summary_counts_by_year(api: APIClient, fires: None) -> None:
    body = api.get("/api/v1/fires/summary").json()
    assert body["total"] == 2
    assert body["by_year"] == {"2025": {"all": 2, "forest": 1}}
    assert body["sources"] == ["VIIRS_NOAA20_NRT"]


def test_load_fires_command_is_idempotent(tmp_path: Path) -> None:
    csv_path = tmp_path / "firms.csv"
    csv_path.write_text(
        "source,acq_date,acq_time,latitude,longitude,confidence,frp,daynight,in_forest\n"
        "VIIRS_SNPP_SP,2015-04-12,512,48.5,110.1,n,8.2,D,1\n"
        "VIIRS_SNPP_SP,2015-04-12,512,48.6,110.2,l,,N,0\n",
        encoding="utf-8",
    )
    for _ in range(2):
        call_command("load_fires", path=csv_path, stdout=StringIO())
    assert FireEvent.objects.count() == 2
    first = FireEvent.objects.order_by("geom").first()
    assert first is not None
    assert first.acq_datetime == datetime(2015, 4, 12, 5, 12, tzinfo=UTC)
    assert FireEvent.objects.filter(in_forest=True).count() == 1
    assert FireEvent.objects.filter(frp__isnull=True).count() == 1
