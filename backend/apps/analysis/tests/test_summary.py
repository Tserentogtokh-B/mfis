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
    assert resp.status_code == 404
    assert resp.json()["code"] == "model_not_registered"
    assert api.get("/api/v1/models/m99/card").json()["code"] == "unknown_module"


def test_summary_carries_model_brief_and_measured_fires(api: APIClient) -> None:
    from django.contrib.gis.geos import Point

    from apps.analysis.models import ModelRegistry
    from apps.fires.models import FireEvent

    aoi_id = _new_aoi(api)
    ModelRegistry.objects.create(
        module="m03",
        name="m03_xgb_susceptibility",
        version="v2",
        trained_at="2026-11-27T00:00:00Z",
        metrics_json={
            "brief": {
                "confidence": "low",
                "meets_target": False,
                "validation": [{"key": "holdout_roc_auc", "value": 0.31, "ci95": [0.23, 0.4]}],
                "map_published": False,
            }
        },
        artifact_path="x",
        card_md="# card",
    )
    for i, (conf, forest) in enumerate([("n", True), ("h", True), ("l", True), ("n", False)]):
        FireEvent.objects.create(
            source="VIIRS_NOAA20_SP",
            acq_datetime=f"2019-04-{10 + i:02d}T05:00:00Z",
            confidence=conf,
            in_forest=forest,
            geom=Point(110.05, 48.05, srid=4326),
        )
    body = api.get(f"/api/v1/aoi/{aoi_id}/summary").json()
    m03 = next(m for m in body["modules"] if m["module"] == "m03")
    assert m03["status"] == "ready"
    assert m03["model"]["name"] == "m03_xgb_susceptibility"
    assert m03["model"]["map_published"] is False
    metric = m03["metrics"][0]
    assert metric["key"] == "forest_fire_detections"
    assert metric["value"] == 2  # low confidence and non-forest detections excluded
    assert MetricSerializer(data=metric).is_valid()


