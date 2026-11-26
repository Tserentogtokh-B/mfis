"""Module 03 training region: union of aimags around the pilot (``m03_risk.training_region``).

The pilot AOI alone holds too few independent fire events to learn transferable
susceptibility (docs/methods.md 3.3-3.5), so module 03 trains on the forests of the
surrounding aimags and still maps and reports the pilot. Geometry: geoBoundaries ADM1
(``data/reference/geoboundaries/MNG_ADM1.geojson``), selected by ``shapeISO``, unioned and
simplified by ``simplify_deg`` to keep Earth Engine requests small.
"""

from __future__ import annotations

import json
from functools import cache

import ee
from shapely.geometry import mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

from pipelines.common.config import load_config, reference_dir


@cache
def load_training_region() -> BaseGeometry:
    """Training region in EPSG:4326 (simplified union of the configured aimags)."""
    cfg = load_config()["m03_risk"]["training_region"]
    wanted = {str(c) for c in cfg["iso"]}
    fc = json.loads(
        (reference_dir() / "geoboundaries" / "MNG_ADM1.geojson").read_text(encoding="utf-8")
    )
    parts = [shape(f["geometry"]) for f in fc["features"] if f["properties"]["shapeISO"] in wanted]
    found = {f["properties"]["shapeISO"] for f in fc["features"]} & wanted
    if found != wanted:
        msg = f"training region codes not in geoBoundaries ADM1: {sorted(wanted - found)}"
        raise ValueError(msg)
    union = unary_union(parts).buffer(0)
    return union.simplify(float(cfg["simplify_deg"]), preserve_topology=True)


def region_geometry() -> ee.Geometry:
    """The training region as an Earth Engine geometry."""
    return ee.Geometry(mapping(load_training_region()), opt_proj="EPSG:4326", opt_geodesic=False)
