"""National metrics for any AOI: tree cover (ESA WorldCover 2021) and loss (Hansen v1.13).

Admin-unit AOIs read the exact full-resolution statistics of ``admin_stat`` (computed in the
equal-area projection, ``pipelines/layers/national.py``); drawn AOIs use TiTiler statistics of
the national COGs. These are mapped areas of global products, not sample-based estimates, so
they carry "low" confidence; the module 01 reference sample measured how they behave in the
pilot (WorldCover finds about three quarters of the forest, docs/methods.md 1b.7).
"""

from __future__ import annotations

from typing import Any

from apps.aoi.models import AdminStat, Aoi
from apps.layers.coverage import MIN_COVERAGE, coverage
from apps.layers.models import Layer
from apps.layers.zonal import ALL_BANDS, MAX_SIZE, cached_stats

PENDING = "pending"
OUTSIDE = "outside"
LOSS_SLUG = "national-loss-year"
TREE_SLUG = "national-tree-cover"
FIRST_LOSS_YEAR = 2001


def _admin_stats(aoi: Aoi) -> dict[str, Any] | None:
    if aoi.admin_unit_id is None:
        return None
    row = AdminStat.objects.filter(admin_unit_id=aoi.admin_unit_id).first()
    return dict(row.stats_json) if row else None


def _layer(slug: str, aoi: Aoi) -> Layer | str | None:
    layer = Layer.objects.filter(slug=slug).order_by("-year").first()
    if layer is None:
        return None
    if coverage(aoi, layer) < MIN_COVERAGE:
        return OUTSIDE
    return layer


def _pilot_note(brief: dict[str, Any] | None) -> tuple[str, str]:
    acc = ((brief or {}).get("forest_area") or {}).get("worldcover_accuracy")
    if not acc:
        return "", ""
    pa = float(acc["producers_forest"])
    return (
        f" Хэнтийн туршилтын бүсэд WorldCover жинхэнэ ойн {pa:.0%}-ийг илрүүлсэн тул бодит ой"
        " үүнээс их байж болно.",
        f" In the Khentii pilot WorldCover found {pa:.0%} of the actual forest, so the true"
        " forest area may be larger.",
    )


def tree_cover_metric(aoi: Aoi, brief: dict[str, Any] | None) -> dict[str, Any] | str | None:
    """Tree-cover area of the AOI from ESA WorldCover 2021 (mapped, not area-adjusted)."""
    layer = _layer(TREE_SLUG, aoi)
    if not isinstance(layer, Layer):
        return layer
    stats = _admin_stats(aoi)
    if stats is not None and stats.get("area_ha"):
        tree_ha = float(stats["tree_cover_ha"])
        area_ha = float(stats["area_ha"])
        method = "ESA WorldCover v200 tree-cover share per 30 m cell, EPSG:6933, full resolution"
    else:
        band = cached_stats(aoi, layer, 1)
        if band is None:
            return PENDING
        if not band.get("count") or band.get("mean") is None:
            return None
        area_ha = float(aoi.area_ha)
        tree_ha = float(band["mean"]) / 100.0 * area_ha
        method = f"ESA WorldCover v200 tree-cover share, TiTiler statistics at ≤{MAX_SIZE} px"
    share = tree_ha / area_ha if area_ha else 0.0
    note_mn, note_en = _pilot_note(brief)
    return {
        "key": "tree_cover_area",
        "value": round(tree_ha),
        "unit": "ha",
        "ci95": None,
        "confidence": "low",
        "as_of": "2021-12-31",
        "method": method,
        "sources": ["esa_worldcover"],
        "explanation_mn": f"2021 оны WorldCover-оор бүсийн {share:.1%} нь модтой.{note_mn}",
        "explanation_en": f"WorldCover 2021 maps {share:.1%} of the area as tree cover.{note_en}",
    }


def _loss_series(by_year: dict[str, float]) -> tuple[list[int], list[float]]:
    years = list(range(FIRST_LOSS_YEAR, FIRST_LOSS_YEAR + 25))
    return years, [round(float(by_year.get(str(y), 0.0)), 2) for y in years]