def test_health_metric_uses_zonal_stats(api: APIClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.analysis import summary
    from apps.layers.models import Layer

    aoi_id = _new_aoi(api)
    Layer.objects.create(
        module="m04",
        slug="health-z",
        title_mn="x",
        year=2025,
        date_end="2025-08-19",
        cog_path="/data/cog/m04/health_z_2025.tif",
        dataset_version="v",
        source_attribution="x",
        license="x",
        palette="brbg",
        legend_json={"baseline_years": [2019, 2023]},
    )

    def fake(
        aoi: object, layer: object, bidx: int, *, categorical: bool = False
    ) -> dict[str, object]:
        if categorical:
            return {"count": 100, "histogram": [[70, 20, 10], [1, 2, 3]]}
        return {"count": 100, "mean": -45.0}

    monkeypatch.setattr(summary, "cached_stats", fake)
    body = api.get(f"/api/v1/aoi/{aoi_id}/summary").json()
    m04 = next(m for m in body["modules"] if m["module"] == "m04")
    assert m04["status"] == "ready"
    metric = m04["metrics"][0]
    assert metric["key"] == "forest_ndvi_z"
    assert metric["value"] == -0.45
    assert "30%" in metric["explanation_mn"]
    assert MetricSerializer(data=metric).is_valid()


def test_zonal_metrics_report_pending_until_cached(
    api: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from apps.analysis import summary
    from apps.layers.models import Layer

    aoi_id = _new_aoi(api)
    Layer.objects.create(
        module="m06",
        slug="biomass",
        title_mn="x",
        year=2025,
        cog_path="/data/cog/m06/agb_2025.tif",
        dataset_version="v",
        source_attribution="x",
        license="x",
        palette="viridis",
    )
    monkeypatch.setattr(summary, "cached_stats", lambda *a, **k: None)
    m06 = next(
        m
        for m in api.get(f"/api/v1/aoi/{aoi_id}/summary").json()["modules"]
        if m["module"] == "m06"
    )
    assert m06["pending"] is True
    assert m06["metrics"] == []


def test_cached_stats_queues_once(monkeypatch: pytest.MonkeyPatch, api: APIClient) -> None:
    from apps.aoi.models import Aoi
    from apps.layers import tasks, zonal
    from apps.layers.models import Layer

    aoi = Aoi.objects.get(pk=_new_aoi(api))
    layer = Layer.objects.create(
        module="m06",
        slug="biomass",
        title_mn="x",
        cog_path="/data/cog/x.tif",
        dataset_version="v",
        source_attribution="x",
        license="x",
        palette="viridis",
    )
    calls: list[tuple[object, ...]] = []
    monkeypatch.setattr(tasks.compute_zonal, "delay", lambda *a: calls.append(a))
    assert zonal.cached_stats(aoi, layer, 1) is None
    assert zonal.cached_stats(aoi, layer, 1) is None  # still pending: not queued twice
    assert calls == [(aoi.pk, layer.pk, 1, False)]
    zonal.store(aoi, layer, "b1", {"count": 4, "mean": 539.0})
    assert zonal.cached_stats(aoi, layer, 1) == {"count": 4, "mean": 539.0}


def _m01_model(forest_area: dict[str, object] | None) -> None:
    from apps.analysis.models import ModelRegistry

    ModelRegistry.objects.create(
        module="m01",
        name="m01_rf_forest",
        version="v1",
        trained_at="2026-11-27T00:00:00Z",
        metrics_json={
            "brief": {
                "confidence": "medium",
                "meets_target": False,
                "validation": [{"key": "oa_reference", "value": 0.88, "ci95": [0.86, 0.91]}],
                "forest_area": forest_area,
                "map_published": True,
            }
        },
        artifact_path="x",
        card_md="# card",
    )


AREA = {
    "value": 604247.4,
    "ci95": [573727.9, 634766.8],
    "total_mapped_ha": 1242518.8,
    "oa": 0.8831,
    "n_used": 659,
    "n_interpreters": 1,
    "as_of": "2026-11-28",
}


def test_pilot_forest_area_from_reference_sample(api: APIClient) -> None:
    from apps.aoi.models import Aoi

    aoi = Aoi.objects.get(pk=_new_aoi(api))
    aoi.is_pilot = True
    aoi.save(update_fields=["is_pilot"])
    _m01_model(AREA)
    _forest_layer(None)
    m01 = next(
        m
        for m in api.get(f"/api/v1/aoi/{aoi.pk}/summary").json()["modules"]
        if m["module"] == "m01"
    )
    metric = m01["metrics"][0]
    assert metric["key"] == "forest_area"
    assert metric["value"] == 604247
    assert metric["ci95"] == [573728, 634767]
    assert metric["confidence"] == "medium"
    assert "49%" in metric["explanation_mn"]
    assert "нэг хүн" in metric["explanation_mn"]
    assert MetricSerializer(data=metric).is_valid()


def _forest_layer(extent_wkt: str | None) -> object:
    from django.contrib.gis.geos import GEOSGeometry, MultiPolygon

    from apps.layers.models import Layer

    extent = None
    if extent_wkt:
        poly = GEOSGeometry(extent_wkt, srid=4326)
        extent = MultiPolygon(poly, srid=4326)
    return Layer.objects.create(
        module="m01",
        slug="forest-mask",
        title_mn="x",
        year=2025,
        date_end="2025-10-10",
        cog_path="/data/cog/m01/forest_2025.tif",
        dataset_version="v",
        source_attribution="x",
        license="x",
        palette="forest",
        extent=extent,
    )


def test_aoi_outside_the_pilot_layers_is_not_covered(api: APIClient) -> None:
    # The AOI square is at 110 E, 48 N; the layer extent lies 5 degrees east of it.
    aoi_id = _new_aoi(api)
    _m01_model({**AREA, "confusion": [[303, 42], [35, 279]], "cell_ha": 0.09})
    _forest_layer("POLYGON((115 47, 116 47, 116 48, 115 48, 115 47))")
    m01 = next(
        m
        for m in api.get(f"/api/v1/aoi/{aoi_id}/summary").json()["modules"]
        if m["module"] == "m01"
    )
    assert m01["metrics"] == []
    assert m01["status"] == "outside"
    assert m01["model"] is None  # the pilot model's validation is not shown here


def test_sub_area_forest_uses_the_synthetic_estimate(
    api: APIClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from apps.analysis import summary

    aoi_id = _new_aoi(api)
    _m01_model({**AREA, "confusion": [[303, 42], [35, 279]], "cell_ha": 0.09})
    _forest_layer("POLYGON((100 40, 120 40, 120 55, 100 55, 100 40))")  # covers the AOI
    hist = {"histogram": [[600_000, 400_000], [0, 1]], "count": 1_000_000}
    monkeypatch.setattr(summary, "cached_stats", lambda *a, **k: hist)
    m01 = next(
        m
        for m in api.get(f"/api/v1/aoi/{aoi_id}/summary").json()["modules"]
        if m["module"] == "m01"
    )
    metric = m01["metrics"][0]
    # 54,000 ha mapped non-forest x 42/345 + 36,000 ha mapped forest x 279/314
    expected = 54_000 * 42 / 345 + 36_000 * 279 / 314
    assert metric["value"] == round(expected)
    assert metric["confidence"] == "low"
    assert metric["ci95"][0] < metric["value"] < metric["ci95"][1]
    assert MetricSerializer(data=metric).is_valid()
