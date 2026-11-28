"""AOI summary: one card per module in the unified metric format (CLAUDE.md §9.1, §10).

Numbers come only from measured data or registered model runs, never invented:

* ``metrics`` — AOI-specific measured quantities (e.g. VIIRS forest fire detections inside
  the AOI, computed live in PostGIS) or results of a finished ``analysis_run``;
* ``model`` — the latest registered model's brief (headline validation numbers, confidence,
  acceptance target; written by ``pipelines/models/registry.py``).

A module with neither stays ``not_computed`` (``planned`` for later-phase modules).
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.db.models import Count, Max
from django.db.models.functions import ExtractYear
from django.utils import timezone

from apps.analysis.models import AnalysisRun, ModelRegistry
from apps.aoi.models import Aoi
from apps.common.modules import MODULES
from apps.fires.models import FireEvent
from apps.layers.models import Layer
from apps.layers.zonal import MAX_SIZE, cached_stats, class_shares

# A measured metric whose zonal statistics are still being computed on the worker.
PENDING = "pending"

CONFIDENT_FIRES = ("n", "h")  # VIIRS nominal + high (§7.4)


def aoi_area_metric(aoi: Aoi) -> dict[str, Any]:
    """The AOI's own area, a measured quantity with full provenance."""
    sources = list(aoi.properties.get("sources", []))
    if not sources:
        # Admin-unit AOIs inherit the boundary dataset; drawn/uploaded ones come from the user.
        is_admin = aoi.source == Aoi.Source.ADMIN
        sources = ["geoboundaries_mng"] if is_admin else [f"user_{aoi.source}"]
    return {
        "key": "aoi_area",
        "value": round(aoi.area_ha, 1),
        "unit": "ha",
        "ci95": None,
        "confidence": "high",
        "as_of": aoi.created_at.date().isoformat(),
        "method": f"ST_Area in EPSG:{settings.MFIS_EQUAL_AREA_SRID}",
        "sources": sources,
    }


def forest_fire_metric(aoi: Aoi) -> dict[str, Any] | None:
    """VIIRS forest fire detections (confidence n/h) inside the AOI, all years."""
    qs = FireEvent.objects.filter(
        geom__within=aoi.geom, in_forest=True, confidence__in=CONFIDENT_FIRES
    )
    agg = qs.aggregate(n=Count("id"), last=Max("acq_datetime"))
    if not agg["n"]:
        return None
    by_year = (
        qs.annotate(year=ExtractYear("acq_datetime"))
        .values("year")
        .annotate(n=Count("id"))
        .order_by("-n", "year")
    )
    top = by_year[0]
    share = top["n"] / agg["n"]
    return {
        "key": "forest_fire_detections",
        "value": float(agg["n"]),
        "unit": "count",
        "ci95": None,
        "confidence": "medium",
        "as_of": agg["last"].date().isoformat(),
        "method": "NASA FIRMS VIIRS 375 m (n/h); forest = Hansen treecover2000 >= 10 %",
        "sources": ["firms_viirs", "hansen_gfc"],
        "explanation_mn": (
            f"Хамгийн олон нь {top['year']} онд: {top['n']:,} илрэл ({share:.0%}). VIIRS нь үүл,"
            " жижиг болон газрын түймрийг алгасаж болно."
        ),
        "explanation_en": (
            f"Most in {top['year']}: {top['n']:,} detections ({share:.0%}). VIIRS can miss fires"
            " under cloud and small or ground fires."
        ),
    }


def model_brief(module: str) -> dict[str, Any] | None:
    """Latest registered model of ``module`` with its validation brief."""
    model = ModelRegistry.objects.filter(module=module).order_by("-trained_at").first()
    if model is None or "brief" not in model.metrics_json:
        return None
    return {
        "name": model.name,
        "version": model.version,
        "trained_at": model.trained_at.isoformat(),
        **model.metrics_json["brief"],
    }


