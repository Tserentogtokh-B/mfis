"""Geometry helpers. Areas are always computed in an equal-area projection (CLAUDE.md §3)."""

from __future__ import annotations

import re

import geopandas as gpd
import pandas as pd
from shapely.geometry.base import BaseGeometry

from pipelines.common.config import load_config

M2_PER_KM2 = 1_000_000.0
M2_PER_HA = 10_000.0

_CYRILLIC_RUN = re.compile(r"[Ѐ-ӿ][Ѐ-ӿ\s\-]*[Ѐ-ӿ]|[Ѐ-ӿ]")


def equal_area_crs() -> str:
    """EPSG code of the equal-area CRS used for every area statistic (EPSG:6933)."""
    return str(load_config()["crs"]["equal_area"])


def area_km2(gdf: gpd.GeoDataFrame) -> pd.Series:
    """Return polygon areas in km² computed in the equal-area CRS.

    Args:
        gdf: Polygon GeoDataFrame in any CRS (must have ``crs`` set).

    Returns:
        Series of areas in km², aligned with ``gdf.index``.
    """
    if gdf.crs is None:
        msg = "GeoDataFrame has no CRS; cannot compute area"
        raise ValueError(msg)
    areas: pd.Series = gdf.geometry.to_crs(equal_area_crs()).area / M2_PER_KM2
    return areas


def geometry_area_km2(geom: BaseGeometry, crs: str = "EPSG:4326") -> float:
    """Area in km² of a single geometry given in ``crs``."""
    series = gpd.GeoSeries([geom], crs=crs).to_crs(equal_area_crs())
    return float(series.area.iloc[0] / M2_PER_KM2)


def cyrillic_name(name: str | None) -> str | None:
    """Extract the Cyrillic part of an OSM ``name`` tag.

    Mongolian OSM names often combine Cyrillic and traditional Mongolian script
    (e.g. ``"Хэнтий ᠬᠡᠨᠲᠡᠢ"``); only the Cyrillic run is kept.
    """
    if not name:
        return None
    match = _CYRILLIC_RUN.search(name)
    return match.group(0).strip() if match else None
