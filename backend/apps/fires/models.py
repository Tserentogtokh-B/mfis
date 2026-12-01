"""Active-fire detections (CLAUDE.md §10: fire_event; NASA FIRMS VIIRS)."""

from __future__ import annotations

from django.contrib.gis.db import models


class FireEvent(models.Model):
    """One FIRMS active-fire detection."""

    class Confidence(models.TextChoices):
        LOW = "l", "low"
        NOMINAL = "n", "nominal"
        HIGH = "h", "high"

    source = models.CharField(max_length=32, db_index=True)  # e.g. VIIRS_NOAA20_NRT
    acq_datetime = models.DateTimeField(db_index=True)
    confidence = models.CharField(max_length=1, choices=Confidence.choices)
    frp = models.FloatField(null=True, blank=True)  # fire radiative power, MW
    # Forest alert (pipelines/ingest/fire_alerts.py): forest map and not a static heat source.
    in_forest = models.BooleanField(default=False, db_index=True)
    # forest | near_forest | non_forest | static ("" for rows loaded before 2026-12-01)
    alert_class = models.CharField(max_length=12, blank=True, default="", db_index=True)
    static_reason = models.CharField(max_length=16, blank=True, default="")
    event_key = models.CharField(max_length=40, blank=True, default="", db_index=True)
    event_pixels = models.PositiveIntegerField(default=0)
    geom = models.PointField(srid=4326)

    class Meta:
        db_table = "fire_event"
        ordering = ("-acq_datetime",)
        constraints = (
            models.UniqueConstraint(
                fields=("source", "acq_datetime", "geom"), name="fire_event_unique_detection"
            ),
        )

    def __str__(self) -> str:
        return f"{self.source} {self.acq_datetime:%Y-%m-%d %H:%M}"
