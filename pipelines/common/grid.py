"""Shared AOI raster grids: every layer and feature is written on the same pixel grid."""

from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import dataclass

from pyproj import Transformer
from rasterio.transform import Affine
from shapely.geometry.base import BaseGeometry


@dataclass(frozen=True, slots=True)
class Grid:
    """A north-up raster grid in a projected CRS."""

    crs: str
    transform: Affine
    width: int
    height: int

    @property
    def scale(self) -> float:
        """Pixel size in CRS units (metres)."""
        return float(self.transform.a)


def grid_for(aoi: BaseGeometry, crs: str, scale_m: float, pad_m: float = 300.0) -> Grid:
    """Grid covering ``aoi`` (EPSG:4326) in ``crs`` with pixel edges snapped to ``scale_m``.

    Snapping origins to multiples of the pixel size keeps grids of different layers aligned.
    """
    to_utm = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    # Densify the bounding ring so curved UTM edges are covered.
    minx, miny, maxx, maxy = aoi.bounds
    n = 50
    xs = [minx + (maxx - minx) * i / n for i in range(n + 1)]
    ys = [miny + (maxy - miny) * i / n for i in range(n + 1)]
    ring = (
        [(x, miny) for x in xs]
        + [(maxx, y) for y in ys]
        + [(x, maxy) for x in xs]
        + [(minx, y) for y in ys]
    )
    ux, uy = to_utm.transform([p[0] for p in ring], [p[1] for p in ring])
    x0 = math.floor((min(ux) - pad_m) / scale_m) * scale_m
    y1 = math.ceil((max(uy) + pad_m) / scale_m) * scale_m
    x1 = math.ceil((max(ux) + pad_m) / scale_m) * scale_m
    y0 = math.floor((min(uy) - pad_m) / scale_m) * scale_m
    width = round((x1 - x0) / scale_m)
    height = round((y1 - y0) / scale_m)
    return Grid(crs, Affine(scale_m, 0.0, x0, 0.0, -scale_m, y1), width, height)


def chunk_windows(grid: Grid, chunk_px: int) -> Iterator[tuple[int, int, int, int]]:
    """Yield ``(row_off, col_off, height, width)`` chunks tiling the grid."""
    for r in range(0, grid.height, chunk_px):
        for c in range(0, grid.width, chunk_px):
            yield r, c, min(chunk_px, grid.height - r), min(chunk_px, grid.width - c)
