"""Serializers for admin units and AOIs. API geometries are EPSG:4326 GeoJSON (§3)."""

from __future__ import annotations

from typing import Any

from rest_framework import serializers
from rest_framework_gis.serializers import GeoFeatureModelSerializer

from apps.aoi.models import AdminUnit, Aoi


def _bbox(obj: AdminUnit | Aoi) -> list[float]:
    return [round(v, 5) for v in obj.geom.extent]


class AdminUnitSearchSerializer(serializers.ModelSerializer[AdminUnit]):
    """Light search result (no geometry)."""

    parent_name_mn = serializers.CharField(source="parent.name_mn", default=None, read_only=True)
    bbox = serializers.SerializerMethodField()

    class Meta:
        model = AdminUnit
        fields = ("id", "code", "name_mn", "name_en", "level", "parent_name_mn", "area_ha", "bbox")

    def get_bbox(self, obj: AdminUnit) -> list[float]:
        """[minx, miny, maxx, maxy] in EPSG:4326."""
        return _bbox(obj)


class AdminUnitGeoSerializer(GeoFeatureModelSerializer):
    """Admin unit as a GeoJSON Feature."""

    parent_name_mn = serializers.CharField(source="parent.name_mn", default=None, read_only=True)

    class Meta:
        model = AdminUnit
        geo_field = "geom"
        auto_bbox = True
        fields = ("id", "code", "name_mn", "name_en", "level", "parent_name_mn", "area_ha")


class AoiGeoSerializer(GeoFeatureModelSerializer):
    """AOI as a GeoJSON Feature."""

    class Meta:
        model = Aoi
        geo_field = "geom"
        auto_bbox = True
        fields = (
            "id",
            "key",
            "name_mn",
            "source",
            "is_pilot",
            "admin_unit",
            "area_ha",
            "properties",
            "created_at",
        )


class AoiCreateSerializer(serializers.Serializer[dict[str, Any]]):
    """Input for ``POST /aoi``: a GeoJSON Polygon/MultiPolygon geometry (or Feature)."""

    name_mn = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    source = serializers.ChoiceField(  # type: ignore[assignment]  # DRF pops declared fields
        choices=[Aoi.Source.DRAWN, Aoi.Source.UPLOAD, Aoi.Source.ADMIN], default=Aoi.Source.DRAWN
    )
    admin_unit = serializers.PrimaryKeyRelatedField(
        queryset=AdminUnit.objects.all(), required=False, allow_null=True
    )
    geometry = serializers.JSONField(required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Accept either a geometry or an admin unit (whose geometry is copied)."""
        geometry = attrs.get("geometry")
        if isinstance(geometry, dict) and geometry.get("type") == "Feature":
            attrs["geometry"] = geometry.get("geometry")
        if not attrs.get("geometry") and not attrs.get("admin_unit"):
            raise serializers.ValidationError(
                {"geometry": "Provide a GeoJSON geometry or an admin_unit id."}, code="required"
            )
        return attrs
