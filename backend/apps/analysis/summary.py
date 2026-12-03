"""AOI summary: one card per module in the unified metric format (CLAUDE.md §9.1, §10).

Numbers come only from measured data or registered model runs, never invented:

* ``metrics`` — AOI-specific measured quantities (e.g. VIIRS forest fire detections inside
  the AOI, computed live in PostGIS) or results of a finished ``analysis_run``;
* ``model`` — the latest registered model's brief (headline validation numbers, confidence,
  acceptance target; written by ``pipelines/models/registry.py``).

A module with neither stays ``not_computed`` (``planned`` for later-phase modules). A module
whose layers do not cover the AOI (``apps.layers.coverage``) is ``outside``: no value is
derived from a sliver of a pilot raster.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db.models import Count, Max, Q
from django.db.models.functions import ExtractYear
from django.utils import timezone

from apps.analysis.models import AnalysisRun, ModelRegistry
from apps.analysis.national import fwi_metric, tree_cover_metric, tree_loss_metric
from apps.aoi.models import Aoi
from apps.common.estimators import synthetic_area
from apps.common.modules import MODULES
from apps.fires.models import FireEvent
from apps.layers.coverage import FULL_COVERAGE, MIN_COVERAGE, coverage
from apps.layers.models import Layer
from apps.layers.zonal import MAX_SIZE, cached_stats, class_shares

# A measured metric whose zonal statistics are still being computed on the worker.
PENDING = "pending"
# A measured metric whose layer does not cover the AOI.
OUTSIDE = "outside"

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
        "method": (
            "NASA FIRMS VIIRS 375 m (n/h); forest = ESA WorldCover 2021 tree cover >= 50 % of"
            " the 375 m footprint"
        ),
        "sources": ["firms_viirs", "esa_worldcover"],
        "explanation_mn": (
            f"Хамгийн олон нь {top['year']} онд: {top['n']:,} илрэл ({share:.0%}). VIIRS нь үүл,"
            " жижиг болон газрын түймрийг алгасаж болно."
        ),
        "explanation_en": (
            f"Most in {top['year']}: {top['n']:,} detections ({share:.0%}). VIIRS can miss fires"
            " under cloud and small or ground fires."
        ),
    }


def covered_layer(aoi: Aoi, slug: str) -> tuple[Layer, float] | str | None:
    """Latest layer ``slug`` and its coverage of the AOI, ``OUTSIDE`` or ``None``."""
    layer = Layer.objects.filter(slug=slug).order_by("-year").first()
    if layer is None:
        return None
    share = coverage(aoi, layer)
    if share < MIN_COVERAGE:
        return OUTSIDE
    return layer, share


def note_coverage(metric: dict[str, Any], share: float) -> dict[str, Any]:
    """Attach the covered share to a metric whose layer covers only part of the AOI."""
    if share >= FULL_COVERAGE:
        return metric
    pct = f"{share:.0%}"
    return {
        **metric,
        "coverage": round(share, 3),
        "explanation_mn": f"{metric.get('explanation_mn', '')} Бүсийн {pct}-д л өгөгдөл бий.",
        "explanation_en": f"{metric.get('explanation_en', '')} Data cover {pct} of the area.",
    }


RECENT_DAYS = 7


def recent_fire_metric(aoi: Aoi) -> dict[str, Any] | None:
    """VIIRS detections (n/h) in the AOI during the last ``RECENT_DAYS`` days (NRT feed)."""
    now = timezone.now()
    qs = FireEvent.objects.filter(
        geom__within=aoi.geom,
        confidence__in=CONFIDENT_FIRES,
        acq_datetime__gte=now - timedelta(days=RECENT_DAYS),
    )
    agg = qs.aggregate(
        n=Count("id"),
        forest=Count("id", filter=Q(in_forest=True)),
        day=Count("id", filter=Q(acq_datetime__gte=now - timedelta(hours=24))),
        last=Max("acq_datetime"),
    )
    latest = FireEvent.objects.aggregate(last=Max("acq_datetime"))["last"]
    if latest is None or latest < now - timedelta(days=RECENT_DAYS):
        return None  # the near-real-time feed is not running: no claim about recent days
    n = int(agg["n"])
    last_mn = last_en = ""
    if agg["last"] is not None:
        stamp = timezone.localtime(agg["last"]).strftime("%Y-%m-%d %H:%M")
        last_mn = f" Сүүлийн илрэл: {stamp} (Улаанбаатарын цаг)."
        last_en = f" Latest detection: {stamp} (Ulaanbaatar time)."
    return {
        "key": "recent_fire_detections",
        "value": float(agg["forest"]),
        "forest": int(agg["forest"]),
        "day": int(agg["day"]),
        "unit": "count",
        "ci95": None,
        "confidence": "medium",
        "as_of": timezone.localtime(latest).date().isoformat(),
        "method": "NASA FIRMS VIIRS NRT (NOAA-20/21, n/h), refreshed every 15 min",
        "sources": ["firms_viirs"],
        "explanation_mn": (
            f"Сүүлийн {RECENT_DAYS} хоногт {n} илрэл, үүнээс ойд {agg['forest']}; сүүлийн"
            f" 24 цагт {agg['day']}.{last_mn}"
        ),
        "explanation_en": (
            f"{n} detections in the last {RECENT_DAYS} days, {agg['forest']} in forest;"
            f" {agg['day']} in the last 24 h.{last_en}"
        ),
    }


# Layer that shows where a module's model was applied (its map); the model brief is shown
# only for AOIs that this layer covers.
MODEL_LAYER = {"m01": "forest-mask", "m04": "health-z", "m06": "biomass"}


def model_covers(aoi: Aoi, module: str) -> bool:
    """True when the module's model map covers the AOI (or the module has no such map)."""
    slug = MODEL_LAYER.get(module)
    if slug is None:
        return True
    layer = Layer.objects.filter(slug=slug).order_by("-year").first()
    return layer is None or coverage(aoi, layer) >= MIN_COVERAGE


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


