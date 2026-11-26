"""Shared AOI grid: snapped origins, full coverage, chunking without gaps or overlaps."""

from __future__ import annotations

import numpy as np
from pyproj import Transformer
from shapely.geometry import box

from pipelines.common.grid import Grid, chunk_windows, grid_for


def test_grid_is_snapped_and_covers_aoi() -> None:
    aoi = box(109.07, 47.89, 111.03, 49.36)
    grid = grid_for(aoi, "EPSG:32649", 30.0)
    t = grid.transform
    assert t.a == 30.0
    assert t.e == -30.0
    assert t.c % 30 == 0
    assert t.f % 30 == 0
    to_utm = Transformer.from_crs("EPSG:4326", "EPSG:32649", always_xy=True)
    for lon, lat in [(109.07, 47.89), (111.03, 49.36), (109.07, 49.36), (111.03, 47.89)]:
        x, y = to_utm.transform(lon, lat)
        col, row = ~t @ (x, y)
        assert 0 <= col < grid.width
        assert 0 <= row < grid.height


def test_same_aoi_gives_identical_grid() -> None:
    aoi = box(110.0, 48.0, 110.5, 48.5)
    assert grid_for(aoi, "EPSG:32649", 30.0) == grid_for(aoi, "EPSG:32649", 30.0)


def test_chunks_tile_the_grid_exactly() -> None:
    grid = Grid(
        "EPSG:32649", grid_for(box(110, 48, 110.2, 48.2), "EPSG:32649", 30.0).transform, 2500, 1300
    )
    cover = np.zeros((grid.height, grid.width), dtype=np.int32)
    for r, c, h, w in chunk_windows(grid, 1024):
        assert h <= 1024
        assert w <= 1024
        cover[r : r + h, c : c + w] += 1
    assert (cover == 1).all()
