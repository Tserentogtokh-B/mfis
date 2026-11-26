"""Analysis runs, zonal-statistics cache, reference samples, model registry (CLAUDE.md §10)."""

from __future__ import annotations

from django.contrib.gis.db import models

from apps.aoi.models import Aoi
from apps.common.modules import MODULE_CHOICES
from apps.layers.models import Layer


class AnalysisRun(models.Model):
    """One execution of a module for an AOI (Celery job)."""

    class Status(models.TextChoices):
        QUEUED = "queued", "queued"
        RUNNING = "running", "running"
        DONE = "done", "done"
        FAILED = "failed", "failed"

    aoi = models.ForeignKey(Aoi, on_delete=models.CASCADE, related_name="runs")
    module = models.CharField(max_length=4, choices=MODULE_CHOICES)
    params_json = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUED)
    result_json = models.JSONField(null=True, blank=True)
    error = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    code_version = models.CharField(max_length=64)

    class Meta:
        db_table = "analysis_run"
        indexes = (models.Index(fields=("aoi", "module", "status")),)

    def __str__(self) -> str:
        return f"{self.module} run #{self.pk} ({self.status})"


class ZonalStat(models.Model):
    """Cached zonal statistics of one layer over one AOI."""

    aoi = models.ForeignKey(Aoi, on_delete=models.CASCADE, related_name="zonal_stats")
    layer = models.ForeignKey(Layer, on_delete=models.CASCADE, related_name="zonal_stats")
    stats_json = models.JSONField()
    computed_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "zonal_stat"
        constraints = (
            models.UniqueConstraint(fields=("aoi", "layer"), name="zonal_stat_aoi_layer_unique"),
        )


class ReferenceSample(models.Model):
    """Interpreted reference point for training/validation (§8: never mixed with training)."""

    class Split(models.TextChoices):
        TRAIN = "train", "train"
        VAL = "val", "val"
        TEST = "test", "test"

    module = models.CharField(max_length=4, choices=MODULE_CHOICES, db_index=True)
    label = models.CharField(max_length=64)
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    interpreter = models.CharField(max_length=64)
    split = models.CharField(max_length=8, choices=Split.choices)
    block_id = models.CharField(max_length=32, db_index=True)
    geom = models.PointField(srid=4326)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reference_sample"


class ModelRegistry(models.Model):
    """Trained model versions with metrics and model card (§9.4)."""

    module = models.CharField(max_length=4, choices=MODULE_CHOICES, db_index=True)
    name = models.CharField(max_length=100)
    version = models.CharField(max_length=32)
    trained_at = models.DateTimeField()
    metrics_json = models.JSONField(default=dict)
    artifact_path = models.CharField(max_length=500)
    card_md = models.TextField()

    class Meta:
        db_table = "model_registry"
        ordering = ("module", "-trained_at")
        constraints = (
            models.UniqueConstraint(
                fields=("module", "name", "version"), name="model_registry_version_unique"
            ),
        )

    def __str__(self) -> str:
        return f"{self.module}:{self.name}:{self.version}"