def forest_area_metric(aoi: Aoi) -> dict[str, Any] | str | None:
    """Forest area from the module 01 map and its reference sample (§7.8).

    * Pilot AOI: the Olofsson et al. (2014) estimate of the sample's population.
    * AOI inside the pilot (coverage >= ``FULL_COVERAGE``): the synthetic estimate
      A(D) = sum_i A_i(D) n_i,forest / n_i. from the mapped class areas inside the AOI, which
      assumes the pilot's stratum error rates hold in the AOI (``area_estimation``).
    """
    brief = model_brief("m01")
    area = (brief or {}).get("forest_area")
    if brief is None or not area:
        return None
    found = covered_layer(aoi, "forest-mask")
    if not isinstance(found, tuple):
        return found
    layer, share = found
    oa, n = float(area["oa"]), int(area["n_used"])
    single = area.get("n_interpreters") == 1
    as_of = layer.date_end.isoformat() if layer.date_end else area.get("as_of")
    year = layer.year or ""
    if aoi.is_pilot:
        value, ci = float(area["value"]), [float(v) for v in area["ci95"]]
        total = float(area["total_mapped_ha"])
        method = f"{brief['name']} {brief['version']} + area-adjusted (Olofsson 2014)"
        confidence = str(brief["confidence"])
        extra_mn = extra_en = ""
    else:
        if share < FULL_COVERAGE:
            return OUTSIDE
        hist = cached_stats(aoi, layer, 1, categorical=True)
        if hist is None:
            return PENDING
        counts, values = hist.get("histogram", [[], []])
        cell_ha = float(area.get("cell_ha") or 0.09)
        by_class = {int(v): float(c) * cell_ha for c, v in zip(counts, values, strict=True)}
        class_area = [by_class.get(0, 0.0), by_class.get(1, 0.0)]
        total = sum(class_area)
        if total <= 0:
            return None
        value, se = synthetic_area(class_area, area["confusion"], 1)
        ci = [max(value - 1.96 * se, 0.0), value + 1.96 * se]
        method = (
            f"{brief['name']} {brief['version']} + synthetic estimate with the pilot's"
            f" stratum error rates (Olofsson 2014 rates); TiTiler histogram at ≤{MAX_SIZE} px"
        )
        confidence = "low"
        extra_mn = " Туршилтын бүсийн алдааны хувийг энэ бүсэд ижил гэж үзсэн."
        extra_en = " Assumes the pilot's error rates hold in this area."
    share_forest = value / total
    return {
        "key": "forest_area",
        "value": round(value),
        "unit": "ha",
        "ci95": [round(v) for v in ci],
        "confidence": confidence,
        "as_of": as_of,
        "method": f"{method}, {n} reference points",
        "sources": ["sentinel2_l2a", "copernicus_dem_glo30"],
        "explanation_mn": (
            f"{year} оны зураглалаар бүсийн {share_forest:.0%} нь ой. Лавлах {n} цэгээр шалгасан"
            f" нарийвчлал {oa:.1%}"
            + ("; цэгийг нэг хүн тэмдэглэсэн." if single else ".")
            + extra_mn
        ),
        "explanation_en": (
            f"The {year} map puts {share_forest:.0%} of the area under forest. Accuracy checked"
            f" on {n} reference points: {oa:.1%}"
            + ("; points labelled by one interpreter." if single else ".")
            + extra_en
        ),
    }


