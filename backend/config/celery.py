"""Celery application (broker: Valkey). Long jobs: zonal statistics, PDF reports."""

from __future__ import annotations

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("mfis")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()
