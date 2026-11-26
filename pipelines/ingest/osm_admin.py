"""Cyrillic (Mongolian) names for administrative units from OpenStreetMap (ODbL).

geoBoundaries ships Latin names only. OSM relations (admin_level 4 = aimag, 6 = sum) carry the
official Cyrillic names. Only tags and a centre point are requested (a light Overpass query),
and the response is cached on disk.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import geopandas as gpd
from shapely.geometry import Point

from pipelines.common.config import reference_dir
from pipelines.common.geo import cyrillic_name
from pipelines.common.http import post_json

log = logging.getLogger(__name__)

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
QUERY = (
    '[out:json][timeout:120];area["ISO3166-1"="MN"][admin_level=2]->.mn;'
    '(relation(area.mn)[boundary=administrative][admin_level~"^(4|6)$"];);out tags center;'
)


def _cache_path() -> Path:
    return reference_dir() / "osm" / "mn_admin_names.json"


def fetch_admin_names() -> gpd.GeoDataFrame:
    """Return OSM admin relations as points with ``admin_level``, ``name_mn``, ``name_en``."""
    path = _cache_path()
    if path.exists():
        payload = json.loads(path.read_text(encoding="utf-8"))
    else:
        payload = post_json(OVERPASS_URL, {"data": QUERY})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    rows = []
    for el in payload.get("elements", []):
        tags = el.get("tags", {})
        center = el.get("center")
        if not center:
            continue
        name_mn = (
            tags.get("name:mn-Cyrl")
            or cyrillic_name(tags.get("name:mn"))
            or cyrillic_name(tags.get("name"))
        )
        rows.append(
            {
                "osm_id": el["id"],
                "admin_level": int(tags.get("admin_level", 0)),
                "name_mn": name_mn,
                "name_en": tags.get("name:en") or tags.get("int_name"),
                "iso": tags.get("ISO3166-2"),
                "geometry": Point(center["lon"], center["lat"]),
            }
        )
    log.info("OSM admin names: %d relations", len(rows))
    return gpd.GeoDataFrame(rows, geometry="geometry", crs="EPSG:4326")
