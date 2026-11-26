"""Active-fire endpoint: ``GET /fires?bbox=&from=&to=&in_forest=``."""

from __future__ import annotations

from typing import Any

from django.contrib.gis.geos import Polygon
from django.db.models import QuerySet
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.request import Request
from rest_framework.response import Response

from apps.common.exceptions import DomainError
from apps.fires.models import FireEvent
from apps.fires.serializers import FireEventSerializer

MAX_FEATURES = 5000
BBOX_PARTS = 4


def parse_bbox(raw: str) -> Polygon:
    """``minx,miny,maxx,maxy`` (EPSG:4326) -> Polygon."""
    try:
        parts = [float(p) for p in raw.split(",")]
    except ValueError as exc:
        raise DomainError("bad_bbox", "bbox must be minx,miny,maxx,maxy") from exc
    if len(parts) != BBOX_PARTS or parts[0] >= parts[2] or parts[1] >= parts[3]:
        raise DomainError("bad_bbox", "bbox must be minx,miny,maxx,maxy")
    minx, miny, maxx, maxy = parts
    poly = Polygon.from_bbox((minx, miny, maxx, maxy))
    poly.srid = 4326
    return poly


class FireListView(generics.ListAPIView[FireEvent]):
    """Active-fire detections as a GeoJSON FeatureCollection (max 5,000 features)."""

    serializer_class = FireEventSerializer
    pagination_class = None

    @extend_schema(
        parameters=[
            OpenApiParameter("bbox", str, description="minx,miny,maxx,maxy (EPSG:4326)"),
            OpenApiParameter("from", str, description="YYYY-MM-DD"),
            OpenApiParameter("to", str, description="YYYY-MM-DD"),
            OpenApiParameter("in_forest", bool),
        ]
    )
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """List fire detections."""
        return super().get(request, *args, **kwargs)

    def get_queryset(self) -> QuerySet[FireEvent]:
        """Apply bbox, date range and forest filters."""
        qs = FireEvent.objects.all()
        params = self.request.query_params
        if params.get("bbox"):
            qs = qs.filter(geom__intersects=parse_bbox(params["bbox"]))
        for key, lookup in (("from", "acq_datetime__date__gte"), ("to", "acq_datetime__date__lte")):
            if params.get(key):
                day = parse_date(params[key])
                if day is None:
                    raise DomainError("bad_date", f"{key} must be YYYY-MM-DD")
                qs = qs.filter(**{lookup: day})
        if params.get("in_forest") in {"true", "1"}:
            qs = qs.filter(in_forest=True)
        return qs[:MAX_FEATURES]
