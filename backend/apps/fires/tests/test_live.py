"""Near-real-time fire feed: loader, live endpoint, status and the recent-fire metric."""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import square
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.fires.live import load_live
from apps.fires.models import FireEvent

pytestmark = pytest.mark.django_db

HEADER = "source,acq_date,acq_time,latitude,longitude,confidence,frp,daynight,in_forest\n"


def _write_live(root: Path, rows: list[str], status: Mapping[str, object] | None = None) -> None:
    live = root / "live"
    live.mkdir(parents=True, exist_ok=True)
    (live / "fires_nrt.csv").write_text(HEADER + "".join(rows), encoding="utf-8")
    if status is not None:
        (live / "status.json").write_text(json.dumps(status), encoding="utf-8")


def _row(when: datetime, lon: float, lat: float, forest: int, conf: str = "n") -> str:
    when = when.astimezone(UTC)
    return f"VIIRS_NOAA20_NRT,{when:%Y-%m-%d},{when:%H%M},{lat},{lon},{conf},12.5,D,{forest}\n"


def test_load_live_is_idempotent_and_refreshes_forest(tmp_path: Path) -> None:
    now = timezone.now().replace(second=0, microsecond=0)
    with override_settings(MFIS_DATA_DIR=tmp_path):
        _write_live(tmp_path, [_row(now, 110.1, 48.1, 0), _row(now, 110.2, 48.2, 1)])
        assert load_live() == 2
        assert load_live() == 2
        assert FireEvent.objects.count() == 2
        _write_live(tmp_path, [_row(now, 110.1, 48.1, 1)])
        load_live()
    assert FireEvent.objects.filter(in_forest=True).count() == 2


def test_live_endpoint_and_status(api: APIClient, tmp_path: Path) -> None:
    now = timezone.now().replace(second=0, microsecond=0)
    status = {"firms": {"ok": True, "fetched_at": now.isoformat(), "rows": 2}}
    with override_settings(MFIS_DATA_DIR=tmp_path):
        _write_live(
            tmp_path, [_row(now, 110.1, 48.1, 1), _row(now - timedelta(days=9), 110, 48, 1)], status
        )
        load_live()
        live = api.get("/api/v1/fires/live?hours=72").json()
        body = api.get("/api/v1/fires/status").json()
    assert len(live["features"]) == 1
    assert live["features"][0]["properties"]["in_forest"] is True
    assert body["counts"]["day"] == 1
    assert body["counts"]["week_forest"] == 1
    assert body["firms"]["ok"] is True
    assert api.get("/api/v1/fires/live?hours=x").status_code == 400


def test_recent_fire_metric_in_summary(api: APIClient, tmp_path: Path) -> None:
    now = timezone.now().replace(second=0, microsecond=0)
    aoi_id = api.post("/api/v1/aoi", {"geometry": square(110, 48, 0.2)}, format="json").json()["id"]
    with override_settings(MFIS_DATA_DIR=tmp_path):
        _write_live(
            tmp_path,
            [
                _row(now - timedelta(hours=2), 110.05, 48.05, 1),
                _row(now - timedelta(days=3), 110.06, 48.06, 0),
                _row(now - timedelta(hours=1), 110.07, 48.07, 1, conf="l"),  # low: excluded
            ],
        )
        load_live()
    m03 = next(
        m
        for m in api.get(f"/api/v1/aoi/{aoi_id}/summary").json()["modules"]
        if m["module"] == "m03"
    )
    recent = next(m for m in m03["metrics"] if m["key"] == "recent_fire_detections")
    assert recent["value"] == recent["forest"] == 1
    assert "ойд 1" in recent["explanation_mn"]
