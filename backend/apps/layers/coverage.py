"""Spatial coverage of a layer over an AOI (share of the AOI area inside the layer's extent).

A COG built for the pilot holds no data outside the pilot polygon, so statistics over an AOI
that only touches it describe a sliver, not the AOI. The summary therefore reports a value only
when ``coverage >= MIN_COVERAGE`` and states the covered share when it is below
``FULL_COVERAGE``. Areas are compared in the equal-area projection (EPSG:6933, §3).
"""

from __future__ import annotations

from django.conf import settings
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.db import connection

from apps.analysis.models import ZonalStat
from apps.aoi.models import AdminUnit, Aoi
from apps.layers.models import Layer

MIN_COVERAGE = 0.5
FULL_COVERAGE = 0.99


def _multi(geom: GEOSGeometry | None) -> MultiPolygon | None:
    if geom is None:
        return None
    if isinstance(geom, MultiPolygon):
        return geom
    return MultiPolygon(geom, srid=geom.srid)


def extent_geometry(name: str) -> MultiPolygon | None:
    """Geometry of a named extent: the pilot AOI, the country or the module 03 region."""
    if name == "pilot":
        pilot = Aoi.objects.filter(is_pilot=True).order_by("created_at").first()
        return _multi(pilot.geom) if pilot else None
    if name == "national":
        country = AdminUnit.objects.filter(level=AdminUnit.Level.COUNTRY).first()
        return _multi(country.geom) if country else None
    return None


def coverage(aoi: Aoi, layer: Layer) -> float:
    """Share (0-1) of the AOI area inside ``layer.extent``; 1 when the extent is unknown.

    Cached per (AOI, layer) in ``zonal_stat.stats_json["coverage"]``.
    """
    if layer.extent is None:
        return 1.0
    row = ZonalStat.objects.filter(aoi=aoi, layer=layer).first()
    if row is not None and "coverage" in row.stats_json:
        return float(row.stats_json["coverage"])
    srid = int(settings.MFIS_EQUAL_AREA_SRID)
    with connection.cursor() as cur:
        cur.execute(
            """
            SELECT ST_Area(ST_Transform(ST_Intersection(a.geom, l.extent), %s))
                 / NULLIF(ST_Area(ST_Transform(a.geom, %s)), 0)
            FROM aoi a, layer l WHERE a.id = %s AND l.id = %s
            """,
            [srid, srid, aoi.pk, layer.pk],
        )
        found = cur.fetchone()
    share = min(max(float(found[0] or 0.0), 0.0), 1.0) if found else 0.0
    row = row or ZonalStat.objects.create(aoi=aoi, layer=layer, stats_json={})
    row.stats_json = {**row.stats_json, "coverage": round(share, 4)}
    row.save(update_fields=["stats_json", "computed_at"])
    return share