def forest_area_metric(aoi: Aoi) -> dict[str, Any] | None:
    """Area-adjusted forest area of the pilot AOI (module 01; Olofsson et al. 2014, §7.8).

    The estimate holds for the mapped area the reference sample was drawn from, so it is
    shown only for the pilot AOI; any other AOI would need its own reference sample.
    """
    if not aoi.is_pilot:
        return None
    brief = model_brief("m01")
    area = (brief or {}).get("forest_area")
    if brief is None or not area:
        return None
    share = float(area["value"]) / float(area["total_mapped_ha"])
    oa, n = float(area["oa"]), int(area["n_used"])
    single = area.get("n_interpreters") == 1
    layer = Layer.objects.filter(slug="forest-mask").order_by("-year").first()
    as_of = layer.date_end.isoformat() if layer and layer.date_end else area.get("as_of")
    year = layer.year if layer and layer.year else ""
    return {
        "key": "forest_area",
        "value": round(float(area["value"])),
        "unit": "ha",
        "ci95": [round(float(v)) for v in area["ci95"]],
        "confidence": brief["confidence"],
        "as_of": as_of,
        "method": (
            f"{brief['name']} {brief['version']} + area-adjusted (Olofsson 2014),"
            f" {n} reference points"
        ),
        "sources": ["sentinel2_l2a", "copernicus_dem_glo30"],
        "explanation_mn": (
            f"{year} оны зураглалаар бүсийн {share:.0%} нь ой. Лавлах {n} цэгээр шалгасан"
            f" нарийвчлал {oa:.1%}" + ("; цэгийг нэг хүн тэмдэглэсэн." if single else ".")
        ),
        "explanation_en": (
            f"The {year} map puts {share:.0%} of the area under forest. Accuracy checked on {n}"
            f" reference points: {oa:.1%}"
            + ("; points labelled by one interpreter." if single else ".")
        ),
    }


def forest_health_metric(aoi: Aoi) -> dict[str, Any] | str | None:
    """Mean summer NDVI anomaly z on forest in the AOI for the latest year (module 04, §7.5)."""
    layer = Layer.objects.filter(slug="health-z").order_by("-year").first()
    if layer is None or layer.year is None:
        return None
    z_band = cached_stats(aoi, layer, 2)
    cls_band = cached_stats(aoi, layer, 4, categorical=True)
    if z_band is None or cls_band is None:
        return PENDING
    if not z_band.get("count") or z_band.get("mean") is None:
        return None
    shares = class_shares(cls_band)
    stressed = shares.get(2, 0.0) + shares.get(3, 0.0)
    baseline = "–".join(str(y) for y in layer.legend_json.get("baseline_years", []))
    return {
        "key": "forest_ndvi_z",
        "value": round(float(z_band["mean"]) / 100.0, 2),
        "unit": "z",
        "ci95": None,
        "confidence": "medium",
        "as_of": (layer.date_end or timezone.now().date()).isoformat(),
        "method": (
            f"S2 NDVI z per 16-day window vs {baseline} (60 m), mean over the module 01 forest"
            f" mask; TiTiler statistics at ≤{MAX_SIZE} px"
        ),
        "sources": ["sentinel2_l2a", "cloud_score_plus"],
        "explanation_mn": (
            f"{layer.year} оны зун ойн NDVI {baseline} оны дунджаас стандарт хазайлтаар"
            f" {float(z_band['mean']) / 100.0:+.2f}; ойн {stressed:.0%} нь стресстэй (z < −1),"
            f" {shares.get(3, 0.0):.0%} нь хүнд (z ≤ −2)."
        ),
        "explanation_en": (
            f"Summer {layer.year} forest NDVI was {float(z_band['mean']) / 100.0:+.2f} standard"
            f" deviations from {baseline}; {stressed:.0%} of the forest is stressed (z < −1),"
            f" {shares.get(3, 0.0):.0%} severely (z ≤ −2)."
        ),
    }


