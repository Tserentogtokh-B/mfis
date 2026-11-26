"""Terrain from Copernicus DEM GLO-30 via Earth Engine (CLAUDE.md §4.1, §7.1; phase 1b).

Outputs (EPSG:32649, 30 m, AOI grid):

* ``data/features/terrain_glo30.tif`` — feature stack for modules 01/03/05:
  ``elevation_m`` (float32), ``slope_deg``, ``aspect_sin``, ``aspect_cos``.
* ``data/cog/m01/hillshade_glo30.tif`` — uint8 hillshade (azimuth/elevation from mfis.yaml),
  registered as map layer ``hillshade``.

Slope/aspect/hillshade are computed by ``ee.Terrain`` after resampling the DEM bilinearly onto
the output grid. GLO-30 is a surface model (canopy and buildings included), noted in the
attribution and docs/methods.md.

Usage::

    python -m pipelines.layers.dem_layers
"""

from __future__ import annotations

import json
import logging

import ee
import numpy as np
import rasterio
from shapely.geometry import shape
from shapely.ops import unary_union

from pipelines.common.config import aoi_dir, data_dir, load_config, load_datasets
from pipelines.common.grid import Grid, grid_for
from pipelines.gee.download import download
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog

log = logging.getLogger("dem_layers")

FEATURE_BANDS = ["elevation_m", "slope_deg", "aspect_sin", "aspect_cos"]
FLOAT_NODATA = -9999.0
HILLSHADE_NODATA = 0


def dem_image(collection_id: str, band: str) -> ee.Image:
    """Mosaic the GLO-30 tiles into one bilinearly resampled elevation image."""
    col = ee.ImageCollection(collection_id).select(band)
    proj = col.first().projection()
    return col.mosaic().setDefaultProjection(proj).resample("bilinear").rename("elevation_m")


def terrain_image(dem: ee.Image, azimuth: float, elevation: float) -> ee.Image:
    """Elevation, slope, aspect (sin/cos) and hillshade bands."""
    slope = ee.Terrain.slope(dem).rename("slope_deg")
    aspect_rad = ee.Terrain.aspect(dem).multiply(np.pi / 180)
    hillshade = ee.Terrain.hillshade(dem, azimuth, elevation).rename("hillshade")
    return ee.Image.cat(
        dem,
        slope,
        aspect_rad.sin().rename("aspect_sin"),
        aspect_rad.cos().rename("aspect_cos"),
        hillshade,
    )


def _write_features(arr: np.ndarray, grid: Grid) -> str:
    path = data_dir() / "features" / "terrain_glo30.tif"
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff",
        "width": grid.width,
        "height": grid.height,
        "count": arr.shape[0],
        "dtype": "float32",
        "crs": grid.crs,
        "transform": grid.transform,
        "nodata": FLOAT_NODATA,
        "compress": "deflate",
        "tiled": True,
        "blockxsize": 512,
        "blockysize": 512,
    }
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(arr.astype("float32"))
        dst.descriptions = tuple(FEATURE_BANDS)
    log.info("wrote features %s", path)
    return str(path)


def build() -> LayerRecord:
    """Download terrain for the pilot AOI and write features + hillshade COG."""
    initialize()
    cfg = load_config()
    tcfg = cfg["terrain"]
    ds = load_datasets()["copernicus_dem_glo30"]
    crs = str(cfg["crs"]["storage_utm_khentii"])
    fc = json.loads((aoi_dir() / "pilot.geojson").read_text(encoding="utf-8"))
    aoi = unary_union([shape(f["geometry"]) for f in fc["features"]])
    grid = grid_for(aoi, crs, float(tcfg["scale_m"]))
    log.info("grid %s %dx%d @ %.0f m", crs, grid.width, grid.height, grid.scale)

    img = terrain_image(
        dem_image(str(ds["gee_id"]), str(tcfg["dem_band"])),
        float(tcfg["hillshade_azimuth_deg"]),
        float(tcfg["hillshade_elevation_deg"]),
    )
    feats = download(img, grid, FEATURE_BANDS, dtype="float32", nodata=FLOAT_NODATA)
    _write_features(feats, grid)

    hs = download(img, grid, ["hillshade"], dtype="uint8", nodata=HILLSHADE_NODATA)[0]
    hs[hs == 0] = 1  # keep genuine black shade distinct from nodata
    rel = "m01/hillshade_glo30.tif"
    dest = write_cog(hs, grid.transform, crs, cog_dir() / rel, nodata=HILLSHADE_NODATA)
    return LayerRecord(
        module="m01",
        slug="hillshade",
        title_mn="Рельефийн сүүдэр (Copernicus DEM)",
        title_en="Hillshade (Copernicus DEM)",
        unit="",
        cog_path=f"/data/cog/{rel}",
        dataset_version=f"Copernicus DEM GLO-30 {ds['version']} (GEE {ds['gee_id']})",
        source_attribution=str(ds["attribution"]),
        license=str(ds["license"]),
        palette="none",
        legend_json={"type": "shade", "azimuth": tcfg["hillshade_azimuth_deg"]},
        sha256=sha256_file(dest),
    )


def main() -> None:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    record = build()
    path = update_manifest([record])
    print(f"{record.slug}: {record.cog_path} sha256={record.sha256[:12]}… -> {path}")


if __name__ == "__main__":
    main()