def forest_health_metric(aoi: Aoi) -> dict[str, Any] | str | None:
    """Mean summer NDVI anomaly z on forest in the AOI for the latest year (module 04, §7.5)."""
    found = covered_layer(aoi, "health-z")
    if not isinstance(found, tuple):
        return found
    layer, share = found
    if layer.year is None:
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
    metric = {
        "key": "forest_ndvi_z",
        "stressed_share": round(stressed, 4),
        "severe_share": round(shares.get(3, 0.0), 4),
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
    return note_coverage(metric, share)


def forest_biomass_metric(aoi: Aoi) -> dict[str, Any] | str | None:
    """Mean above-ground biomass (Mg/ha) on forest in the AOI with its 90 % interval (module 06).

    The interval of an area mean comes from the block-CV errors of 10 km block means
    (``area_mean_error_quantiles_mg_ha``): [m - q95(e), m - q05(e)]. The per-pixel band of the
    COG is a footprint prediction interval and is not averaged into an area interval.
    """
    found = covered_layer(aoi, "biomass")
    if not isinstance(found, tuple):
        return found
    layer, share = found
    band = cached_stats(aoi, layer, 1)
    if band is None:
        return PENDING
    if not band.get("count") or band.get("mean") is None:
        return None
    agb = float(band["mean"]) / 10.0
    cf = float(layer.legend_json.get("carbon_fraction", 0.47))
    errors = layer.legend_json.get("area_mean_error_quantiles_mg_ha")
    interval: dict[str, Any] | None = None
    if errors:
        e_lo, e_hi = (float(v) for v in errors)
        interval = {
            "level": 0.9,
            "bounds": [round(max(agb - e_hi, 0.0), 1), round(max(agb - e_lo, 0.0), 1)],
            "kind": "area_mean",
        }
    band_mn = (
        f" (90% зурвас {interval['bounds'][0]:.0f}–{interval['bounds'][1]:.0f}, ~10 км блокийн"
        " түвшинд)"
        if interval
        else ""
    )
    band_en = (
        f" (90% interval {interval['bounds'][0]:.0f}–{interval['bounds'][1]:.0f} at ~10 km"
        " block scale)"
        if interval
        else ""
    )
    metric = {
        "key": "forest_agb",
        "value": round(agb, 1),
        "unit": "mg_ha",
        "ci95": None,
        "interval": interval,
        "confidence": "medium",
        "as_of": (layer.date_end or timezone.now().date()).isoformat(),
        "method": (
            "GEDI L4A + S2 2025 XGBoost (10 km block CV), mean over the module 01 forest mask;"
            " 90 % area-mean interval from block-mean CV errors;"
            f" TiTiler statistics at ≤{MAX_SIZE} px"
        ),
        "sources": ["gedi", "sentinel2_l2a", "copernicus_dem_glo30"],
        "explanation_mn": (
            f"Ойн дундаж газар дээрх биомасс {agb:.0f} Mg/га{band_mn}; нүүрстөрөгч ≈"
            f" {agb * cf:.0f} t C/га (CF {cf}). Газар доорх хэсгийг тооцоогүй."
        ),
        "explanation_en": (
            f"Mean forest above-ground biomass {agb:.0f} Mg/ha{band_en}; carbon ≈"
            f" {agb * cf:.0f} t C/ha (CF {cf}). Below-ground biomass not included."
        ),
    }
    return note_coverage(metric, share)


# Measured metrics per module, in display order (the first is the card's headline number).
MEASURED: dict[str, list[Callable[[Aoi], dict[str, Any] | str | None]]] = {
    "m01": [forest_area_metric, lambda aoi: tree_cover_metric(aoi, model_brief("m01"))],
    "m02": [tree_loss_metric],
    "m03": [forest_fire_metric, recent_fire_metric, fwi_metric],
    "m04": [forest_health_metric],
    "m06": [forest_biomass_metric],
}


def build_summary(aoi: Aoi) -> dict[str, Any]:
    """Summary payload consumed directly by the right-hand panel.

    Status per module: ``ready`` (at least one number), ``outside`` (its layers do not cover
    the AOI and nothing else applies), ``not_computed`` / ``planned`` otherwise; ``pending``
    is set while zonal statistics are still being computed.
    """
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
        if model is not None and not model_covers(aoi, info.id.value):
            model = None  # a pilot model's validation says nothing about this area
        pending = False
        outside = False
        if run is not None and run.result_json:
            module_status = "ready"
            metrics = list(run.result_json.get("metrics", []))
            as_of = run.finished_at.isoformat() if run.finished_at else None
        else:
            results = [f(aoi) for f in MEASURED.get(info.id.value, [])]
            pending = PENDING in results
            outside = (
                bool(results)
                and all(r in (OUTSIDE, None) for r in results)
                and (OUTSIDE in results)
            )
            metrics = [r for r in results if isinstance(r, dict)]
            idle = "not_computed" if info.mvp else "planned"
            module_status = "ready" if metrics else ("outside" if outside else idle)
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
