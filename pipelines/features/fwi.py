"""Daily Canadian Fire Weather Index over the pilot (CLAUDE.md §7.4; phase 1e).

1. ERA5-Land local-noon inputs (``pipelines.gee.era5``) are extracted on the native 0.1° grid
   for the AOI bounding box (+``bbox_buffer_deg``) with ``getRegion`` in half-year chunks, each
   cached as CSV under ``data/reference/era5/``.
2. Relative humidity from temperature and dewpoint: ``xclim`` ``relative_humidity``
   (``sonntag90``); wind m/s -> km/h; precipitation as mm/d.
3. ``xclim.compute.fire.cffwis_indices`` with ``season_method="GFWED"`` (the fire season starts
   when the snow is gone, §7.4) -> DC, DMC, FFMC, ISI, BUI, FWI.

Output: ``data/features/fwi_daily.nc`` (time, lat, lon). Used by module 03 in phase 2.

Usage::

    python -m pipelines.features.fwi
"""

from __future__ import annotations

import csv
import logging
from datetime import date, timedelta
from pathlib import Path

import ee
import numpy as np
import pandas as pd
import xarray as xr
from xclim.compute import converters, fire

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.common.config import data_dir, load_config, reference_dir
from pipelines.gee.era5 import BANDS, daily_noon
from pipelines.gee.session import initialize

log = logging.getLogger("fwi")

GRID_CRS = "EPSG:4326"
GRID_TRANSFORM = [0.1, 0, -180.05, 0, -0.1, 90.05]  # ERA5-Land native grid (checked in GEE)
FWI_NAMES = ["DC", "DMC", "FFMC", "ISI", "BUI", "FWI"]


def half_years(first: date, last: date) -> list[tuple[date, int]]:
    """(start, n_days) chunks of at most half a year covering [first, last]."""
    out = []
    cur = first
    while cur <= last:
        mid = date(cur.year, 7, 1) if cur.month < 7 else date(cur.year + 1, 1, 1)
        end = min(mid, last + timedelta(days=1))
        out.append((cur, (end - cur).days))
        cur = end
    return out


def extract_chunk(region: ee.Geometry, start: date, n_days: int, cache: Path) -> Path:
    """getRegion of one chunk to CSV (cached; chunks fully in the past never change)."""
    path = cache / f"era5land_noon_{start.isoformat()}_{n_days}.csv"
    if path.exists():
        return path
    region_rows = (
        daily_noon(start, n_days)
        .getRegion(region, crs=GRID_CRS, crsTransform=GRID_TRANSFORM)
        .getInfo()
    )
    rows: list[list[object]] = list(region_rows or [])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)
    tmp.replace(path)
    log.info("ERA5-Land %s +%d d: %d rows", start, n_days, len(rows) - 1)
    return path


def to_dataset(paths: list[Path]) -> xr.Dataset:
    """Stack chunk CSVs into a (time, lat, lon) dataset of the input bands."""
    frames = [pd.read_csv(p) for p in paths]
    df = pd.concat(frames, ignore_index=True)
    df["time"] = pd.to_datetime(df["time"], unit="ms").dt.normalize()
    df["lat"] = df["latitude"].round(2)
    df["lon"] = df["longitude"].round(2)
    df = df.drop_duplicates(["time", "lat", "lon"]).set_index(["time", "lat", "lon"])
    return df[BANDS].to_xarray().sortby(["time", "lat", "lon"])


def compute_fwi(ds: xr.Dataset) -> xr.Dataset:
    """FWI system components from the noon inputs (xclim CFFWIS)."""
    tas = ds["tas_c"].assign_attrs(units="degC")
    tdps = ds["tdps_c"].assign_attrs(units="degC")
    hurs = converters.relative_humidity(tas=tas, tdps=tdps, method="sonntag90")
    wind = (ds["wind_ms"] * 3.6).assign_attrs(units="km/h")
    pr = ds["pr_mm"].clip(min=0).assign_attrs(units="mm/d")
    snd = ds["snd_m"].assign_attrs(units="m")
    lat = ds["lat"].broadcast_like(tas.isel(time=0)).assign_attrs(units="degrees_north")
    # xclim 1.0.1 forwards ``snd`` to the season logic only for LA08, so the GFWED
    # (snow-based) season mask is computed explicitly and passed in.
    season = fire.fire_season(tas=tas, snd=snd, method="GFWED")
    outs = fire.cffwis_indices(tas=tas, pr=pr, sfcWind=wind, hurs=hurs, lat=lat, season_mask=season)
    result = xr.Dataset(dict(zip(FWI_NAMES, outs, strict=True)))
    result["hurs"] = hurs
    result["season_mask"] = season
    for band in BANDS:
        result[band] = ds[band]
    result = result.transpose("time", "lat", "lon")
    result.attrs.update(
        {
            "title": "Daily Canadian FWI system at local noon (04:00 UTC), ERA5-Land 0.1°",
            "source": "ERA5-Land: Copernicus Climate Change Service (C3S)",
            "method": "xclim cffwis_indices + fire_season(method=GFWED) mask, RH sonntag90",
        }
    )
    return result


def main() -> None:
    """Extract inputs, compute FWI, write NetCDF."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    cfg = load_config()["fwi"]
    minx, miny, maxx, maxy = load_pilot_aoi().bounds
    pad = float(cfg["bbox_buffer_deg"])
    region = ee.Geometry.Rectangle([minx - pad, miny - pad, maxx + pad, maxy + pad])
    first = date.fromisoformat(str(cfg["first_date"]))
    last = date.fromisoformat(str(cfg["last_date"]))
    cache = reference_dir() / "era5"
    paths = [extract_chunk(region, s, n, cache) for s, n in half_years(first, last)]
    ds = to_dataset(paths)
    log.info("inputs: %s", dict(ds.sizes))
    out = compute_fwi(ds)
    dest = data_dir() / "features" / "fwi_daily.nc"
    dest.parent.mkdir(parents=True, exist_ok=True)
    out.to_netcdf(dest, engine="scipy")
    spring = out["FWI"].where(out["time.month"].isin([4, 5]))
    med = float(np.nanmedian(spring.values))
    p95 = float(np.nanpercentile(spring.values, 95))
    print(f"wrote {dest}: {dict(out.sizes)}; Apr-May FWI median {med:.1f}, p95 {p95:.1f}")


if __name__ == "__main__":
    main()
