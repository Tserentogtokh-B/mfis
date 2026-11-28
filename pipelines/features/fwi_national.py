"""National daily Fire Weather Index and danger classes (CLAUDE.md §7.4; user decision 2026-11-28).

1. Inputs: ERA5-Land local-noon values (``pipelines.gee.era5.daily_noon``: 04:00 UTC = 12:00
   UTC+8) on the native 0.1° grid over Mongolia, downloaded month by month with
   ``ee.data.computePixels`` (chunks cached; only the current month is fetched again).
2. ``pipelines.features.fwi.compute_fwi`` (xclim CFFWIS, GFWED snow-based season) per calendar
   year from 1 January, so the season start follows the snow melt.
3. Classes — EFFIS/GWIS fire danger classes (JRC, read 2026-11-28; ``fwi_national.classes``):
   low < 11.2, moderate 11.2-21.3, high 21.3-38.0, very high 38.0-50.0, extreme 50.0-70.0,
   very extreme > 70; the last two are merged so the scale has 5 classes (§7.4 5 x 5 matrix).
4. Daily danger in the pilot (where the module 03 susceptibility map exists):
   ``D = ceil((S + F) / 2)`` with S, F in 1..5 — monotone in both, symmetric, D = 5 only when
   both are 5 and D = 1 only when both are 1 (docs/methods.md 3d).

Outputs (``data/cog/national/``): ``fwi_<year>.tif`` (one band per day, FWI x 10 as int16,
-32768 outside the fire season or without data; band descriptions are ISO dates) and
``fwi_latest.tif`` (band 1 FWI x 10, band 2 class 0-5 of the newest day with any in-season
cell). Pilot: ``m03/fire_danger_latest.tif``.

Usage::

    python -m pipelines.features.fwi_national            # current year (+ missing years)
    python -m pipelines.features.fwi_national --year 2025
"""

from __future__ import annotations

import argparse
import calendar
import json
import logging
import math
from datetime import UTC, date, datetime, timedelta
from typing import Any

import ee
import numpy as np
import rasterio
import xarray as xr
from rasterio.transform import Affine

from pipelines.common.config import data_dir, load_config
from pipelines.common.grid import Grid
from pipelines.features.fwi import compute_fwi
from pipelines.gee.download import download
from pipelines.gee.era5 import BANDS, daily_noon, hourly_id
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog

log = logging.getLogger("fwi_national")

RES = 0.1
ERA5_X0 = -180.05  # ERA5-Land native grid edges (pipelines.features.fwi.GRID_TRANSFORM)
ERA5_Y0 = 90.05
FETCH_NODATA = -9999.0
I16_NODATA = -32768


def _cfg() -> dict[str, Any]:
    cfg: dict[str, Any] = load_config()["fwi_national"]
    return cfg


def national_grid() -> Grid:
    """ERA5-Land 0.1° cells covering Mongolia's bounding box (+``bbox_buffer_deg``)."""
    from pipelines.ingest.firms import national_bbox

    minx, miny, maxx, maxy = national_bbox()
    pad = float(_cfg()["bbox_buffer_deg"])
    col0 = math.floor((minx - pad - ERA5_X0) / RES)
    col1 = math.ceil((maxx + pad - ERA5_X0) / RES)
    row0 = math.floor((ERA5_Y0 - (maxy + pad)) / RES)
    row1 = math.ceil((ERA5_Y0 - (miny - pad)) / RES)
    transform = Affine(RES, 0.0, ERA5_X0 + col0 * RES, 0.0, -RES, ERA5_Y0 - row0 * RES)
    return Grid("EPSG:4326", transform, col1 - col0, row1 - row0)


def classes(fwi: np.ndarray) -> np.ndarray:
    """Danger class 1-5 from FWI (EFFIS/GWIS bounds, top two merged); 0 where FWI is NaN."""
    bounds = [float(b) for b in _cfg()["classes"]["bounds"]]
    out = (np.digitize(np.nan_to_num(fwi, nan=-1.0), bounds) + 1).astype(np.int16)
    out[~np.isfinite(fwi)] = 0
    return out


