"""Active-fire endpoint: ``GET /fires?bbox=&from=&to=&in_forest=``."""

from __future__ import annotations

from contextlib import suppress
from datetime import timedelta
from typing import Any

from django.contrib.gis.geos import Polygon
from django.db.models import Count, Max, Min, Q, QuerySet
from django.db.models.functions import ExtractYear
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import DomainError
from apps.fires.live import read_status
from apps.fires.models import FireEvent
from apps.fires.serializers import FireEventSerializer

MAX_FEATURES = 5000
MAX_LIVE_HOURS = 14 * 24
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


class FireSummaryView(APIView):
    """``GET /fires/summary`` — detection counts per year (all and in forest), sources, span."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        """Return aggregate counts used by the layer panel."""
        rows = (
            FireEvent.objects.annotate(year=ExtractYear("acq_datetime"))
            .values("year")
            .annotate(total=Count("id"), forest=Count("id", filter=Q(in_forest=True)))
            .order_by("year")
        )
        span = FireEvent.objects.aggregate(first=Min("acq_datetime"), last=Max("acq_datetime"))
        sources = list(
            FireEvent.objects.order_by("source").values_list("source", flat=True).distinct()
        )
        return Response(
            {
                "total": sum(r["total"] for r in rows),
                "by_year": {
                    str(r["year"]): {"all": r["total"], "forest": r["forest"]} for r in rows
                },
                "sources": sources,
                "first": span["first"],
                "last": span["last"],
                "in_forest_method": (
                    "ESA WorldCover 2021 tree cover >= 50 % of the 375 m VIIRS footprint, "
                    "outside static heat-source cells (VIIRS type 2 / recurrent, 2012-2026)"
                ),
            }
        )


class FireLiveView(APIView):
    """``GET /fires/live?hours=`` — recent detections (GeoJSON) for the live map layer."""

    @extend_schema(
        parameters=[
            OpenApiParameter("hours", int, description="1-336, default 168"),
            OpenApiParameter(
                "all", bool, description="also non-forest and static detections (default: forest)"
            ),
        ],
        responses={200: dict},
    )
    def get(self, request: Request) -> Response:
        """Forest fire alerts (or all detections) of the last ``hours`` hours, newest first."""
        try:
            hours = int(request.query_params.get("hours", "168"))
        except ValueError as exc:
            raise DomainError("bad_hours", "hours must be an integer") from exc
        hours = min(max(hours, 1), MAX_LIVE_HOURS)
        now = timezone.now()
        qs = FireEvent.objects.filter(acq_datetime__gte=now - timedelta(hours=hours))
        if request.query_params.get("all") not in {"1", "true"}:
            # Plan 2026-12-01 #2 (FSI FAST): only detections in the forest map that are not
            # static heat sources (mines, power plants) reach the map by default.
            qs = qs.filter(in_forest=True)
        features = [
            {
                "type": "Feature",
                "id": e.pk,
                "geometry": {"type": "Point", "coordinates": [e.geom.x, e.geom.y]},
                "properties": {
                    "source": e.source,
                    "acq_datetime": e.acq_datetime.isoformat(),
                    "confidence": e.confidence,
                    "frp": e.frp,
                    "in_forest": e.in_forest,
                    "alert_class": e.alert_class,
                    "static_reason": e.static_reason,
                    "event_key": e.event_key,
                    "event_pixels": e.event_pixels,
                    "age_h": round((now - e.acq_datetime).total_seconds() / 3600, 1),
                },
            }
            for e in qs.order_by("-acq_datetime")[:MAX_FEATURES]
        ]
        return Response({"type": "FeatureCollection", "features": features})


class FireStatusView(APIView):
    """``GET /fires/status`` — freshness of the near-real-time feed."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        """Scheduler state plus 24 h / 7 day counts from the database."""
        now = timezone.now()
        day, week = now - timedelta(hours=24), now - timedelta(days=7)
        counts = FireEvent.objects.aggregate(
            last=Max("acq_datetime"),
            day=Count("id", filter=Q(acq_datetime__gte=day)),
            day_forest=Count("id", filter=Q(acq_datetime__gte=day, in_forest=True)),
            week=Count("id", filter=Q(acq_datetime__gte=week)),
            week_forest=Count("id", filter=Q(acq_datetime__gte=week, in_forest=True)),
            week_static=Count("id", filter=Q(acq_datetime__gte=week, alert_class="static")),
        )
        status = read_status()
        return Response(
            {
                "now": now.isoformat(),
                "latest_detection": counts["last"],
                "counts": {
                    k: counts[k]
                    for k in ("day", "day_forest", "week", "week_forest", "week_static")
                },
                "firms": status.get("firms"),
                "fwi": status.get("fwi"),
            }
        )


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
                day = None
                with suppress(ValueError):
                    day = parse_date(params[key])
                if day is None:
                    raise DomainError("bad_date", f"{key} must be YYYY-MM-DD")
                qs = qs.filter(**{lookup: day})
        if "in_forest" in params:
            value = params["in_forest"].lower()
            if value not in {"true", "false", "1", "0"}:
                raise DomainError("bad_in_forest", "in_forest must be true or false")
            qs = qs.filter(in_forest=value in {"true", "1"})
        return qs[:MAX_FEATURES]
