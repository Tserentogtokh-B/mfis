"""Load the configured pilot AOI (``data/aoi/pilot.geojson``) as a shapely geometry."""

from __future__ import annotations

import json

from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pipelines.common.config import aoi_dir


def load_pilot_aoi() -> BaseGeometry:
    """Union of all pilot features in EPSG:4326."""
    fc = json.loads((aoi_dir() / "pilot.geojson").read_text(encoding="utf-8"))
    return unary_union([shape(f["geometry"]) for f in fc["features"]])
