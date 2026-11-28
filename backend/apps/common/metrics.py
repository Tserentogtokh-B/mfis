"""Unified metric format (CLAUDE.md §10). Every number shown in the UI uses this shape.

A metric without unit, date, method and sources is rejected — "Тоо бүр толиотой" (§13.6).
"""

from __future__ import annotations

from typing import Any, ClassVar

from rest_framework import serializers

CONFIDENCE_LEVELS = ("high", "medium", "low")


class MetricSerializer(serializers.Serializer[dict[str, Any]]):
    """``{"key", "value", "unit", "ci95", "confidence", "as_of", "method", "sources", ...}``."""

    key = serializers.CharField()
    value = serializers.FloatField()
    unit = serializers.CharField()
    ci95 = serializers.ListField(
        child=serializers.FloatField(), min_length=2, max_length=2, allow_null=True
    )
    confidence = serializers.ChoiceField(choices=CONFIDENCE_LEVELS)
    as_of = serializers.DateField()
    method = serializers.CharField()
    sources = serializers.ListField(child=serializers.CharField(), min_length=1)
    # Optional non-CI interval, e.g. {"level": 0.9, "bounds": [a, b], "kind": "area_mean"}.
    interval = serializers.DictField(required=False, allow_null=True)
    # Optional chart data, e.g. {"x": [2001, ...], "y": [...], "unit": "ha", "kind": "bar"}.
    series = serializers.DictField(required=False, allow_null=True)
    coverage = serializers.FloatField(required=False, min_value=0, max_value=1)
    explanation_mn = serializers.CharField(allow_blank=True, required=False)
    explanation_en = serializers.CharField(allow_blank=True, required=False)

    required_keys: ClassVar[tuple[str, ...]] = ("unit", "as_of", "method", "sources")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Enforce lower <= value <= upper when an interval is present."""
        ci = attrs.get("ci95")
        if ci is not None and not (ci[0] <= attrs["value"] <= ci[1]):
            raise serializers.ValidationError({"ci95": "value must lie inside ci95"})
        return attrs
