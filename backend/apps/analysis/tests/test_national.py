"""National metrics: admin-unit statistics and drawn-AOI TiTiler fallback."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import square
from rest_framework.test import APIClient

from apps.aoi.models import AdminStat, AdminUnit, Aoi
from apps.common.metrics import MetricSerializer
from apps.layers.models import Layer

pytestmark = pytest.mark.django_db


def _national_layers() -> None:
    for module, slug in (("m01", "national-tree-cover"), ("m02", "national-loss-year")):
        Layer.objects.create(
            module=module,
            slug=slug,
            title_mn="x",
            cog_path=f"/data/cog/national/{slug}.tif",
            dataset_version="v",
            source_attribution="x",
            license="x",
            palette="x",
            extent_name="national",
        )


def _module(body: dict[str, Any], mid: str) -> dict[str, Any]:
    return next(m for m in body["modules"] if m["module"] == mid)


def test_admin_unit_uses_exact_national_statistics(
    api: APIClient, khentii_units: dict[str, AdminUnit]
) -> None:
    _national_layers()
    unit = khentii_units["binder"]
    AdminStat.objects.create(
        admin_unit=unit,
        stats_json={
            "area_ha": 100_000.0,
            "tree_cover_ha": 38_000.0,
            "loss_ha_by_year": {"2007": 120.0, "2019": 900.0},
        },
    )
    aoi_id = api.post("/api/v1/aoi", {"admin_unit": unit.pk}, format="json").json()["id"]
    body = api.get(f"/api/v1/aoi/{aoi_id}/summary").json()
    tree = _module(body, "m01")["metrics"][-1]
    assert tree["key"] == "tree_cover_area"
    assert tree["value"] == 38_000
    assert "38.0%" in tree["explanation_mn"]
    loss = _module(body, "m02")["metrics"][0]
    assert loss["value"] == 1_020
    assert loss["series"]["x"][0] == 2001
    assert loss["series"]["y"][18] == 900.0  # 2019
    assert "2019" in loss["explanation_mn"]
    for metric in (tree, loss):
        assert MetricSerializer(data=metric).is_valid(), MetricSerializer(data=metric).errors


def test_drawn_aoi_uses_titiler_shares(api: APIClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.analysis import national

    _national_layers()
    aoi_id = api.post("/api/v1/aoi", {"geometry": square(110, 48, 0.2)}, format="json").json()["id"]
    area = Aoi.objects.get(pk=aoi_id).area_ha

    def fake(aoi: object, layer: Layer, bidx: int, *, categorical: bool = False) -> dict[str, Any]:
        if categorical:
            return {"histogram": [[90, 6, 4], [0, 10, 25]]}
        return {"count": 100, "mean": 25.0}

    monkeypatch.setattr(national, "cached_stats", fake)
    body = api.get(f"/api/v1/aoi/{aoi_id}/summary").json()
    tree = _module(body, "m01")["metrics"][-1]
    assert tree["value"] == round(0.25 * area)
    loss = _module(body, "m02")["metrics"][0]
    assert loss["value"] == round(0.10 * area)


def test_fwi_metric_with_season_series(api: APIClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.analysis import national
    from apps.layers.zonal import ALL_BANDS

    Layer.objects.create(
        module="m03",
        slug="fwi-latest",
        title_mn="x",
        cog_path="/data/cog/national/fwi_latest.tif",
        dataset_version="v",
        source_attribution="x",
        license="x",
        palette="fwi_classes",
        extent_name="national",
        legend_json={
            "date": "2026-10-20",
            "newest_era5_day": "2026-11-22",
            "class_bounds": [11.2, 21.3, 38.0, 50.0],
        },
    )
    Layer.objects.create(
        module="m03",
        slug="fwi-daily",
        title_mn="x",
        year=2026,
        cog_path="/data/cog/national/fwi_2026.tif",
        dataset_version="v",
        source_attribution="x",
        license="x",
        palette="fwi",
        extent_name="national",
        legend_json={
            "dates": ["2026-10-19", "2026-10-20", "2026-10-21"],
            "class_bounds": [11.2, 21.3, 38.0, 50.0],
        },
    )

    def fake(aoi: object, layer: Layer, bidx: int, *, categorical: bool = False) -> dict[str, Any]:
        if bidx == ALL_BANDS:
            return {"bands": [{"mean": 150.0}, {"mean": 224.0}, {"mean": None}]}
        return {"count": 10, "mean": 224.0}

    monkeypatch.setattr(national, "cached_stats", fake)
    aoi_id = api.post("/api/v1/aoi", {"geometry": square(110, 48, 0.2)}, format="json").json()["id"]
    m03 = _module(api.get(f"/api/v1/aoi/{aoi_id}/summary").json(), "m03")
    fwi = next(m for m in m03["metrics"] if m["key"] == "fwi_latest")
    assert fwi["value"] == 22.4
    assert fwi["as_of"] == "2026-10-20"
    assert "«Өндөр»" in fwi["explanation_mn"]  # 21.3 <= 22.4 < 38.0
    assert fwi["series"]["y"] == [15.0, 22.4, None]
    assert "улирал биш" in fwi["explanation_mn"]
    assert MetricSerializer(data=fwi).is_valid()