def forest_biomass_metric(aoi: Aoi) -> dict[str, Any] | str | None:
    """Mean above-ground biomass (Mg/ha) on forest in the AOI with its 90 % band (module 06)."""
    layer = Layer.objects.filter(slug="biomass").order_by("-year").first()
    if layer is None:
        return None
    bands = [cached_stats(aoi, layer, b) for b in (1, 2, 3)]
    if any(b is None for b in bands):
        return PENDING
    if any(b is None or not b.get("count") or b.get("mean") is None for b in bands):
        return None
    agb, lower, upper = (float(b["mean"]) / 10.0 for b in bands if b is not None)
    cf = float(layer.legend_json.get("carbon_fraction", 0.47))
    return {
        "key": "forest_agb",
        "value": round(agb, 1),
        "unit": "mg_ha",
        "ci95": None,
        "confidence": "medium",
        "as_of": (layer.date_end or timezone.now().date()).isoformat(),
        "method": (
            "GEDI L4A + S2 2025 XGBoost (10 km block CV), mean over the module 01 forest mask;"
            f" 90 % band from quantile regression; TiTiler statistics at ≤{MAX_SIZE} px"
        ),
        "sources": ["gedi", "sentinel2_l2a", "copernicus_dem_glo30"],
        "explanation_mn": (
            f"Ойн дундаж газар дээрх биомасс {agb:.0f} Mg/га (90% зурвас {lower:.0f}–{upper:.0f});"
            f" нүүрстөрөгч ≈ {agb * cf:.0f} t C/га (CF {cf}). Газар доорх хэсгийг тооцоогүй."
        ),
        "explanation_en": (
            f"Mean forest above-ground biomass {agb:.0f} Mg/ha (90% band {lower:.0f}–{upper:.0f});"
            f" carbon ≈ {agb * cf:.0f} t C/ha (CF {cf}). Below-ground biomass not included."
        ),
    }


MEASURED: dict[str, Any] = {
    "m01": forest_area_metric,
    "m03": forest_fire_metric,
    "m04": forest_health_metric,
    "m06": forest_biomass_metric,
}


def build_summary(aoi: Aoi) -> dict[str, Any]:
    """Summary payload consumed directly by the right-hand panel."""
    latest: dict[str, AnalysisRun] = {}
    done = AnalysisRun.objects.filter(aoi=aoi, status=AnalysisRun.Status.DONE)
    for done_run in done.order_by("finished_at"):
        latest[done_run.module] = done_run
    layer_slugs: dict[str, list[str]] = {}
    for module, slug in Layer.objects.order_by().values_list("module", "slug").distinct():
        layer_slugs.setdefault(module, []).append(slug)

    modules = []
    for info in MODULES:
        run = latest.get(info.id.value)
        model = model_brief(info.id.value)
        measured = MEASURED.get(info.id.value)
        pending = False
        if run is not None and run.result_json:
            module_status = "ready"
            metrics = list(run.result_json.get("metrics", []))
            as_of = run.finished_at.isoformat() if run.finished_at else None
        else:
            metric = measured(aoi) if measured else None
            pending = metric == PENDING
            metrics = [metric] if isinstance(metric, dict) else []
            ready = bool(metrics) or model is not None or info.id.value in layer_slugs
            idle = "not_computed" if info.mvp else "planned"
            module_status = "ready" if ready else idle
            as_of = None
        modules.append(
            {
                "module": info.id.value,
                "slug": info.slug,
                "mvp": info.mvp,
                "phase": info.phase,
                "status": module_status,
                "computed_at": as_of,
                "metrics": metrics,
                "layers": sorted(layer_slugs.get(info.id.value, [])),
                "model": model,
                "pending": pending,
            }
        )
    return {
        "aoi": {
            "id": aoi.pk,
            "name_mn": aoi.name_mn,
            "is_pilot": aoi.is_pilot,
            "area": aoi_area_metric(aoi),
        },
        "modules": modules,
        "generated_at": timezone.now().isoformat(),
        "system_version": settings.MFIS_VERSION,
    }
