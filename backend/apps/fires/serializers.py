"""Fire event serializers."""

from __future__ import annotations

from rest_framework_gis.serializers import GeoFeatureModelSerializer

from apps.fires.models import FireEvent


class FireEventSerializer(GeoFeatureModelSerializer):
    """FIRMS detection as a GeoJSON Feature."""

    class Meta:
        model = FireEvent
        geo_field = "geom"
        fields = ("id", "source", "acq_datetime", "confidence", "frp", "in_forest")
