"""Module 07 PDF report (CLAUDE.md §9.6) rendered with WeasyPrint.

Structure: 1. summary with the AOI map; 2. one block per module in the card format of §9.1;
3. rule-based recommendations with their conditions; 4. methods and accuracy (model briefs);
5. mandatory attributions (§4.3), date, system version and the decision-support disclaimer.
Every number comes from ``build_summary`` (the same payload as the dashboard).
"""

from __future__ import annotations

import base64
import json
import logging
import math
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import timezone

from apps.analysis.summary import build_summary
from apps.aoi.models import Aoi
from apps.common.views import load_sources
from apps.reports.rules import recommendations
from apps.reports.texts import MODULE_TEXT, TEXT

log = logging.getLogger(__name__)

MAP_WIDTH = 900
PENDING_WAIT_S = 45
TREE_COVER_COG = "/data/cog/national/tree_cover_2021.tif"
UNITS = {
    "mn": {"ha": "га", "count": "илрэл", "mg_ha": "Mg/га", "z": "σ", "fwi": "FWI"},
    "en": {"ha": "ha", "count": "detections", "mg_ha": "Mg/ha", "z": "σ", "fwi": "FWI"},
}
CONFIDENCE = {
    "mn": {"high": "Өндөр", "medium": "Дунд", "low": "Бага"},
    "en": {"high": "High", "medium": "Medium", "low": "Low"},
}


def fmt_number(value: float, digits: int = 0) -> str:
    """Thousands separator and fixed decimals (same as the UI's Intl.NumberFormat)."""
    return f"{value:,.{digits}f}"


def _digits(unit: str) -> int:
    return {"z": 2, "fwi": 1, "mg_ha": 1}.get(unit, 0)


def summary_when_ready(aoi: Aoi) -> dict[str, Any]:
    """Build the summary, waiting up to ``PENDING_WAIT_S`` for zonal statistics on the worker."""
    deadline = time.monotonic() + PENDING_WAIT_S
    summary = build_summary(aoi)
    while any(m["pending"] for m in summary["modules"]) and time.monotonic() < deadline:
        time.sleep(3)
        summary = build_summary(aoi)
    return summary


def aoi_map(aoi: Aoi) -> dict[str, Any] | None:
    """AOI map: national tree cover from TiTiler (EPSG:4326 bbox image) + the AOI outline."""
    minx, miny, maxx, maxy = aoi.geom.extent
    pad_x, pad_y = (maxx - minx) * 0.06, (maxy - miny) * 0.06
    minx, miny, maxx, maxy = minx - pad_x, miny - pad_y, maxx + pad_x, maxy + pad_y
    mid = math.radians((miny + maxy) / 2)
    height = max(200, min(560, round(MAP_WIDTH * (maxy - miny) / ((maxx - minx) * math.cos(mid)))))
    colormap = {str(v): [129, 199, 132, 160] for v in range(10, 50)}
    colormap.update({str(v): [46, 125, 50, 200] for v in range(50, 101)})
    query = urlencode({"url": f"file://{TREE_COVER_COG}", "colormap": json.dumps(colormap)})
    url = (
        f"{settings.MFIS_TITILER_INTERNAL_URL}/cog/bbox/{minx},{miny},{maxx},{maxy}/"
        f"{MAP_WIDTH}x{height}.png?{query}"
    )
    if not url.startswith(("http://", "https://")):
        return None
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310 - scheme checked
            png = resp.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        log.warning("report map for AOI %s failed: %s", aoi.pk, exc)
        png = b""

    def project(lon: float, lat: float) -> str:
        x = (lon - minx) / (maxx - minx) * MAP_WIDTH
        y = (maxy - lat) / (maxy - miny) * height
        return f"{x:.1f},{y:.1f}"

    paths = []
    for polygon in aoi.geom.coords:  # MultiPolygon -> polygons -> rings -> (lon, lat)
        for ring in polygon:
            paths.append("M" + " L".join(project(x, y) for x, y in ring) + " Z")
    return {
        "png": base64.b64encode(png).decode() if png else "",
        "width": MAP_WIDTH,
        "height": height,
        "path": " ".join(paths),
    }


