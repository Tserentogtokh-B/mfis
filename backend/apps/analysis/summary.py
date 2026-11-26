"""AOI summary: one card per module in the unified metric format (CLAUDE.md §9.1, §10).

Phase 0 has no computed results yet, so modules report ``status = "not_computed"`` (or
``"planned"`` for phase-2 modules) and carry no numbers — numbers are never invented.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.utils import timezone

from apps.analysis.models import AnalysisRun
from apps.aoi.models import Aoi
from apps.common.modules import MODULES
from apps.layers.models import Layer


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


def build_summary(aoi: Aoi) -> dict[str, Any]:
    """Summary payload consumed directly by the right-hand panel."""
    latest: dict[str, AnalysisRun] = {}
    done = AnalysisRun.objects.filter(aoi=aoi, status=AnalysisRun.Status.DONE)
    for done_run in done.order_by("finished_at"):
        latest[done_run.module] = done_run
    layer_slugs: dict[str, list[str]] = {}
    for module, slug in Layer.objects.values_list("module", "slug").distinct():
        layer_slugs.setdefault(module, []).append(slug)

    modules = []
    for info in MODULES:
        run = latest.get(info.id.value)
        if run is not None and run.result_json:
            module_status = "ready"
            metrics = list(run.result_json.get("metrics", []))
            as_of = run.finished_at.isoformat() if run.finished_at else None
        else:
            module_status = "not_computed" if info.mvp else "planned"
            metrics = []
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