def tree_loss_metric(aoi: Aoi) -> dict[str, Any] | str | None:
    """Hansen tree-cover loss area 2001-2025 in the AOI, with the yearly series."""
    layer = _layer(LOSS_SLUG, aoi)
    if not isinstance(layer, Layer):
        return layer
    stats = _admin_stats(aoi)
    if stats is not None and "loss_ha_by_year" in stats:
        by_year = {k: float(v) for k, v in stats["loss_ha_by_year"].items()}
        method = "Hansen GFC v1.13 lossyear, 30 m EPSG:6933, full resolution"
    else:
        band = cached_stats(aoi, layer, 1, categorical=True)
        if band is None:
            return PENDING
        counts, values = band.get("histogram", [[], []])
        total = float(sum(counts))
        if total <= 0:
            return None
        area_ha = float(aoi.area_ha)
        by_year = {
            str(2000 + int(v)): float(c) / total * area_ha
            for c, v in zip(counts, values, strict=True)
            if 1 <= int(v) <= 25
        }
        method = f"Hansen GFC v1.13 lossyear shares, TiTiler histogram at ≤{MAX_SIZE} px"
    years, values_ha = _loss_series(by_year)
    total_ha = sum(values_ha)
    if total_ha <= 0:
        peak_mn = "Хорогдол бүртгэгдээгүй."
        peak_en = "No loss recorded."
    else:
        peak = max(range(len(years)), key=lambda i: values_ha[i])
        share = values_ha[peak] / total_ha
        peak_mn = f"Хамгийн их нь {years[peak]} онд: {values_ha[peak]:,.0f} га ({share:.0%})."
        peak_en = f"Largest in {years[peak]}: {values_ha[peak]:,.0f} ha ({share:.0%})."
    return {
        "key": "tree_cover_loss",
        "value": round(total_ha),
        "unit": "ha",
        "ci95": None,
        "confidence": "low",
        "as_of": "2025-12-31",
        "method": method,
        "sources": ["hansen_gfc"],
        "series": {"x": years, "y": values_ha, "unit": "ha", "kind": "bar"},
        "explanation_mn": (
            f"2001–2025 онд {total_ha:,.0f} га модны бүрхэвч хорогдсон (Hansen). {peak_mn}"
            " Сийрэг шинэсэн ойн хорогдлыг дутуу бүртгэдэг."
        ),
        "explanation_en": (
            f"{total_ha:,.0f} ha of tree cover was lost in 2001–2025 (Hansen). {peak_en}"
            " Loss in sparse larch forest is under-recorded."
        ),
    }


FWI_CLASSES_MN = ("Бага", "Дунд", "Өндөр", "Маш өндөр", "Онцгой")
FWI_CLASSES_EN = ("Low", "Moderate", "High", "Very high", "Extreme")


def fwi_class(value: float, bounds: list[float]) -> int:
    """1-5 danger class of an FWI value (EFFIS/GWIS bounds, top two merged)."""
    return 1 + sum(value >= b for b in bounds)


def fwi_metric(aoi: Aoi) -> dict[str, Any] | str | None:
    """Mean FWI of the AOI on the newest in-season ERA5-Land day, with the season series."""
    latest = _layer("fwi-latest", aoi)
    if not isinstance(latest, Layer):
        return latest
    band = cached_stats(aoi, latest, 1)
    if band is None:
        return PENDING
    if not band.get("count") or band.get("mean") is None:
        return None  # no in-season cell in the AOI on that day
    legend = latest.legend_json
    bounds = [float(b) for b in legend.get("class_bounds", [11.2, 21.3, 38.0, 50.0])]
    value = float(band["mean"]) / 10.0
    cls = fwi_class(value, bounds)
    day = str(legend.get("date", ""))
    newest = str(legend.get("newest_era5_day", day))
    series = None
    daily = Layer.objects.filter(slug="fwi-daily").order_by("-year").first()
    if daily is not None:
        allb = cached_stats(aoi, daily, ALL_BANDS)
        if allb is None:
            return PENDING
        dates = list(daily.legend_json.get("dates", []))
        means = [b.get("mean") for b in allb.get("bands", [])]
        if dates and len(dates) == len(means):
            series = {
                "x": dates,
                "y": [round(float(m) / 10.0, 1) if m is not None else None for m in means],
                "unit": "FWI",
                "kind": "line",
                "thresholds": bounds,
            }
    ended_mn = ended_en = ""
    if newest > day:
        ended_mn = f" {newest} хүртэлх өдрүүдэд түймрийн улирал дууссан (цас)."
        ended_en = f" The fire season had ended by {newest} (snow)."
    return {
        "key": "fwi_latest",
        "value": round(value, 1),
        "unit": "fwi",
        "ci95": None,
        "confidence": "medium",
        "as_of": day,
        "method": (
            "ERA5-Land noon (04:00 UTC) -> xclim CFFWIS, GFWED season; EFFIS/GWIS classes;"
            f" TiTiler statistics at ≤{MAX_SIZE} px"
        ),
        "sources": ["era5_land"],
        "series": series,
        "explanation_mn": (
            f"{day}-ны түймрийн цаг агаарын индекс {value:.1f} — «{FWI_CLASSES_MN[cls - 1]}»"
            f" анги (EFFIS/GWIS). ERA5-Land ~5 хоногийн хоцролттой.{ended_mn}"
        ),
        "explanation_en": (
            f'Fire Weather Index on {day}: {value:.1f} — "{FWI_CLASSES_EN[cls - 1]}"'
            f" (EFFIS/GWIS). ERA5-Land lags about 5 days.{ended_en}"
        ),
    }
