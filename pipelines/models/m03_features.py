"""Module 03 fire-susceptibility features on the shared 30 m AOI grid (CLAUDE.md §7.4).

Static stack (local rasters, cached as ``data/features/m03_static.tif``):

* ``elevation_m``, ``slope_deg``, ``aspect_sin``, ``aspect_cos`` — Copernicus DEM GLO-30
  (``data/features/terrain_glo30.tif``);
* ``treecover2000_pct`` — Hansen GFC v1.13 (fuel density proxy; forest type is not yet mapped);
* ``dist_road_km``, ``dist_settlement_km`` — OpenStreetMap (``pipelines.ingest.osm``);
* ``fwi_clim``, ``isi_clim``, ``dc_clim`` — mean daily CFFWIS value inside the fire window
  (``m03_risk.fire_window``) over ``climatology_years`` (training years only), ERA5-Land noon
  inputs (``data/features/fwi_daily.nc``), bilinear from 0.1° to 30 m.

Year-varying (Earth Engine, for target year ``y``):

* ``ndvi_prev``, ``ndmi_prev`` — Landsat 5/7/8/9 C2 L2 median composite of summer ``y - 1``.

"Prior fire" is not a feature: training labels are MCD64A1 burned area since 2001, so a
burn-history feature would be truncated for early years and share its source with the label.

Labels: ``burned_image`` — MCD64A1 burned (any month) per year, nearest to the 30 m grid.

Sampling frame "forest in year y": Hansen treecover2000 >= ``forest_treecover_min`` and no
stand-replacement loss before ``y`` (loss *in* ``y`` still counts: the fire may cause it).
"""

from __future__ import annotations

import logging
from functools import cache
from pathlib import Path

import ee
import numpy as np
import rasterio
import xarray as xr
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.warp import reproject

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.common.config import data_dir, load_config, load_datasets
from pipelines.common.grid import Grid, grid_for
from pipelines.gee.landsat_c2 import summer_median
from pipelines.ingest.hansen import fetch_tiles
from pipelines.layers.cog import clip_reproject

log = logging.getLogger(__name__)

TERRAIN = ["elevation_m", "slope_deg", "aspect_sin", "aspect_cos"]
ACCESS = ["dist_road_km", "dist_settlement_km"]
CLIMATE = ["fwi_clim", "isi_clim", "dc_clim"]
STATIC = [*TERRAIN, "treecover2000_pct", *ACCESS, *CLIMATE]
YEARLY = ["ndvi_prev", "ndmi_prev"]
FEATURES = [*STATIC, *YEARLY]

#: Mongolian labels for explanations (SHAP "Яагаад?", §9.4).
LABELS_MN = {
    "elevation_m": "Өндөршил",
    "slope_deg": "Налуу",
    "aspect_sin": "Хараа (зүүн–баруун)",
    "aspect_cos": "Хараа (хойд–өмнөд)",
    "treecover2000_pct": "Модны титмийн бүрхэц",
    "dist_road_km": "Зам хүртэлх зай",
    "dist_settlement_km": "Суурин хүртэлх зай",
    "fwi_clim": "Галын цаг агаарын индекс (олон жилийн дундаж)",
    "isi_clim": "Тархалтын хурдны индекс (олон жилийн дундаж)",
    "dc_clim": "Ган гачгийн код (олон жилийн дундаж)",
    "ndvi_prev": "Өмнөх зуны NDVI",
    "ndmi_prev": "Өмнөх зуны NDMI (чийг)",
}

FLOAT_NODATA = np.float32(np.nan)
TC_NODATA = 255


def _cfg() -> dict[str, object]:
    cfg: dict[str, object] = load_config()["m03_risk"]
    return cfg


@cache
def aoi_grid() -> Grid:
    """Shared 30 m AOI grid in the storage UTM zone."""
    crs = str(load_config()["crs"]["storage_utm_khentii"])
    return grid_for(load_pilot_aoi(), crs, 30.0)


def hansen_on_grid(band: str) -> np.ndarray:
    """Hansen ``treecover2000`` or ``lossyear`` on the AOI grid (nearest; 255 outside)."""
    grid = aoi_grid()
    aoi = load_pilot_aoi()
    arr, _ = clip_reproject(
        fetch_tiles(band, aoi.bounds),
        aoi,
        grid.crs,
        grid.scale,
        nodata=TC_NODATA,
        outside_value=TC_NODATA,
        dst_grid=(grid.transform, grid.width, grid.height),
    )
    return arr


def forest_frame(treecover: np.ndarray, lossyear: np.ndarray, year: int) -> np.ndarray:
    """True where the pixel is forest at the start of ``year`` (module docstring)."""
    tc_min = int(str(_cfg()["forest_treecover_min"]))
    loss = lossyear.astype(np.int32)
    no_loss_before = (loss == 0) | (loss == TC_NODATA) | (loss + 2000 >= year)
    return (treecover != TC_NODATA) & (treecover >= tc_min) & no_loss_before


def fire_window_mask(times: np.ndarray, window: tuple[str, str]) -> np.ndarray:
    """True for timestamps whose month-day lies inside ``window`` ("MM-DD", inclusive)."""
    t = xr.DataArray(times)
    md = t.dt.month.values * 100 + t.dt.day.values
    lo, hi = (int(w.replace("-", "")) for w in window)
    return (md >= lo) & (md <= hi)


