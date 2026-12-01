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
    """Reference point for map validation (§7.8, §8: never mixed with training labels).

    Rows are loaded from the pipelines design (``manage.py load_reference_sample``). The map
    class of a sample is deliberately **not** stored here: interpreters label blind and the
    accuracy is compiled in ``pipelines/validation/m01_accuracy.py`` from ``key.csv``.
    ``label`` holds the final (agreed or consensus) label once known; per-interpreter answers
    live in :class:`ReferenceLabel`.
    """

    class Split(models.TextChoices):
        TRAIN = "train", "train"
        VAL = "val", "val"
        TEST = "test", "test"

    module = models.CharField(max_length=4, choices=MODULE_CHOICES, db_index=True)
    # Labelling design (apps.analysis.sample_sets): "m01" pilot, "m01-national", "m03-fires".
    sample_set = models.CharField(max_length=32, db_index=True, default="m01")
    sample_id = models.CharField(max_length=32, unique=True, null=True, blank=True)
    label = models.CharField(max_length=64, blank=True, default="")
    year = models.PositiveSmallIntegerField(null=True, blank=True)
    interpreter = models.CharField(max_length=64, blank=True, default="")
    split = models.CharField(max_length=8, choices=Split.choices)
    block_id = models.CharField(max_length=32, db_index=True)
    geom = models.PointField(srid=4326)
    footprint = models.PolygonField(srid=4326, null=True, blank=True)
    # Interpreter-visible extras from the design's public.json (image chips, event dates);
    # never the stratum or map class (blind design).
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reference_sample"
        ordering = ("sample_id",)

    def __str__(self) -> str:
        return self.sample_id or f"reference #{self.pk}"


class ReferenceLabel(models.Model):
    """One interpreter's blind answer for one reference sample (docs/reference_protocol.md)."""

    class Interpreter(models.TextChoices):
        A = "a", "A"
        B = "b", "B"

    class Value(models.TextChoices):
        FOREST = "1", "forest"
        NON_FOREST = "0", "non-forest"
        UNKNOWN = "x", "not interpretable"
        # Fire alert audit (sample set m03-fires)
        BURNT_FOREST = "b", "burn scar in forest"
        NOT_FOREST_FIRE = "n", "fire or heat outside forest"
        INDUSTRIAL = "i", "industrial, mining or settlement heat source"

    sample = models.ForeignKey(ReferenceSample, on_delete=models.CASCADE, related_name="labels")
    interpreter = models.CharField(max_length=1, choices=Interpreter.choices)
    label = models.CharField(max_length=1, choices=Value.choices)
    tree_cover_pct = models.PositiveSmallIntegerField(null=True, blank=True)
    imagery = models.CharField(max_length=120, blank=True, default="")
    notes = models.CharField(max_length=500, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "reference_label"
        constraints = (
            models.UniqueConstraint(
                fields=("sample", "interpreter"), name="reference_label_one_per_interpreter"
            ),
        )

    def __str__(self) -> str:
        return f"{self.sample_id}/{self.interpreter}: {self.label}"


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
