"""Mask display COGs outside Mongolia or the pilot AOI (fix 2026-12-02, extended 2026-12-11).

Earth Engine downloads cover a rectangle: the national products (``global_products.py``) the
bounding box of Mongolia, the pilot layers (Sentinel-2 true colour and NDVI, Landsat NDVI,
hillshade) the pilot's bounding box. Unmasked, the map showed Russia, China or a rectangle
around the pilot. This sets every cell outside the polygon to the COG's nodata, block by block
on disk (bounded memory), rewrites the COG in place and refreshes its checksum in
``data/cog/layers.json``. The writers call :func:`clip_to_extent` right after ``write_cog``;
running this module re-applies the mask to files written before that.

Usage::

    python -m pipelines.layers.mask_cogs            # every COG matching TARGETS
    python -m pipelines.layers.mask_cogs --only ndvi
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

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.common.config import data_dir
from pipelines.layers.cog import MANIFEST_NAME, cog_dir, sha256_file
from pipelines.layers.national import to_cog

log = logging.getLogger("mask_cogs")

Resampling = Literal["nearest", "average"]
Extent = Literal["country", "pilot"]

# COG path pattern -> (polygon, overview resampling, fill value outside; None = the COG's
# nodata). The resampling matches each writer's ``write_cog`` call, except burn year: nodata is
# 0, so "average" overviews average only burned cells and keep small, sparse burns visible when
# zoomed out (nearest dropped them; the year shown zoomed out is the mean burn year of the
# block, exact at full resolution). Canopy height: the map draws 0 transparent (legend
# display_nodata), so the outside is 0, not the file's 255 (which TiTiler would paint in the
# top colour). The national DEM is not listed: it drives the 3D terrain, where nodata would
# become cliffs at the border.
TARGETS: dict[str, tuple[Extent, Resampling, int | None]] = {
    "national/burn_year_gabam_*.tif": ("country", "average", None),
    "national/canopy_height_eth_*.tif": ("country", "average", 0),
    "national/biomass_cci_v6_*.tif": ("country", "average", None),
    "m01/s2_truecolor_*.tif": ("pilot", "average", None),
    "m01/s2_ndvi_summer_*.tif": ("pilot", "average", None),
    "m01/ndvi_summer_*_landsat8.tif": ("pilot", "average", None),
    "m01/hillshade_glo30.tif": ("pilot", "nearest", None),
}


def polygon(kind: Extent) -> BaseGeometry:
    """Mongolia (geoBoundaries ADM0) or the pilot AOI, lon/lat."""
    if kind == "pilot":
        return load_pilot_aoi().buffer(0)
    fc = json.loads((data_dir() / "aoi" / "admin_units.geojson").read_text(encoding="utf-8"))
    return next(
        shape(f["geometry"]).buffer(0)
        for f in fc["features"]
        if f["properties"]["level"] == "country"
    )


def mask_cog(
    path: Path, geom4326: BaseGeometry, resampling: Resampling, fill: int | None = None
) -> int:
    """Set cells outside ``geom4326`` to nodata (or ``fill``) and rewrite the COG.

    Returns the number of cells outside the polygon (masked or already empty).
    """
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


def target_for(rel: str) -> tuple[Extent, Resampling, int | None] | None:
    """The TARGETS entry whose pattern matches a path relative to ``data/cog``."""
    for pattern, spec in TARGETS.items():
        if Path(rel).match(pattern):
            return spec
    return None


def clip_to_extent(dest: Path) -> Path:
    """Mask a freshly written display COG to its extent (no-op for paths not in TARGETS)."""
    rel = dest.relative_to(cog_dir()).as_posix()
    spec = target_for(rel)
    if spec is not None:
        kind, resampling, fill = spec
        mask_cog(dest, polygon(kind), resampling, fill)
    return dest


def refresh_checksums(paths: list[Path]) -> int:
    """Update ``sha256`` of manifest records whose COG was rewritten; returns records changed."""
    manifest = cog_dir() / MANIFEST_NAME
    if not manifest.exists() or not paths:
        return 0
    doc = json.loads(manifest.read_text(encoding="utf-8"))
    digests = {f"/data/cog/{p.relative_to(cog_dir()).as_posix()}": sha256_file(p) for p in paths}
    changed = 0
    for rec in doc["layers"]:
        digest = digests.get(rec["cog_path"])
        if digest is not None and rec.get("sha256") != digest:
            rec["sha256"] = digest
            changed += 1
    if changed:
        manifest.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return changed


def matching_cogs(terms: list[str]) -> list[Path]:
    """COGs under ``data/cog`` matching TARGETS (and any ``--only`` term), sorted."""
    root = cog_dir()
    found = {p for pattern in TARGETS for p in root.glob(pattern) if ".masked." not in p.name}
    if terms:
        found = {p for p in found if any(t in p.relative_to(root).as_posix() for t in terms)}
    return sorted(found)


def main() -> None:
    """Mask every target COG that exists (or only those whose path contains a --only term)."""
    import argparse

    parser = argparse.ArgumentParser(description="Mask display COGs outside Mongolia / pilot")
    parser.add_argument("--only", default="", help="comma-separated path fragments")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    terms = [t for t in args.only.split(",") if t]
    done: list[Path] = []
    for path in matching_cogs(terms):
        rel = path.relative_to(cog_dir()).as_posix()
        spec = target_for(rel)
        if spec is None:
            continue
        kind, resampling, fill = spec
        n = mask_cog(path, polygon(kind), resampling, fill)
        done.append(path)
        print(f"{rel}: {n} cells outside the {kind}")
    print(f"manifest: {refresh_checksums(done)} checksum(s) updated")


if __name__ == "__main__":
    main()
