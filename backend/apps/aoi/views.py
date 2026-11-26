"""Region search and AOI endpoints."""

from __future__ import annotations

from typing import Any

from django.db.models import Case, IntegerField, Q, QuerySet, Value, When
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.request import Request
from rest_framework.response import Response

from apps.aoi.models import AdminUnit, Aoi
from apps.aoi.serializers import (
    AdminUnitGeoSerializer,
    AdminUnitSearchSerializer,
    AoiCreateSerializer,
    AoiGeoSerializer,
)
from apps.aoi.services import area_ha_of, clean_aoi_geometry

SEARCH_LIMIT = 20
AOI_LIST_LIMIT = 50
LEVEL_ORDER = {"country": 0, "aimag": 1, "sum": 2, "forest_unit": 3}


class AdminUnitListView(generics.ListAPIView[AdminUnit]):
    """``GET /admin-units?level=&q=`` — region search (Cyrillic or Latin)."""

    serializer_class = AdminUnitSearchSerializer
    pagination_class = None

    @extend_schema(
        parameters=[
            OpenApiParameter("q", str, description="Name fragment (mn or en)"),
            OpenApiParameter("level", str, enum=list(LEVEL_ORDER)),
        ]
    )
    def get(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Search admin units."""
        return super().get(request, *args, **kwargs)

    def get_queryset(self) -> QuerySet[AdminUnit]:
        """Filter by level and name; exact prefix matches rank first."""
        qs = AdminUnit.objects.select_related("parent")
        level = self.request.query_params.get("level")
        if level:
            qs = qs.filter(level=level)
        q = (self.request.query_params.get("q") or "").strip()
        if q:
            qs = qs.filter(Q(name_mn__icontains=q) | Q(name_en__icontains=q)).annotate(
                prefix=Case(
                    When(Q(name_mn__istartswith=q) | Q(name_en__istartswith=q), then=Value(0)),
                    default=Value(1),
                    output_field=IntegerField(),
                ),
                level_rank=Case(
                    *[When(level=k, then=Value(v)) for k, v in LEVEL_ORDER.items()],
                    output_field=IntegerField(),
                ),
            )
            qs = qs.order_by("prefix", "level_rank", "name_mn")
        return qs[:SEARCH_LIMIT]


class AdminUnitDetailView(generics.RetrieveAPIView[AdminUnit]):
    """``GET /admin-units/{id}`` — admin unit as GeoJSON Feature."""

    queryset = AdminUnit.objects.select_related("parent")
    serializer_class = AdminUnitGeoSerializer


class AoiListCreateView(generics.ListCreateAPIView[Aoi]):
    """``GET /aoi`` (pilot + recent AOIs) and ``POST /aoi`` (validate, store, measure)."""

    serializer_class = AoiGeoSerializer
    pagination_class = None
    throttle_scope = "aoi_create"

    def get_throttles(self) -> list[Any]:
        """Apply the stricter ``aoi_create`` scope only to POST."""
        if self.request.method != "POST":
            self.throttle_scope = ""
        return super().get_throttles()

    def get_queryset(self) -> QuerySet[Aoi]:
        """Pilot AOIs first, then the most recent ones."""
        return Aoi.objects.all()[:AOI_LIST_LIMIT]

    @extend_schema(request=AoiCreateSerializer, responses={201: AoiGeoSerializer})
    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        """Create an AOI from GeoJSON or from an admin unit."""
        payload = AoiCreateSerializer(data=request.data)
        payload.is_valid(raise_exception=True)
        data = payload.validated_data
        admin_unit: AdminUnit | None = data.get("admin_unit")
        properties: dict[str, Any] = {}
        if data.get("geometry"):
            clean = clean_aoi_geometry(data["geometry"])
            geom, area_ha = clean.geom, clean.area_ha
            properties["repaired"] = clean.was_repaired
        else:
            assert admin_unit is not None  # guaranteed by serializer validation
            existing = Aoi.objects.filter(
                admin_unit=admin_unit, source=Aoi.Source.ADMIN, key__isnull=True
            ).first()
            if existing is not None:  # selecting the same sum twice reuses its AOI
                return Response(AoiGeoSerializer(existing).data, status=status.HTTP_200_OK)
            geom = admin_unit.geom
            area_ha = admin_unit.area_ha or area_ha_of(geom)
        aoi = Aoi.objects.create(
            name_mn=data["name_mn"] or (admin_unit.name_mn if admin_unit else ""),
            source=Aoi.Source.ADMIN if admin_unit and not data.get("geometry") else data["source"],
            admin_unit=admin_unit,
            geom=geom,
            area_ha=area_ha,
            properties=properties,
        )
        return Response(AoiGeoSerializer(aoi).data, status=status.HTTP_201_CREATED)


class AoiDetailView(generics.RetrieveAPIView[Aoi]):
    """``GET /aoi/{id}`` — AOI as GeoJSON Feature."""

    queryset = Aoi.objects.all()
    serializer_class = AoiGeoSerializer
