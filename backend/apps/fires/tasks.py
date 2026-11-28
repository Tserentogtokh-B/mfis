"""Celery tasks for fires: periodic loading of near-real-time detections."""

from __future__ import annotations

from celery import shared_task

from apps.fires.live import load_live


@shared_task(name="mfis.load_live_fires")
def load_live_fires() -> int:
    """Upsert the latest NRT detections written by the scheduler."""
    return load_live()
