"""Sentinel-2 display layers for the pilot AOI (phase 1c, CLAUDE.md §5.1, §7.1).

* ``ndvi-summer`` — one COG per year (2019..2025): band 1 NDVI x 10000 (int16), band 2 ``n_obs``
  (clear observations in the summer window). Computed at ``display_scale_m`` (30 m); Earth Engine
  aggregates the 10 m inputs by mean before compositing at that scale.
* ``s2-truecolor`` — RGB (B4, B3, B2) summer composite at 10 m, linear stretch
  0..``truecolor_reflectance_max`` -> 1..255 (uint8, 0 = nodata). Basemap context only.

Full-resolution features for the models stay in Earth Engine (phase 2); only display products
are cached locally (quota rule §11).

Usage::

    python -m pipelines.layers.s2_layers --ndvi --truecolor
"""

from __future__ import annotations

import argparse
import logging

import ee
import numpy as np
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom
from shapely.geometry import mapping

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.common.config import load_config, load_datasets
from pipelines.common.grid import grid_for
from pipelines.gee.download import download
from pipelines.gee.s2 import seasonal_composite, seasons
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog
from pipelines.layers.mask_cogs import clip_to_extent

log = logging.getLogger("s2_layers")

NDVI_SCALE = 10000
INT16_NODATA = -32768
FETCH_NODATA = -9999.0


def _attribution(years: str) -> str:
    return str(load_datasets()["sentinel2_l2a"]["attribution"]).replace("{year}", years)


def encode_ndvi(ndvi: np.ndarray, n_obs: np.ndarray, fetch_nodata: float) -> np.ndarray:
    """Pack NDVI (x10000, int16) and clear-observation count into a 2-band int16 array.

    Pixels without data or with zero clear observations get ``INT16_NODATA`` in band 1.
    """
    valid = (ndvi != fetch_nodata) & (n_obs != fetch_nodata) & (n_obs > 0)
    out = np.full((2, *ndvi.shape), INT16_NODATA, dtype=np.int16)
    out[0][valid] = np.round(np.clip(ndvi[valid], -1, 1) * NDVI_SCALE).astype(np.int16)
    out[1] = np.clip(np.where(n_obs == fetch_nodata, 0, n_obs), 0, 255).astype(np.int16)
    return out


def obs_stats(n_obs: np.ndarray, inside: np.ndarray, min_obs: int) -> dict[str, float]:
    """Clear-observation summary inside the AOI (feeds the legend; §9.4 low confidence)."""
    o = n_obs[inside]
    return {
        "n_obs_median": float(np.median(o)),
        "low_obs_share": round(float(np.mean(o < min_obs)), 4),
        "min_obs": float(min_obs),
    }


def aoi_mask(grid_transform: object, height: int, width: int, crs: str) -> np.ndarray:
    """True inside the pilot AOI on a grid."""
    geom = transform_geom("EPSG:4326", crs, mapping(load_pilot_aoi()))
    return ~geometry_mask([geom], out_shape=(height, width), transform=grid_transform)


def encode_truecolor(rgb: np.ndarray, vmax: float, fetch_nodata: float) -> np.ndarray:
    """Linear stretch of reflectance 0..vmax to 1..255 (uint8); 0 marks nodata."""
    valid = (rgb != fetch_nodata).all(axis=0)
    out = np.zeros(rgb.shape, dtype=np.uint8)
    scaled = np.clip(rgb / vmax, 0, 1) * 254 + 1
    out[:, valid] = scaled[:, valid].astype(np.uint8)
    return out


