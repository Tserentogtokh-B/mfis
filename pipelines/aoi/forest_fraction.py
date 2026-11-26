"""Approximate forest fraction per polygon from Hansen ``treecover2000`` tiles.

Used only to *select* the pilot AOI (which sums are forested). It is not a reported statistic:
reported forest areas come from module 01 with area-adjusted estimation (CLAUDE.md §7.8).

Method: read each tile over the polygons' bounding box with integer decimation (nearest
neighbour), rasterise polygon ids on the same grid, and count forest pixels
(``treecover2000 >= threshold``). Pixels are weighted by cos(latitude) because the grid is
geographic (EPSG:4326) and pixel area shrinks northwards.
"""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.windows import Window, from_bounds


def _read_decimated(
    src: rasterio.DatasetReader, bounds: tuple[float, float, float, float], decimation: int
) -> tuple[np.ndarray, Affine] | None:
    window = from_bounds(*bounds, transform=src.transform)
    window = (
        window.round_offsets().round_lengths().intersection(Window(0, 0, src.width, src.height))
    )
    if window.width <= 0 or window.height <= 0:
        return None
    out_h = max(1, int(window.height) // decimation)
    out_w = max(1, int(window.width) // decimation)
    data = src.read(1, window=window, out_shape=(out_h, out_w), resampling=Resampling.nearest)
    base = src.window_transform(window)
    transform = base @ Affine.scale(window.width / out_w, window.height / out_h)
    return data, transform


def forest_fraction(
    polygons: gpd.GeoDataFrame,
    tiles: list[Path],
    *,
    threshold_pct: int,
    decimation: int = 3,
) -> pd.DataFrame:
    """Forest fraction per polygon.

    Args:
        polygons: Polygons in EPSG:4326; their index is used as the id.
        tiles: Hansen ``treecover2000`` GeoTIFF paths covering the polygons.
        threshold_pct: Tree-cover threshold (%) for a pixel to count as forest.
        decimation: Integer read decimation (3 -> ~90 m sampling of the 30 m product).

    Returns:
        DataFrame indexed like ``polygons`` with ``forest_fraction`` (0-1) and
        ``sampled_weight`` (relative sample size; 0 means not covered by any tile).
    """
    polys = polygons.to_crs("EPSG:4326")
    ids = np.arange(1, len(polys) + 1, dtype=np.int32)
    forest_w = np.zeros(len(polys) + 1)
    total_w = np.zeros(len(polys) + 1)
    bounds = tuple(polys.total_bounds)
    for tile in tiles:
        with rasterio.open(tile) as src:
            read = _read_decimated(src, bounds, decimation)
        if read is None:
            continue
        data, transform = read
        labels = rasterize(
            zip(polys.geometry, ids, strict=True),
            out_shape=data.shape,
            transform=transform,
            fill=0,
            dtype="int32",
        )
        rows = np.arange(data.shape[0])
        lat = transform.f + (rows + 0.5) * transform.e
        weight_rows = np.cos(np.deg2rad(lat))
        weights = np.broadcast_to(weight_rows[:, None], data.shape)
        is_forest = data >= threshold_pct
        forest_w += np.bincount(
            labels.ravel(), weights=(weights * is_forest).ravel(), minlength=len(ids) + 1
        )
        total_w += np.bincount(labels.ravel(), weights=weights.ravel(), minlength=len(ids) + 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        frac = np.where(total_w[1:] > 0, forest_w[1:] / total_w[1:], np.nan)
    return pd.DataFrame(
        {"forest_fraction": frac, "sampled_weight": total_w[1:]}, index=polygons.index
    )
