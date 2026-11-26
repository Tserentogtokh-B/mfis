"""Hansen Global Forest Change v1.13 — direct HTTP tile access (CC BY 4.0).

Tiles are 10° x 10° GeoTIFFs named after their upper-left corner, e.g. ``50N_100E`` covers
40-50 °N, 100-110 °E. Used in phase 0 for AOI selection (forest fraction) without needing GEE;
later phases use the same dataset version through GEE (``hansen_gfc`` in datasets.yaml).
"""

from __future__ import annotations

import math
from pathlib import Path

from pipelines.common.config import load_datasets, reference_dir
from pipelines.common.http import download

TILE_DEG = 10


def _lat_label(lat_top: int) -> str:
    return f"{abs(lat_top):02d}{'N' if lat_top >= 0 else 'S'}"


def _lon_label(lon_left: int) -> str:
    return f"{abs(lon_left):03d}{'E' if lon_left >= 0 else 'W'}"


def tiles_for_bbox(minx: float, miny: float, maxx: float, maxy: float) -> list[str]:
    """Hansen tile ids (e.g. ``"50N_100E"``) intersecting a lon/lat bounding box."""
    tops = range(
        math.ceil(miny / TILE_DEG) * TILE_DEG, math.ceil(maxy / TILE_DEG) * TILE_DEG + 1, TILE_DEG
    )
    lefts = range(
        math.floor(minx / TILE_DEG) * TILE_DEG,
        math.floor(maxx / TILE_DEG) * TILE_DEG + 1,
        TILE_DEG,
    )
    tiles: list[str] = []
    for top in tops:
        if top - TILE_DEG >= maxy:  # tile lies entirely north of the bbox
            continue
        tiles.extend(f"{_lat_label(top)}_{_lon_label(left)}" for left in lefts)
    return tiles


def tile_url(band: str, tile: str) -> str:
    """HTTP URL of one Hansen tile for ``band`` (e.g. ``treecover2000``, ``lossyear``)."""
    template = str(load_datasets()["hansen_gfc"]["http_tiles"])
    return template.format(band=band, tile=tile)


def fetch_tiles(band: str, bbox: tuple[float, float, float, float]) -> list[Path]:
    """Download (cached) all tiles of ``band`` covering ``bbox`` = (minx, miny, maxx, maxy)."""
    version = str(load_datasets()["hansen_gfc"]["version"])
    out_dir = reference_dir() / "hansen" / version
    return [
        download(tile_url(band, tile), out_dir / f"{band}_{tile}.tif")
        for tile in tiles_for_bbox(*bbox)
    ]
