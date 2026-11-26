"""Geometry helpers and Mongolian name handling."""

from __future__ import annotations

import math

import geopandas as gpd
import pytest
from shapely.geometry import box

from pipelines.aoi.make_pilot_aoi import _name_score, _norm_latin
from pipelines.common.geo import area_km2, cyrillic_name, geometry_area_km2


def spherical_box_km2(lon0: float, lat0: float, size: float) -> float:
    """Area of a lon/lat box on a sphere of the authalic radius."""
    r_km = 6371.0072
    return (
        r_km**2
        * math.radians(size)
        * (math.sin(math.radians(lat0 + size)) - math.sin(math.radians(lat0)))
    )


def test_equal_area_matches_spherical_approximation() -> None:
    gdf = gpd.GeoDataFrame(geometry=[box(110, 48, 110.5, 48.5)], crs="EPSG:4326")
    expected = spherical_box_km2(110, 48, 0.5)
    assert area_km2(gdf).iloc[0] == pytest.approx(expected, rel=0.005)
    assert geometry_area_km2(box(110, 48, 110.5, 48.5)) == pytest.approx(expected, rel=0.005)


def test_area_requires_crs() -> None:
    with pytest.raises(ValueError, match="CRS"):
        area_km2(gpd.GeoDataFrame(geometry=[box(0, 0, 1, 1)]))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Хэнтий ᠬᠡᠨᠲᠡᠢ", "Хэнтий"),
        ("Баян-Адарга сум", "Баян-Адарга сум"),
        ("Говь-Алтай ᠭᠣᠪᠢ ᠠᠯᠲᠠᠢ", "Говь-Алтай"),
        ("Khentii", None),
        (None, None),
    ],
)
def test_cyrillic_name(raw: str | None, expected: str | None) -> None:
    assert cyrillic_name(raw) == expected


@pytest.mark.parametrize(
    ("osm", "gb"),
    [("Mörön", "Mo'ron"), ("Tsenkhermandal", "Cenxermandal"), ("Ömnödelger", "O'mnodelger")],
)
def test_latin_spelling_normalisation(osm: str, gb: str) -> None:
    assert _norm_latin(osm) == _norm_latin(gb)
    assert _name_score(osm, gb) == 1.0


def test_name_score_distinguishes_different_names() -> None:
    assert _name_score("Binder", "Dadal") < 0.5
    assert _name_score(None, "Dadal") == 0.0
