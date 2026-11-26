"""Shared pytest fixtures for the backend."""

from __future__ import annotations

from typing import Any

import pytest
from django.contrib.gis.geos import MultiPolygon, Polygon
from rest_framework.test import APIClient

from apps.aoi.models import AdminUnit


@pytest.fixture
def api() -> APIClient:
    """Unauthenticated API client."""
    return APIClient()


def square(x0: float, y0: float, size: float) -> dict[str, Any]:
    """GeoJSON polygon square with lower-left corner (x0, y0)."""
    ring = [[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]]
    return {"type": "Polygon", "coordinates": [ring]}


def _mp(x0: float, y0: float, size: float) -> MultiPolygon:
    return MultiPolygon(Polygon.from_bbox((x0, y0, x0 + size, y0 + size)), srid=4326)


@pytest.fixture
def khentii_units(db: None) -> dict[str, AdminUnit]:
    """A tiny admin hierarchy: country -> aimag -> two sums."""
    country = AdminUnit.objects.create(
        code="MNG", name_mn="Монгол Улс", name_en="Mongolia", level="country", geom=_mp(87, 41, 33)
    )
    aimag = AdminUnit.objects.create(
        code="KH",
        name_mn="Хэнтий",
        name_en="Khentii",
        level="aimag",
        parent=country,
        geom=_mp(108, 46, 4),
    )
    batshireet = AdminUnit.objects.create(
        code="KH-BAT",
        name_mn="Батширээт сум",
        name_en="Batshireet",
        level="sum",
        parent=aimag,
        geom=_mp(109, 48.2, 1),
        area_ha=700_000,
    )
    binder = AdminUnit.objects.create(
        code="KH-BIN",
        name_mn="Биндэр сум",
        name_en="Binder",
        level="sum",
        parent=aimag,
        geom=_mp(110.2, 47.9, 0.8),
    )
    return {"country": country, "aimag": aimag, "batshireet": batshireet, "binder": binder}
