"""Layer serializers."""

from __future__ import annotations

from rest_framework import serializers

from apps.layers.models import Layer


class LayerSerializer(serializers.ModelSerializer[Layer]):
    """Layer metadata incl. legend and mandatory attribution (§4.3)."""

    class Meta:
        model = Layer
        fields = (
            "id",
            "module",
            "slug",
            "title_mn",
            "title_en",
            "unit",
            "year",
            "date_start",
            "date_end",
            "cog_path",
            "dataset_version",
            "source_attribution",
            "license",
            "palette",
            "legend_json",
        )
