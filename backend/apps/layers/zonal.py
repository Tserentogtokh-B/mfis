"""Zonal statistics of a COG layer over an AOI via TiTiler, cached in ``zonal_stat`` (§10).

TiTiler ``POST /cog/statistics`` reads the COG overview that fits ``max_size`` pixels across
the AOI, so values are summaries at reduced resolution (stated in each metric's ``method``).
Results are cached per (AOI, layer) and keyed by band and mode inside ``stats_json``; the cache
is dropped when a layer is re-registered (``load_layers`` replaces the row).
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlencode

from django.conf import settings

from apps.analysis.models import ZonalStat
from apps.aoi.models import Aoi
from apps.layers.models import Layer

log = logging.getLogger(__name__)

MAX_SIZE = 1024
TIMEOUT_S = 60


def _fetch(layer: Layer, aoi: Aoi, bidx: int, categorical: bool) -> dict[str, Any] | None:
    query = {
        "url": f"file://{layer.cog_path}",
        "bidx": bidx,
        "max_size": MAX_SIZE,
        "categorical": str(categorical).lower(),
    }
    url = f"{settings.MFIS_TITILER_INTERNAL_URL}/cog/statistics?{urlencode(query)}"
    body = json.dumps(
        {"type": "Feature", "properties": {}, "geometry": json.loads(aoi.geom.geojson)}
    )
    if not url.startswith(("http://", "https://")):
        msg = f"TiTiler URL must be http(s): {url}"
        raise ValueError(msg)
    req = urllib.request.Request(  # noqa: S310 - scheme checked above
        url, data=body.encode(), headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:  # noqa: S310 - checked
            payload: dict[str, Any] = json.loads(resp.read())
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        log.warning("zonal statistics failed for %s / AOI %s: %s", layer.slug, aoi.pk, exc)
        return None
    stats = payload.get("properties", payload).get("statistics", {})
    band = stats.get(f"b{bidx}")
    return band if isinstance(band, dict) else None


def zonal_stats(
    aoi: Aoi, layer: Layer, bidx: int, *, categorical: bool = False
) -> dict[str, Any] | None:
    """Band statistics (``mean``, ``count``, ``histogram`` …) of ``layer`` inside ``aoi``."""
    key = f"b{bidx}{'_cat' if categorical else ''}"
    cached = ZonalStat.objects.filter(aoi=aoi, layer=layer).first()
    if cached and key in cached.stats_json:
        value: dict[str, Any] = cached.stats_json[key]
        return value
    band = _fetch(layer, aoi, bidx, categorical)
    if band is None:
        return None
    if cached:
        cached.stats_json = {**cached.stats_json, key: band}
        cached.save(update_fields=["stats_json", "computed_at"])
    else:
        ZonalStat.objects.create(aoi=aoi, layer=layer, stats_json={key: band})
    return band


def class_shares(band: dict[str, Any]) -> dict[int, float]:
    """``{class value: share}`` from a categorical TiTiler histogram ``[[counts], [values]]``."""
    counts, values = band.get("histogram", [[], []])
    total = float(sum(counts))
    if total <= 0:
        return {}
    return {int(v): c / total for c, v in zip(counts, values, strict=True)}