def fwi_climatology(grid: Grid) -> np.ndarray:
    """``(3, h, w)`` mean fire-window FWI, ISI, DC over the climatology years, bilinear."""
    cfg = _cfg()
    y0, y1 = (int(y) for y in cfg["climatology_years"])  # type: ignore[attr-defined]
    window = tuple(str(w) for w in cfg["fire_window"])  # type: ignore[attr-defined]
    ds = xr.open_dataset(data_dir() / "features" / "fwi_daily.nc", engine="scipy")
    years = ds["time"].dt.year.values
    keep = (
        fire_window_mask(ds["time"].values, (window[0], window[1])) & (years >= y0) & (years <= y1)
    )
    sub = ds.isel(time=np.flatnonzero(keep))
    lat = sub["lat"].values
    lon = sub["lon"].values
    res_lat = float(abs(lat[1] - lat[0]))
    res_lon = float(abs(lon[1] - lon[0]))
    src_transform = from_origin(lon.min() - res_lon / 2, lat.max() + res_lat / 2, res_lon, res_lat)
    out = np.full((len(CLIMATE), grid.height, grid.width), np.nan, dtype=np.float32)
    for i, var in enumerate(["FWI", "ISI", "DC"]):
        mean = sub[var].mean(dim="time", skipna=True).transpose("lat", "lon").values
        if lat[0] < lat[-1]:  # rows must run north -> south
            mean = mean[::-1]
        reproject(
            mean.astype(np.float32),
            out[i],
            src_transform=src_transform,
            src_crs="EPSG:4326",
            src_nodata=np.nan,
            dst_transform=grid.transform,
            dst_crs=grid.crs,
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
        )
    ds.close()
    return out


def static_stack_path() -> Path:
    """Cached static feature stack."""
    return data_dir() / "features" / "m03_static.tif"


def build_static_stack() -> Path:
    """Write ``m03_static.tif`` (float32, NaN nodata) on the AOI grid."""
    grid = aoi_grid()
    feats = data_dir() / "features"
    with rasterio.open(feats / "terrain_glo30.tif") as src:
        terrain = src.read().astype(np.float32)
        terrain[terrain == src.nodata] = np.nan
    with rasterio.open(feats / "access_osm.tif") as src:
        access = src.read().astype(np.float32)
    tc = hansen_on_grid("treecover2000").astype(np.float32)
    tc[tc == TC_NODATA] = np.nan
    stack = np.concatenate([terrain, tc[np.newaxis], access, fwi_climatology(grid)])
    dest = static_stack_path()
    profile = {
        "driver": "GTiff",
        "height": grid.height,
        "width": grid.width,
        "count": len(STATIC),
        "dtype": "float32",
        "crs": grid.crs,
        "transform": grid.transform,
        "nodata": np.nan,
        "compress": "deflate",
        "tiled": True,
        "blockxsize": 512,
        "blockysize": 512,
    }
    with rasterio.open(dest, "w", **profile) as dst:
        dst.write(stack)
        dst.descriptions = tuple(STATIC)
    log.info("wrote %s", dest)
    return dest


def load_static_stack() -> np.ndarray:
    """``(len(STATIC), h, w)`` static features (built on first use)."""
    path = static_stack_path()
    if not path.exists():
        build_static_stack()
    with rasterio.open(path) as src:
        if list(src.descriptions) != STATIC:
            msg = f"{path} bands {src.descriptions} != {STATIC}; delete it to rebuild"
            raise RuntimeError(msg)
        return src.read()


def pixel_index(lon: np.ndarray, lat: np.ndarray, grid: Grid) -> tuple[np.ndarray, np.ndarray]:
    """Row/col on ``grid`` of EPSG:4326 points (may fall outside the grid)."""
    to_utm = Transformer.from_crs("EPSG:4326", grid.crs, always_xy=True)
    x, y = to_utm.transform(lon, lat)
    cols, rows = ~grid.transform @ (np.asarray(x), np.asarray(y))
    return np.floor(rows).astype(int), np.floor(cols).astype(int)


def landsat_summer(region: ee.Geometry, year: int) -> ee.Image:
    """``ndvi_prev``/``ndmi_prev`` bands: median Landsat 5/7/8/9 summer composite of ``year``."""
    med = summer_median(region, year)
    return ee.Image.cat(
        med.normalizedDifference(["nir", "red"]).rename("ndvi_prev"),
        med.normalizedDifference(["nir", "swir1"]).rename("ndmi_prev"),
    )


def burned_image(years: list[int]) -> ee.Image:
    """Bands ``burned_<year>``: 1 where MCD64A1 mapped a burn in any month of the year."""
    gee_id = str(load_datasets()["modis_burned_area"]["gee_id"])
    col = ee.ImageCollection(gee_id).select("BurnDate")
    bands = [
        col.filterDate(f"{y}-01-01", f"{y + 1}-01-01").max().unmask(0).gt(0).rename(f"burned_{y}")
        for y in years
    ]
    return ee.Image.cat(bands).toFloat()


def year_image(region: ee.Geometry, year: int) -> ee.Image:
    """The year-varying feature bands for target ``year``."""
    return landsat_summer(region, year - 1).toFloat()
