"""Map layer registry (CLAUDE.md §10: layer). Each row points at a pre-computed COG."""

from __future__ import annotations

from django.contrib.gis.db import models

from apps.common.modules import MODULE_CHOICES


class Layer(models.Model):
    """A raster layer served by TiTiler, with legend and mandatory attribution."""

    module = models.CharField(max_length=4, choices=MODULE_CHOICES, db_index=True)
    slug = models.SlugField(max_length=100)
    title_mn = models.CharField(max_length=200)
    title_en = models.CharField(max_length=200, blank=True, default="")
    unit = models.CharField(max_length=32, blank=True, default="")
    year = models.PositiveSmallIntegerField(null=True, blank=True, db_index=True)
    date_start = models.DateField(null=True, blank=True)
    date_end = models.DateField(null=True, blank=True)
    cog_path = models.CharField(max_length=500)
    dataset_version = models.CharField(max_length=100)
    source_attribution = models.TextField()
    license = models.CharField(max_length=200)
    palette = models.CharField(max_length=64)
    legend_json = models.JSONField(default=dict, blank=True)
    # Where the COG holds data: "pilot", "national" or "m03_region" (manifest ``extent``),
    # resolved to a geometry on load; the summary reports values only for covered AOIs.
    extent_name = models.CharField(max_length=32, default="pilot")
    extent = models.MultiPolygonField(srid=4326, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "layer"
        ordering = ("module", "slug", "year")
        constraints = (
            models.UniqueConstraint(fields=("slug", "year"), name="layer_slug_year_unique"),
        )

    def __str__(self) -> str:
        return f"{self.module}:{self.slug}:{self.year or '-'}"
