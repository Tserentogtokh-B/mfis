"""Layer registry endpoint."""

from __future__ import annotations

from django_filters import rest_framework as filters
from rest_framework import generics

from apps.layers.models import Layer
from apps.layers.serializers import LayerSerializer


class LayerFilter(filters.FilterSet):
    """``?module=&year=`` filters."""

    class Meta:
        model = Layer
        fields = ("module", "year")


class LayerListView(generics.ListAPIView[Layer]):
    """``GET /layers?module=&year=``."""

    queryset = Layer.objects.all()
    serializer_class = LayerSerializer
    filterset_class = LayerFilter
    pagination_class = None