def _metric_view(metric: dict[str, Any], locale: str) -> dict[str, Any]:
    unit = str(metric["unit"])
    digits = _digits(unit)
    label = UNITS[locale].get(unit, unit)
    ci = metric.get("ci95")
    interval = metric.get("interval")
    return {
        "key": metric["key"],
        "value": f"{fmt_number(float(metric['value']), digits)} {label}",
        "ci": f"{fmt_number(ci[0], digits)}–{fmt_number(ci[1], digits)} {label}" if ci else "",
        "interval": (
            f"{round(interval['level'] * 100)}%: {fmt_number(interval['bounds'][0], digits)}–"
            f"{fmt_number(interval['bounds'][1], digits)} {label}"
            if interval
            else ""
        ),
        "explanation": metric.get(f"explanation_{locale}") or metric.get("explanation_mn", ""),
        "confidence": CONFIDENCE[locale][metric["confidence"]],
        "confidence_key": metric["confidence"],
        "as_of": metric["as_of"],
        "method": metric["method"],
        "sources": ", ".join(metric["sources"]),
    }


def context(aoi: Aoi, locale: str) -> dict[str, Any]:
    """Template context of the report."""
    summary = summary_when_ready(aoi)
    tx = TEXT[locale]
    modules = []
    for m in summary["modules"]:
        texts = MODULE_TEXT[locale].get(m["module"])
        if texts is None or m["module"] == "m07":
            continue
        if not m["metrics"] and m["status"] in {"planned"}:
            continue
        brief = m.get("model") or {}
        modules.append(
            {
                "id": m["module"][1:],
                "name": texts["name"],
                "question": texts["question"],
                "status": m["status"],
                "metrics": [_metric_view(x, locale) for x in m["metrics"]],
                "empty": tx["outside"] if m["status"] == "outside" else tx["no_value"],
                "model": (
                    f"{brief.get('name', '')} {brief.get('version', '')} —"
                    f" {tx['confidence']}: {CONFIDENCE[locale][brief['confidence']]}"
                    if brief.get("confidence")
                    else ""
                ),
                "warning": (
                    tx["pilot_warning"].format(
                        auc=brief["pilot_warning"]["roc_auc"],
                        lo=brief["pilot_warning"]["ci95"][0],
                        hi=brief["pilot_warning"]["ci95"][1],
                    )
                    if brief.get("pilot_warning")
                    else ""
                ),
                "validation": [
                    f"{v['key']}: {fmt_number(float(v['value']), 3)}"
                    + (
                        f" ({fmt_number(v['ci95'][0], 3)}–{fmt_number(v['ci95'][1], 3)})"
                        if v.get("ci95")
                        else ""
                    )
                    + (f", n = {v['n']:,}" if v.get("n") else "")
                    for v in brief.get("validation", [])
                ],
            }
        )
    area = summary["aoi"]["area"]
    headline = [
        line for m in modules for line in (x["explanation"] for x in m["metrics"][:1]) if line
    ]
    return {
        "tx": tx,
        "locale": locale,
        "aoi_name": summary["aoi"]["name_mn"],
        "area": f"{fmt_number(float(area['value']))} {UNITS[locale]['ha']}",
        "headline": headline[:5],
        "map": aoi_map(aoi),
        "modules": modules,
        "recommendations": recommendations(summary, locale),
        "sources": load_sources(),
        "generated": timezone.localtime().strftime("%Y-%m-%d %H:%M"),
        "version": summary["system_version"],
    }


def render_pdf(aoi: Aoi, locale: str, dest: Path) -> Path:
    """Render the report of ``aoi`` to ``dest`` (PDF)."""
    from weasyprint import HTML

    html = render_to_string("reports/aoi_report.html", context(aoi, locale))
    dest.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html, base_url=str(settings.BASE_DIR)).write_pdf(str(dest))
    return dest
