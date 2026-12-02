"""Mask display COGs outside Mongolia or the pilot AOI (fix 2026-12-02).

The national products (``global_products.py``) are downloaded on the bounding box of Mongolia
and the Sentinel-2 true colour on the pilot's bounding box, so they also showed Russia, China
or a rectangle around the pilot. This sets every cell outside the polygon to the COG's nodata,
block by block on disk (bounded memory), and rewrites the COG in place.

Usage::

    python -m pipelines.layers.mask_cogs            # every COG in TARGETS that exists
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Literal

import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.features import geometry_mask
from shapely.geometry import box, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform as shp_transform

from pipelines.common.config import data_dir
from pipelines.layers.cog import cog_dir
from pipelines.layers.national import to_cog

log = logging.getLogger("mask_cogs")

Resampling = Literal["nearest", "average"]

# COG path -> (polygon, overview resampling, fill value outside; None = the COG's nodata).
# Burn year: nodata is 0, so "average" overviews average only burned cells and keep small,
# sparse burns visible when zoomed out (nearest dropped them; the year shown zoomed out is the
# mean burn year of the block, exact at full resolution). Canopy height: the map draws 0
# transparent (legend display_nodata), so the outside is 0, not the file's 255 (which TiTiler
# would paint in the top colour).
TARGETS: dict[str, tuple[Literal["country", "pilot"], Resampling, int | None]] = {
    "national/burn_year_gabam_2001_2021.tif": ("country", "average", None),
    "national/canopy_height_eth_2020.tif": ("country", "average", 0),
    "national/biomass_cci_v6_2022.tif": ("country", "average", None),
    "m01/s2_truecolor_summer_2025.tif": ("pilot", "average", None),
}


def polygon(kind: str) -> BaseGeometry:
    """Mongolia (geoBoundaries ADM0) or the pilot AOI, lon/lat."""
    if kind == "pilot":
        fc = json.loads((data_dir() / "aoi" / "pilot.geojson").read_text(encoding="utf-8"))
        return shape(fc["features"][0]["geometry"]).buffer(0)
    fc = json.loads((data_dir() / "aoi" / "admin_units.geojson").read_text(encoding="utf-8"))
    return next(
        shape(f["geometry"]).buffer(0)
        for f in fc["features"]
        if f["properties"]["level"] == "country"
    )


def mask_cog(
    path: Path, geom4326: BaseGeometry, resampling: Resampling, fill: int | None = None
) -> int:
    """Set cells outside ``geom4326`` to nodata and rewrite the COG; returns cells masked."""
    tmp = path.with_suffix(".masked.tif")
    masked = 0
    with rasterio.open(path) as src:
        nodata = src.nodata if src.nodata is not None else 0
        geom = shp_transform(
            Transformer.from_crs("EPSG:4326", src.crs, always_xy=True).transform, geom4326
        )
        profile = src.profile.copy()
        profile.update(
            driver="GTiff",
            tiled=True,
            blockxsize=512,
            blockysize=512,
            compress="deflate",
            BIGTIFF="YES",
            nodata=nodata,
        )
        with rasterio.open(tmp, "w", **profile) as dst:
            for _, win in src.block_windows(1):
                data = src.read(window=win)
                wt = src.window_transform(win)
                bounds = rasterio.windows.bounds(win, src.transform)
                part = geom.intersection(box(*bounds))
                if part.is_empty:
                    inside = np.zeros(data.shape[1:], dtype=bool)
                else:
                    inside = geometry_mask(
                        [mapping(part)], out_shape=data.shape[1:], transform=wt, invert=True
                    )
                masked += int((~inside).sum())
                data[:, ~inside] = nodata if fill is None else fill
                dst.write(data, window=win)
            dst.update_tags(**src.tags())
            dst.descriptions = src.descriptions
    to_cog(tmp, path, resampling)
    tmp.unlink()
    return masked


def main() -> None:
    """Mask every target COG that exists (or only those whose path contains a --only term)."""
    import argparse

    parser = argparse.ArgumentParser(description="Mask display COGs outside Mongolia / pilot")
    parser.add_argument("--only", default="", help="comma-separated path fragments")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    terms = [t for t in args.only.split(",") if t]
    for rel, (kind, resampling, fill) in TARGETS.items():
        if terms and not any(t in rel for t in terms):
            continue
        path = cog_dir() / rel
        if not path.exists():
            log.info("skip %s (missing)", rel)
            continue
        n = mask_cog(path, polygon(kind), resampling, fill)
        print(f"{rel}: masked {n} cells outside the {kind}")


if __name__ == "__main__":
    main()
