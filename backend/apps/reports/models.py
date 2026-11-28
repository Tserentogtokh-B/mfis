"""Generated PDF reports (CLAUDE.md §10: report; module 07)."""

from __future__ import annotations

from django.contrib.gis.db import models

from apps.aoi.models import Aoi


class Report(models.Model):
    """A PDF report generated for an AOI by the Celery task ``mfis.build_report``."""

    class Status(models.TextChoices):
        QUEUED = "queued", "queued"
        RUNNING = "running", "running"
        DONE = "done", "done"
        FAILED = "failed", "failed"

    aoi = models.ForeignKey(Aoi, on_delete=models.CASCADE, related_name="reports")
    pdf_path = models.CharField(max_length=500, blank=True, default="")
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.QUEUED)
    locale = models.CharField(max_length=2, default="mn")
    error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "report"
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"report #{self.pk} for aoi {self.aoi_id}"