def build_ndvi(year: int) -> LayerRecord:
    """Summer NDVI + n_obs COG for one year."""
    cfg = load_config()
    pre = cfg["preprocess"]
    crs = str(cfg["crs"]["storage_utm_khentii"])
    aoi = load_pilot_aoi()
    grid = grid_for(aoi, crs, float(pre["display_scale_m"]))
    season = seasons()["summer"]
    img = seasonal_composite(aoi_geometry(), year, season)
    arr = download(img, grid, ["NDVI", "n_obs"], dtype="float32", nodata=FETCH_NODATA, workers=8)
    out = encode_ndvi(arr[0], arr[1], FETCH_NODATA)
    min_obs = int(cfg["validation"]["low_confidence_min_obs"])
    stats = obs_stats(out[1], aoi_mask(grid.transform, grid.height, grid.width, crs), min_obs)
    rel = f"m01/s2_ndvi_summer_{year}.tif"
    dest = write_cog(
        out,
        grid.transform,
        crs,
        cog_dir() / rel,
        nodata=INT16_NODATA,
        band_names=["ndvi_x10000", "n_obs"],
        overview_resampling="average",
        tags={"scale_factor_band1": "0.0001", "season": season.name, "year": str(year)},
    )
    clip_to_extent(dest)  # the download grid is the AOI's bounding box
    start, end = season.dates(year)
    return LayerRecord(
        module="m01",
        slug="ndvi-summer",
        title_mn=f"NDVI, {year} оны зуны композит",
        title_en=f"NDVI, summer {year} composite",
        unit="",
        cog_path=f"/data/cog/{rel}",
        dataset_version="COPERNICUS/S2_SR_HARMONIZED + Cloud Score+ V1",
        source_attribution=_attribution(str(year)),
        license=str(load_datasets()["sentinel2_l2a"]["license"]),
        palette="viridis",
        legend_json={
            "type": "ramp",
            "colormap": "viridis",
            "rescale": [0, NDVI_SCALE],
            "scale_factor": 1 / NDVI_SCALE,
            "bidx": 1,
            "label_min": "0",
            "label_max": "1",
            "temporal": "yearly",
            **stats,
        },
        year=year,
        date_start=start,
        date_end=end,
        sha256=sha256_file(dest),
    )


def build_truecolor() -> LayerRecord:
    """10 m RGB summer composite for the basemap."""
    cfg = load_config()
    pre = cfg["preprocess"]
    crs = str(cfg["crs"]["storage_utm_khentii"])
    year = int(pre["truecolor_year"])
    season = seasons()[str(pre["truecolor_season"])]
    vmax = float(pre["truecolor_reflectance_max"])
    aoi = load_pilot_aoi()
    grid = grid_for(aoi, crs, float(pre["truecolor_scale_m"]))
    img: ee.Image = seasonal_composite(aoi_geometry(), year, season)
    rgb = download(
        img,
        grid,
        ["B4", "B3", "B2"],
        dtype="uint8",
        nodata=FETCH_NODATA,
        workers=8,
        encode=lambda chunk: encode_truecolor(chunk, vmax, FETCH_NODATA),
        out_fill=0,
    )
    rel = f"m01/s2_truecolor_{season.name}_{year}.tif"
    dest = write_cog(
        rgb,
        grid.transform,
        crs,
        cog_dir() / rel,
        nodata=0,
        band_names=["red", "green", "blue"],
        overview_resampling="average",
    )
    clip_to_extent(dest)
    start, end = season.dates(year)
    return LayerRecord(
        module="m01",
        slug="s2-truecolor",
        title_mn=f"Sentinel-2 бодит өнгө, {year} оны зун",
        title_en=f"Sentinel-2 true colour, summer {year}",
        unit="",
        cog_path=f"/data/cog/{rel}",
        dataset_version="COPERNICUS/S2_SR_HARMONIZED + Cloud Score+ V1",
        source_attribution=_attribution(str(year)),
        license=str(load_datasets()["sentinel2_l2a"]["license"]),
        palette="rgb",
        legend_json={"type": "rgb", "stretch": [0, vmax]},
        year=year,
        date_start=start,
        date_end=end,
        sha256=sha256_file(dest),
    )


def main(argv: list[str] | None = None) -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--ndvi", action="store_true", help="build yearly summer NDVI layers")
    parser.add_argument("--truecolor", action="store_true", help="build the 10 m RGB basemap")
    parser.add_argument("--years", default="", help="e.g. 2025 or 2019-2025 (default: config)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    pre = load_config()["preprocess"]
    if args.years:
        a, _, b = args.years.partition("-")
        years = list(range(int(a), int(b or a) + 1))
    else:
        years = list(range(int(pre["s2_first_year"]), int(pre["years"][1]) + 1))
    records: list[LayerRecord] = []
    if args.ndvi:
        for year in years:
            rec = build_ndvi(year)
            update_manifest([rec])  # write after each year so partial runs are usable
            records.append(rec)
            print(f"{rec.slug} {year}: sha256={rec.sha256[:12]}…")
    if args.truecolor:
        rec = build_truecolor()
        update_manifest([rec])
        records.append(rec)
        print(f"{rec.slug}: sha256={rec.sha256[:12]}…")
    log.info("built %d layer(s)", len(records))


if __name__ == "__main__":
    main()
