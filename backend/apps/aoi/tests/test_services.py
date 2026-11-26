"""AOI geometry validation (CLAUDE.md §10)."""

from __future__ import annotations

import math
from typing import Any

import pytest
from conftest import square
from django.test import override_settings

from apps.aoi.services import clean_aoi_geometry
from apps.common.exceptions import DomainError

pytestmark = pytest.mark.django_db


def expected_square_km2(lat0: float, size_deg: float) -> float:
    """Spherical approximation of a lon/lat square's area (good to ~0.5 % at this size)."""
    r_km = 6371.0088
    lat1 = lat0 + size_deg
    return (
        r_km**2
        * math.radians(size_deg)
        * (math.sin(math.radians(lat1)) - math.sin(math.radians(lat0)))
    )


def test_area_is_equal_area_hectares() -> None:
    clean = clean_aoi_geometry(square(110.0, 48.0, 0.1))
    expected_ha = expected_square_km2(48.0, 0.1) * 100
    assert clean.area_ha == pytest.approx(expected_ha, rel=0.01)
    assert clean.geom.geom_type == "MultiPolygon"
    assert clean.was_repaired is False


def test_self_intersecting_polygon_is_repaired() -> None:
    bowtie = {
        "type": "Polygon",
        "coordinates": [[[110, 48], [110.5, 48.5], [110.5, 48], [110, 48.5], [110, 48]]],
    }
    clean = clean_aoi_geometry(bowtie)
    assert clean.was_repaired is True
    assert clean.geom.valid
    assert clean.area_ha > 0


@pytest.mark.parametrize(
    ("geometry", "code"),
    [
        ({"type": "Point", "coordinates": [110, 48]}, "aoi_not_polygon"),
        ({"type": "Polygon", "coordinates": "nope"}, "aoi_invalid_geojson"),
        (square(200.0, 48.0, 1.0), "aoi_bad_coordinates"),
        (square(100.0, 45.0, 5.0), "aoi_too_large"),
    ],
)
def test_rejections_have_stable_codes(geometry: dict[str, Any], code: str) -> None:
    with pytest.raises(DomainError) as excinfo:
        clean_aoi_geometry(geometry)
    assert excinfo.value.error_code == code


@override_settings(MFIS_AOI_MAX_VERTICES=4)
def test_vertex_limit() -> None:
    with pytest.raises(DomainError) as excinfo:
        clean_aoi_geometry(square(110.0, 48.0, 0.1))
    assert excinfo.value.error_code == "aoi_too_many_vertices"
    assert excinfo.value.params == {"max": 4, "actual": 5}