def danger(susceptibility: np.ndarray, fwi_class: np.ndarray) -> np.ndarray:
    """Daily danger ``ceil((S + F) / 2)`` (both 1-5); 0 where either input is missing."""
    s = susceptibility.astype(np.int16)
    f = fwi_class.astype(np.int16)
    out = ((s + f + 1) // 2).astype(np.int16)
    out[(s < 1) | (s > 5) | (f < 1) | (f > 5)] = 0
    return out


def latest_era5_day() -> date:
    """Newest day whose 24 hours ending at local noon are all in ERA5-Land (GEE).

    The newest hours of the collection can arrive incomplete, so candidate days are checked
    back from the newest hour until one has all 24 hourly images.
    """
    today = datetime.now(UTC).date()
    col = ee.ImageCollection(hourly_id()).filterDate(
        (today - timedelta(days=30)).isoformat(), (today + timedelta(days=1)).isoformat()
    )
    last_ms = int(col.aggregate_max("system:time_start").getInfo())
    last = datetime.fromtimestamp(last_ms / 1000, tz=UTC)
    noon = int(str(load_config()["m03_risk"]["local_noon_utc"]).split(":")[0])
    day = last.date() if last.hour >= noon else last.date() - timedelta(days=1)
    for _ in range(10):
        end = datetime(day.year, day.month, day.day, noon, tzinfo=UTC)
        window = col.filterDate(
            (end - timedelta(hours=23)).isoformat(), (end + timedelta(hours=1)).isoformat()
        )
        if int(window.size().getInfo()) == 24:
            return day
        day -= timedelta(days=1)
    msg = "no complete ERA5-Land day in the last 10 days"
    raise RuntimeError(msg)


def month_inputs(grid: Grid, first: date, n_days: int) -> xr.Dataset:
    """ERA5-Land noon inputs for ``n_days`` from ``first`` as (time, lat, lon)."""
    image = daily_noon(first, n_days).toBands()
    names = [f"{i}_{b}" for i in range(n_days) for b in BANDS]
    arr = download(
        image.rename(names), grid, names, dtype="float32", nodata=FETCH_NODATA, chunk_px=512
    )
    arr = np.where(arr == FETCH_NODATA, np.nan, arr).reshape(n_days, len(BANDS), *arr.shape[1:])
    t = grid.transform
    lats = np.round(t.f + t.e * (np.arange(grid.height) + 0.5), 2)
    lons = np.round(t.c + t.a * (np.arange(grid.width) + 0.5), 2)
    times = np.array([np.datetime64(first + timedelta(days=i)) for i in range(n_days)])
    return xr.Dataset(
        {b: (("time", "lat", "lon"), arr[:, k]) for k, b in enumerate(BANDS)},
        coords={"time": times, "lat": lats, "lon": lons},
    ).sortby("lat")


def year_fwi(year: int, last: date) -> xr.Dataset:
    """FWI system for 1 January .. min(31 December, ``last``) of ``year``."""
    grid = national_grid()
    end = min(date(year, 12, 31), last)
    parts = []
    for month in range(1, 13):
        start = date(year, month, 1)
        if start > end:
            break
        n = min(calendar.monthrange(year, month)[1], (end - start).days + 1)
        log.info("ERA5-Land %s +%d d", start, n)
        parts.append(month_inputs(grid, start, n))
    ds = xr.concat(parts, dim="time")
    land = ds["tas_c"].notnull().any("time")
    return compute_fwi(ds).where(land)


def write_year(year: int, out: xr.Dataset) -> LayerRecord:
    """``fwi_<year>.tif``: one int16 band per day (FWI x 10; -1 out of season)."""
    fwi = out["FWI"].sortby("lat", ascending=False).transpose("time", "lat", "lon").values
    season = out["season_mask"].sortby("lat", ascending=False).transpose("time", "lat", "lon")
    arr = np.full(fwi.shape, I16_NODATA, dtype=np.int16)
    # Out-of-season cells are nodata too, so zonal means and series cover in-season days only.
    in_season = season.values.astype(bool) & np.isfinite(fwi)
    arr[in_season] = np.round(np.clip(fwi[in_season], 0, 3000) * 10).astype(np.int16)
    dates = [str(np.datetime_as_string(t, unit="D")) for t in out["time"].values]
    grid = national_grid()
    rel = f"national/fwi_{year}.tif"
    dest = write_cog(
        arr,
        grid.transform,
        grid.crs,
        cog_dir() / rel,
        nodata=I16_NODATA,
        band_names=dates,
        tags={"variable": "FWI x 10", "nodata": "no data or outside the fire season"},
    )
    return LayerRecord(
        module="m03",
        slug="fwi-daily",
        title_mn=f"Түймрийн цаг агаарын индекс (FWI), {year} — өдөр бүр",
        title_en=f"Fire Weather Index (FWI), {year} — daily",
        unit="FWI",
        cog_path=f"/data/cog/{rel}",
        dataset_version="ERA5-Land hourly (GEE) noon 04:00 UTC; xclim CFFWIS, GFWED season",
        source_attribution="ERA5-Land: Copernicus Climate Change Service (C3S)",
        license="Copernicus C3S licence",
        palette="fwi",
        legend_json={
            "type": "series",
            "scale_factor": 0.1,
            "dates": dates,
            "class_bounds": [float(b) for b in _cfg()["classes"]["bounds"]],
            "temporal": "yearly",
        },
        year=year,
        date_start=dates[0],
        date_end=dates[-1],
        sha256=sha256_file(dest),
        extent="national",
    )


def write_latest(out: xr.Dataset) -> tuple[LayerRecord, dict[str, Any]]:
    """``fwi_latest.tif`` from the newest day with in-season cells (or the newest day)."""
    fwi = out["FWI"].sortby("lat", ascending=False).transpose("time", "lat", "lon").values
    land = out["tas_c"].notnull().any("time").values.sum()
    share = np.isfinite(fwi).reshape(fwi.shape[0], -1).sum(axis=1) / max(int(land), 1)
    # The map shows the newest day on which at least ``map_min_season_share`` of the land is
    # in the fire season (a few late cells alone make an empty map); the cards use each
    # AOI's own last in-season value from the daily series.
    in_season = share >= float(_cfg()["map_min_season_share"])
    idx = int(np.flatnonzero(in_season)[-1]) if in_season.any() else fwi.shape[0] - 1
    day = str(np.datetime_as_string(out["time"].values[idx], unit="D"))
    newest = str(np.datetime_as_string(out["time"].values[-1], unit="D"))
    values = fwi[idx]
    cls = classes(values)
    band1 = np.where(np.isfinite(values), np.round(values * 10), I16_NODATA).astype(np.int16)
    grid = national_grid()
    dest = write_cog(
        np.stack([band1, cls]),
        grid.transform,
        grid.crs,
        cog_dir() / "national" / "fwi_latest.tif",
        nodata=I16_NODATA,
        band_names=["fwi_x10", "danger_class"],
        tags={"date": day, "newest_era5_day": newest},
    )
    shares = {str(c): round(float(np.mean(cls[cls > 0] == c)), 4) for c in range(1, 6)}
    state = {
        "latest_in_season_day": day if in_season.any() else None,
        "newest_era5_day": newest,
        "in_season_cells": int(np.isfinite(values).sum()),
        "class_share": shares if (cls > 0).any() else {},
    }
    record = LayerRecord(
        module="m03",
        slug="fwi-latest",
        title_mn=f"Түймрийн аюулын анги (FWI), {day}",
        title_en=f"Fire danger class (FWI), {day}",
        unit="class",
        cog_path="/data/cog/national/fwi_latest.tif",
        dataset_version="ERA5-Land noon; xclim CFFWIS; EFFIS/GWIS classes (top two merged)",
        source_attribution="ERA5-Land: Copernicus Climate Change Service (C3S)",
        license="Copernicus C3S licence",
        palette="fwi_classes",
        legend_json={
            "type": "classes",
            "bidx": 2,
            "values": [1, 2, 3, 4, 5],
            "date": day,
            "newest_era5_day": newest,
            "class_bounds": [float(b) for b in _cfg()["classes"]["bounds"]],
            "class_source": str(_cfg()["classes"]["source"]),
            "temporal": "static",
            **state,
        },
        date_start=day,
        date_end=day,
        sha256=sha256_file(dest),
        extent="national",
    )
    return record, state


def pilot_danger() -> LayerRecord | None:
    """Daily danger on the pilot grid from the susceptibility map and the latest FWI class."""
    from rasterio.warp import Resampling, reproject

    sus_path = cog_dir() / "m03" / "fire_susceptibility_2026.tif"
    latest = cog_dir() / "national" / "fwi_latest.tif"
    if not sus_path.exists() or not latest.exists():
        return None
    with rasterio.open(sus_path) as sus_src, rasterio.open(latest) as fwi_src:
        sus = sus_src.read(1)
        fwi_cls = np.zeros(sus.shape, dtype=np.int16)
        reproject(
            fwi_src.read(2),
            fwi_cls,
            src_transform=fwi_src.transform,
            src_crs=fwi_src.crs,
            src_nodata=I16_NODATA,
            dst_transform=sus_src.transform,
            dst_crs=sus_src.crs,
            dst_nodata=0,
            resampling=Resampling.nearest,
        )
        day = fwi_src.tags().get("date", "")
        transform, crs, sus_nodata = sus_src.transform, sus_src.crs.to_string(), sus_src.nodata
    out = danger(sus, fwi_cls)
    out[sus == sus_nodata] = 0
    dest = write_cog(
        out.astype(np.uint8),
        transform,
        crs,
        cog_dir() / "m03" / "fire_danger_latest.tif",
        nodata=0,
        band_names=["danger_class"],
        tags={"date": day, "rule": "ceil((S + F) / 2)"},
    )
    return LayerRecord(
        module="m03",
        slug="fire-danger-daily",
        title_mn=f"Өдрийн түймрийн аюул (мэдрэмтгий байдал × FWI), {day}",
        title_en=f"Daily fire danger (susceptibility x FWI), {day}",
        unit="class",
        cog_path="/data/cog/m03/fire_danger_latest.tif",
        dataset_version="m03_xgb_susceptibility v3 classes x EFFIS/GWIS FWI classes",
        source_attribution="ERA5-Land: Copernicus Climate Change Service (C3S); NASA FIRMS",
        license="Copernicus C3S licence",
        palette="risk",
        legend_json={
            "type": "classes",
            "bidx": 1,
            "values": [1, 2, 3, 4, 5],
            "date": day,
            "rule": "ceil((S + F) / 2)",
            "temporal": "static",
        },
        date_start=day,
        date_end=day,
        sha256=sha256_file(dest),
    )


def update(years: list[int] | None = None) -> dict[str, Any]:
    """Recompute the given years (default: the current one and any missing earlier year)."""
    initialize()
    last = latest_era5_day()
    first_year = int(_cfg()["first_year"])
    if years is None:
        years = [
            y
            for y in range(first_year, last.year + 1)
            if y == last.year or not (cog_dir() / "national" / f"fwi_{y}.tif").exists()
        ]
    records = []
    newest: xr.Dataset | None = None
    for year in years:
        out = year_fwi(year, last)
        records.append(write_year(year, out))
        if year == last.year:
            newest = out
    state: dict[str, Any] = {"years": years, "newest_era5_day": last.isoformat()}
    if newest is not None:
        rec, latest_state = write_latest(newest)
        records.append(rec)
        state.update(latest_state)
        danger_rec = pilot_danger()
        if danger_rec is not None:
            records.append(danger_rec)
    update_manifest(records)
    status = data_dir() / "live" / "fwi_state.json"
    status.parent.mkdir(parents=True, exist_ok=True)
    status.write_text(json.dumps(state, indent=1), encoding="utf-8")
    return state


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="National daily FWI")
    parser.add_argument("--year", type=int, action="append")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    print(json.dumps(update(args.year), indent=1))


if __name__ == "__main__":
    main()
