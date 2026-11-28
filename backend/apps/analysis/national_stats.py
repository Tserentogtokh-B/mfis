"""Country-level facts for the landing page: ``GET /stats/national``.

Every number comes from the same stores as the dashboard: the exact national statistics of
``admin_stat`` (ESA WorldCover 2021 tree cover and Hansen GFC v1.13 loss in the equal-area
projection, ``pipelines/layers/national.py``) and the module 01 model brief (reference-sample
accuracy of our map and of the two global products, docs/methods.md 1b.7). Each value carries
its unit, date, source and confidence like the metric format of CLAUDE.md §10.
"""

from __future__ import annotations

import json
from typing import Any

from apps.analysis.national import loss_series
from apps.analysis.summary import model_brief
from apps.aoi.models import AdminStat, AdminUnit

TOP_AIMAGS = 5
OUTLINE_TOLERANCE_DEG = 0.03  # simplification of the country outline for the landing map


def _share(part: float, whole: float) -> float:
    return round(part / whole, 4) if whole else 0.0


def _country() -> tuple[AdminUnit, dict[str, Any]] | None:
    row = (
        AdminStat.objects.select_related("admin_unit")
        .filter(admin_unit__level=AdminUnit.Level.COUNTRY)
        .first()
    )
    if row is None or not row.stats_json.get("area_ha"):
        return None
    return row.admin_unit, dict(row.stats_json)


def _outline(unit: AdminUnit) -> dict[str, Any]:
    """Simplified country outline (GeoJSON, EPSG:4326, 3 decimals) for the landing map."""
    simple = json.loads(unit.geom.simplify(OUTLINE_TOLERANCE_DEG, preserve_topology=True).json)
    polygons = (
        simple["coordinates"] if simple["type"] == "MultiPolygon" else [simple["coordinates"]]
    )
    rings = [
        [[[round(x, 3), round(y, 3)] for x, y in ring] for ring in polygon] for polygon in polygons
    ]
    return {"type": "MultiPolygon", "coordinates": rings}


def _top_aimags() -> list[dict[str, Any]]:
    rows = AdminStat.objects.select_related("admin_unit").filter(
        admin_unit__level=AdminUnit.Level.AIMAG
    )
    items: list[dict[str, Any]] = [
        {
            "name_mn": r.admin_unit.name_mn,
            "name_en": r.admin_unit.name_en,
            "tree_cover_ha": round(float(r.stats_json.get("tree_cover_ha", 0.0))),
            "tree_share": _share(
                float(r.stats_json.get("tree_cover_ha", 0.0)),
                float(r.stats_json.get("area_ha", 0.0)),
            ),
        }
        for r in rows
        if r.stats_json.get("area_ha")
    ]
    items.sort(key=lambda x: x["tree_cover_ha"], reverse=True)
    return items[:TOP_AIMAGS]


def _product(
    key: str, oa: float, oa_ci: list[float] | None, pa: float, pa_ci: list[float] | None
) -> dict[str, Any]:
    return {
        "key": key,
        "oa": round(float(oa), 4),
        "oa_ci95": [round(float(v), 4) for v in oa_ci] if oa_ci else None,
        "pa_forest": round(float(pa), 4),
        "pa_forest_ci95": [round(float(v), 4) for v in pa_ci] if pa_ci else None,
    }


def _accuracy() -> dict[str, Any] | None:
    """Pilot reference-sample accuracy of our map vs. the two global products (module 01)."""
    brief = model_brief("m01")
    area = (brief or {}).get("forest_area")
    if brief is None or not area:
        return None
    validation = {v["key"]: v for v in brief.get("validation", [])}
    oa, pa = validation.get("oa_reference"), validation.get("pa_forest_reference")
    if oa is None or pa is None:
        return None
    products = [_product("mfis_rf", oa["value"], oa.get("ci95"), pa["value"], pa.get("ci95"))]
    for key, field in (("worldcover", "worldcover_accuracy"), ("hansen", "hansen_accuracy")):
        acc = area.get(field)
        if acc:
            products.append(
                _product(
                    key,
                    acc["oa"],
                    acc.get("oa_ci95"),
                    acc["producers_forest"],
                    acc.get("producers_forest_ci95"),
                )
            )
    return {
        "region_mn": "Хэнтийн туршилтын бүс",
        "region_en": "Khentii pilot area",
        "n": int(area.get("n_used") or oa.get("n") or 0),
        "interpreters": int(area.get("n_interpreters") or 1),
        "as_of": str(area.get("as_of", "")),
        "confidence": str(brief["confidence"]),
        "method": "stratified estimators (Olofsson 2014; Stehman 2014), 95% CI",
        "products": products,
        "forest_area": {
            "value": round(float(area["value"])),
            "unit": "ha",
            "ci95": [round(float(v)) for v in area["ci95"]],
        },
    }


def national_stats() -> dict[str, Any]:
    """Landing-page facts; sections whose inputs are missing are ``None``."""
    found = _country()
    tree_cover = loss = outline = None
    if found is not None:
        unit, stats = found
        outline = _outline(unit)
        area_ha = float(stats["area_ha"])
        tree_ha = float(stats.get("tree_cover_ha", 0.0))
        tree_cover = {
            "name_mn": unit.name_mn,
            "name_en": unit.name_en,
            "area_ha": round(area_ha),
            "value": round(tree_ha),
            "unit": "ha",
            "share": _share(tree_ha, area_ha),
            "ci95": None,
            "confidence": "low",
            "as_of": "2021-12-31",
            "sources": ["esa_worldcover"],
            "method": "ESA WorldCover v200 tree-cover share per 30 m cell, EPSG:6933",
        }
        years, values = loss_series(
            {k: float(v) for k, v in stats.get("loss_ha_by_year", {}).items()}
        )
        total = sum(values)
        peak = max(range(len(years)), key=lambda i: values[i]) if total > 0 else None
        loss = {
            "years": years,
            "values_ha": values,
            "value": round(total),
            "unit": "ha",
            "peak_year": years[peak] if peak is not None else None,
            "peak_ha": round(values[peak]) if peak is not None else None,
            "ci95": None,
            "confidence": "low",
            "as_of": "2025-12-31",
            "sources": ["hansen_gfc"],
            "method": "Hansen GFC v1.13 lossyear, 30 m EPSG:6933",
        }
    return {
        "tree_cover": tree_cover,
        "loss": loss,
        "top_aimags": _top_aimags(),
        "accuracy": _accuracy(),
        "outline": outline,
    }
