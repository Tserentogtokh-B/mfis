"""National elevation model for the 3D map (MapLibre terrain; user decision 2026-11-29).

Copernicus DEM GLO-30 (§4.1) mosaicked and bilinearly resampled in Earth Engine to a
3 arc-second grid (1/1200°, ~90 m) over Mongolia's bounding box, downloaded in cached chunks
(``pipelines.gee.download``) and written as an int16 COG in metres (EPSG:4326).

TiTiler serves it as Terrarium-encoded tiles (``algorithm=terrarium``) for MapLibre's
``raster-dem`` source; 90 m is plenty for relief shading at the dashboard's zoom levels. The
DEM is a surface model (canopy included), noted in the attribution like the 30 m layer.

Usage::

    python -m pipelines.layers.terrain             # build
    python -m pipelines.layers.terrain --profile   # one chunk, report its EECU cost
"""

from __future__ import annotations

import argparse
import logging
import math

import numpy as np
from rasterio.transform import Affine

from pipelines.common.config import load_config, load_datasets
from pipelines.common.grid import Grid
from pipelines.gee.download import download
from pipelines.gee.session import initialize
from pipelines.ingest.firms import national_bbox
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog
from pipelines.layers.dem_layers import dem_image

log = logging.getLogger("terrain")

ARC_SECONDS = 3
RES_DEG = ARC_SECONDS / 3600.0
NODATA = -32768
FETCH_NODATA = -32768.0


def national_dem_grid() -> Grid:
    """3 arc-second grid snapped to whole multiples of the cell size over Mongolia (+buffer)."""
    minx, miny, maxx, maxy = national_bbox()
    x0 = math.floor(minx / RES_DEG) * RES_DEG
    y1 = math.ceil(maxy / RES_DEG) * RES_DEG
    width = math.ceil((maxx - x0) / RES_DEG)
    height = math.ceil((y1 - miny) / RES_DEG)
    return Grid("EPSG:4326", Affine(RES_DEG, 0.0, x0, 0.0, -RES_DEG, y1), width, height)


def build(profile: bool = False) -> LayerRecord | None:
    """Download the 90 m DEM and register the COG (``profile``: first chunk only)."""
    initialize()
    tcfg = load_config()["terrain"]
    ds = load_datasets()["copernicus_dem_glo30"]
    grid = national_dem_grid()
    log.info("DEM grid %dx%d @ %.6f deg", grid.width, grid.height, RES_DEG)
    image = dem_image(str(ds["gee_id"]), str(tcfg["dem_band"]))
    if profile:
        small = Grid(grid.crs, grid.transform, 1024, 1024)
        download(image, small, ["elevation_m"], dtype="float32", nodata=FETCH_NODATA)
        return None
    arr = download(
        image,
        grid,
        ["elevation_m"],
        dtype="int16",
        nodata=FETCH_NODATA,
        chunk_px=2048,
        workers=6,
    )[0]
    arr = np.where(arr == FETCH_NODATA, NODATA, arr).astype(np.int16)
    rel = "national/dem_glo30_90m.tif"
    dest = write_cog(
        arr,
        grid.transform,
        grid.crs,
        cog_dir() / rel,
        nodata=NODATA,
        band_names=["elevation_m"],
        overview_resampling="average",
        tags={"source": f"Copernicus DEM GLO-30 {ds['version']}", "resolution": "3 arc-second"},
    )
    return LayerRecord(
        module="m01",
        slug="terrain-dem",
        title_mn="Рельеф (Copernicus DEM, 90 м) — 3D газрын зураг",
        title_en="Elevation (Copernicus DEM, 90 m) — 3D map",
        unit="m",
        cog_path=f"/data/cog/{rel}",
        dataset_version=f"Copernicus DEM GLO-30 {ds['version']} resampled to 3 arc-seconds",
        source_attribution=str(ds["attribution"]),
        license=str(ds["license"]),
        palette="none",
        legend_json={"type": "terrain", "encoding": "terrarium", "temporal": "static"},
        sha256=sha256_file(dest),
        extent="national",
    )


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="National 90 m DEM for the 3D map")
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    record = build(profile=args.profile)
    if record is not None:
        update_manifest([record])
        print(f"{record.slug}: {record.cog_path}")


if __name__ == "__main__":
    main()
