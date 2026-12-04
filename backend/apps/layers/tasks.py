"""Celery tasks for layers: zonal statistics behind the AOI summary (§3, §10)."""

from __future__ import annotations

from celery import shared_task
from django.core.management import call_command

from apps.aoi.models import Aoi
from apps.layers.models import Layer
from apps.layers.zonal import fetch, stat_key, store


@shared_task(name="mfis.refresh_weather_layers")
def refresh_weather_layers() -> None:
    """Publish the scheduler's latest weather dates and invalidate changed zonal statistics."""
    call_command("load_layers", weather_only=True)


@shared_task(name="mfis.compute_zonal")
def compute_zonal(aoi_id: int, layer_id: int, bidx: int, categorical: bool) -> bool:
    """Compute and cache one band's statistics; ``False`` when TiTiler gave no result."""
    aoi = Aoi.objects.filter(pk=aoi_id).first()
    layer = Layer.objects.filter(pk=layer_id).first()
    if aoi is None or layer is None:
        return False
    band = fetch(layer, aoi, bidx, categorical)
    if band is None:
        return False
    store(aoi, layer, stat_key(bidx, categorical), band)
    return True
