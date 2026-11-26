"""Administrative units and areas of interest (CLAUDE.md §10: admin_unit, aoi)."""

from __future__ import annotations

from django.contrib.gis.db import models


class AdminUnit(models.Model):
    """Country, aimag, sum or forest unit used for region search."""

    class Level(models.TextChoices):
        COUNTRY = "country", "country"
        AIMAG = "aimag", "aimag"
        SUM = "sum", "sum"
        FOREST_UNIT = "forest_unit", "forest_unit"

    code = models.CharField(max_length=64, unique=True)
    name_mn = models.CharField(max_length=128, db_index=True)
    name_en = models.CharField(max_length=128, db_index=True)
    level = models.CharField(max_length=16, choices=Level.choices, db_index=True)
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children"
    )
    iso = models.CharField(max_length=16, blank=True, default="")
    area_ha = models.FloatField(null=True, blank=True)
    geom = models.MultiPolygonField(srid=4326)

    class Meta:
        db_table = "admin_unit"
        ordering = ("level", "name_mn")

    def __str__(self) -> str:
        return f"{self.name_mn} ({self.level})"


class Aoi(models.Model):
    """User-selected area of interest (admin unit, drawn polygon or upload)."""

    class Source(models.TextChoices):
        ADMIN = "admin", "admin"
        DRAWN = "drawn", "drawn"
        UPLOAD = "upload", "upload"

    key = models.SlugField(max_length=64, unique=True, null=True, blank=True)
    name_mn = models.CharField(max_length=200)
    source = models.CharField(max_length=16, choices=Source.choices)
    admin_unit = models.ForeignKey(
        AdminUnit, null=True, blank=True, on_delete=models.SET_NULL, related_name="aois"
    )
    is_pilot = models.BooleanField(default=False, db_index=True)
    properties = models.JSONField(default=dict, blank=True)
    geom = models.MultiPolygonField(srid=4326)
    area_ha = models.FloatField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "aoi"
        ordering = ("-is_pilot", "-created_at")

    def __str__(self) -> str:
        return self.name_mn
