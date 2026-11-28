"""Zonal statistics of a COG layer over an AOI via TiTiler, cached in ``zonal_stat`` (§3, §10).

TiTiler ``POST /cog/statistics`` reads the overview that fits ``MAX_SIZE`` pixels across the
AOI. Coarse overviews weight sparse-forest edges like full pixels (the pilot's mean AGB read
at 1024 px was 9 % low), so ``MAX_SIZE`` = 4096, which matched the full-resolution means of
the pilot (2026-11-27). That read takes ~10 s per layer on a large AOI, so the summary never
fetches synchronously: it reads the cache and, when a value is missing, queues
:func:`apps.layers.tasks.compute_zonal` on the Celery worker and reports the module as pending.

Cache layout per (AOI, layer) row: ``stats_json[key]`` = TiTiler band statistics, where key is
``b<bidx>`` or ``b<bidx>_cat``; ``stats_json["_pending"][key]`` = ISO time a job was queued.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.analysis.models import ZonalStat
from apps.aoi.models import Aoi
from apps.layers.models import Layer

log = logging.getLogger(__name__)

MAX_SIZE = 4096
TIMEOUT_S = 120
PENDING_TTL = timedelta(minutes=10)


ALL_BANDS = 0  # bidx value meaning "every band" (e.g. one band per day of a FWI season)


def stat_key(bidx: int, categorical: bool) -> str:
    """Cache key of one band request (``all`` for every band)."""
    if bidx == ALL_BANDS:
        return "all"
    return f"b{bidx}{'_cat' if categorical else ''}"


def fetch(layer: Layer, aoi: Aoi, bidx: int, categorical: bool) -> dict[str, Any] | None:
    """One TiTiler statistics request (slow; call from the worker).

    With ``bidx == ALL_BANDS`` the result is ``{"bands": [stats of band 1, band 2, ...]}``.
    """
    query: dict[str, Any] = {
        "url": f"file://{layer.cog_path}",
        "max_size": MAX_SIZE,
        "categorical": str(categorical).lower(),
    }
    if bidx != ALL_BANDS:
        query["bidx"] = bidx
    url = f"{settings.MFIS_TITILER_INTERNAL_URL}/cog/statistics?{urlencode(query)}"
    if not url.startswith(("http://", "https://")):
        msg = f"TiTiler URL must be http(s): {url}"
        raise ValueError(msg)
    body = json.dumps(
        {"type": "Feature", "properties": {}, "geometry": json.loads(aoi.geom.geojson)}
    )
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
    if bidx == ALL_BANDS:
        return {"bands": [v for v in stats.values() if isinstance(v, dict)]}
    band = stats.get(f"b{bidx}")
    return band if isinstance(band, dict) else None


def store(aoi: Aoi, layer: Layer, key: str, band: dict[str, Any]) -> None:
    """Save one band's statistics and clear its pending marker."""
    row, _ = ZonalStat.objects.get_or_create(aoi=aoi, layer=layer, defaults={"stats_json": {}})
    data = dict(row.stats_json)
    pending = dict(data.get("_pending", {}))
    pending.pop(key, None)
    data[key] = band
    data["_pending"] = pending
    row.stats_json = data
    row.save(update_fields=["stats_json", "computed_at"])


def cached_stats(
    aoi: Aoi, layer: Layer, bidx: int, *, categorical: bool = False
) -> dict[str, Any] | None:
    """Cached band statistics, or ``None`` after queueing their computation."""
    key = stat_key(bidx, categorical)
    row = ZonalStat.objects.filter(aoi=aoi, layer=layer).first()
    data = dict(row.stats_json) if row else {}
    if key in data:
        value: dict[str, Any] = data[key]
        return value
    queued = parse_datetime(str(data.get("_pending", {}).get(key, "")))
    if queued is None or timezone.now() - queued > PENDING_TTL:
        from apps.layers.tasks import compute_zonal

        row = row or ZonalStat.objects.create(aoi=aoi, layer=layer, stats_json={})
        pending = {**data.get("_pending", {}), key: timezone.now().isoformat()}
        row.stats_json = {**data, "_pending": pending}
        row.save(update_fields=["stats_json", "computed_at"])
        compute_zonal.delay(aoi.pk, layer.pk, bidx, categorical)
    return None


def class_shares(band: dict[str, Any]) -> dict[int, float]:
    """``{class value: share}`` from a categorical TiTiler histogram ``[[counts], [values]]``."""
    counts, values = band.get("histogram", [[], []])
    total = float(sum(counts))
    if total <= 0:
        return {}
    return {int(v): c / total for c, v in zip(counts, values, strict=True)}
