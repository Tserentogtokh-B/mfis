"""AOI geometry validation and area computation (CLAUDE.md §10).

Validity is checked and repaired in PostGIS (``ST_IsValid`` / ``ST_MakeValid``) and the area is
computed in the equal-area CRS (EPSG:6933, §3). Limits come from ``mfis.yaml``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from django.conf import settings
from django.contrib.gis.gdal.error import GDALException
from django.contrib.gis.geos import GEOSException, GEOSGeometry, MultiPolygon
from django.db import connection

from apps.common.exceptions import DomainError

M2_PER_HA = 10_000.0
HA_PER_KM2 = 100.0


@dataclass(frozen=True, slots=True)
class CleanGeometry:
    """A validated AOI geometry."""

    geom: MultiPolygon
    area_ha: float
    was_repaired: bool


def _parse(geometry: dict[str, Any] | str) -> GEOSGeometry:
    raw = geometry if isinstance(geometry, str) else json.dumps(geometry)
    try:
        geom = GEOSGeometry(raw, srid=4326)
    except (GEOSException, GDALException, ValueError, TypeError) as exc:
        raise DomainError("aoi_invalid_geojson", "Geometry is not valid GeoJSON.") from exc
    if geom.geom_type not in {"Polygon", "MultiPolygon"}:
        raise DomainError(
            "aoi_not_polygon", "AOI must be a Polygon or MultiPolygon.", geom_type=geom.geom_type
        )
    return geom


def _check_coordinates(geom: GEOSGeometry) -> None:
    minx, miny, maxx, maxy = geom.extent
    if minx < -180 or maxx > 180 or miny < -90 or maxy > 90:
        raise DomainError("aoi_bad_coordinates", "Coordinates must be WGS84 lon/lat degrees.")


def area_ha_of(geom: GEOSGeometry) -> float:
    """Area in hectares computed by PostGIS in the equal-area CRS."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT ST_Area(ST_Transform(ST_GeomFromEWKB(%s), %s))",
            [bytes(geom.ewkb), settings.MFIS_EQUAL_AREA_SRID],
        )
        row = cursor.fetchone()
    return float(row[0]) / M2_PER_HA


def clean_aoi_geometry(geometry: dict[str, Any] | str) -> CleanGeometry:
    """Parse, validate, repair and measure an AOI geometry.

    Raises:
        DomainError: with codes ``aoi_invalid_geojson``, ``aoi_not_polygon``,
            ``aoi_bad_coordinates``, ``aoi_too_many_vertices``, ``aoi_empty``, ``aoi_too_large``.
    """
    geom = _parse(geometry)
    _check_coordinates(geom)
    max_vertices = settings.MFIS_AOI_MAX_VERTICES
    if geom.num_points > max_vertices:
        raise DomainError(
            "aoi_too_many_vertices",
            f"AOI has {geom.num_points} vertices; the limit is {max_vertices}.",
            max=max_vertices,
            actual=geom.num_points,
        )
    with connection.cursor() as cursor:
        cursor.execute(
            """
            WITH g AS (SELECT ST_SetSRID(ST_GeomFromEWKB(%s), 4326) AS geom)
            SELECT ST_IsValid(geom),
                   ST_AsEWKB(ST_Multi(ST_CollectionExtract(ST_MakeValid(geom), 3)))
            FROM g
            """,
            [bytes(geom.ewkb)],
        )
        is_valid, ewkb = cursor.fetchone()
    fixed = GEOSGeometry(memoryview(ewkb))
    fixed.srid = 4326
    if fixed.empty or not isinstance(fixed, MultiPolygon):
        raise DomainError("aoi_empty", "AOI has no area after repair.")
    area_ha = area_ha_of(fixed)
    max_km2 = settings.MFIS_AOI_MAX_AREA_KM2
    if area_ha > max_km2 * HA_PER_KM2:
        raise DomainError(
            "aoi_too_large",
            f"AOI area {area_ha / HA_PER_KM2:.0f} km² exceeds the {max_km2:.0f} km² limit.",
            max_km2=max_km2,
            actual_km2=round(area_ha / HA_PER_KM2, 1),
        )
    return CleanGeometry(geom=fixed, area_ha=area_ha, was_repaired=not bool(is_valid))
