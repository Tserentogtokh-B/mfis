"""Celery tasks for analysis jobs."""

from __future__ import annotations

from celery import shared_task


@shared_task(name="mfis.ping")
def ping() -> str:
    """Round-trip check for the worker (used by tests and health checks)."""
    return "pong"
