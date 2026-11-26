"""ERA5-Land daily fire-weather inputs at local noon (CLAUDE.md §7.4; phase 1e).

For each day ``d`` (``ECMWF/ERA5_LAND/HOURLY``, native 0.1° grid):

* instantaneous at ``d`` + ``local_noon_utc`` (04:00 UTC = 12:00 UTC+8): 2 m temperature and
  dewpoint (°C), 10 m wind speed ``hypot(u, v)`` (m/s), snow depth (m);
* precipitation: sum of ``total_precipitation_hourly`` over the 24 hours ending at local noon
  (hour-ending accumulations stamped noon-23 h .. noon), in mm.
"""

from __future__ import annotations

from datetime import date

import ee

from pipelines.common.config import load_config, load_datasets

KELVIN = 273.15
BANDS = ["tas_c", "tdps_c", "wind_ms", "snd_m", "pr_mm"]


def hourly_id() -> str:
    """GEE id of the hourly ERA5-Land collection from datasets.yaml."""
    ids = load_datasets()["era5_land"]["gee_id"]
    return str(next(i for i in ids if i.endswith("HOURLY")))


def noon_hour_utc() -> int:
    """Hour (UTC) of local solar noon for the pilot (``mfis.yaml: m03_risk.local_noon_utc``)."""
    return int(str(load_config()["m03_risk"]["local_noon_utc"]).split(":")[0])


def daily_noon(start: date, n_days: int) -> ee.ImageCollection:
    """One image per day with ``BANDS``, timestamped at 00:00 UTC of the day."""
    hourly = ee.ImageCollection(hourly_id())
    origin = ee.Date(start.isoformat())
    hour = noon_hour_utc()

    def one_day(i: ee.Number) -> ee.Image:
        day = origin.advance(i, "day")
        noon = day.advance(hour, "hour")
        inst = ee.Image(hourly.filterDate(noon, noon.advance(1, "hour")).first())
        tas = inst.select("temperature_2m").subtract(KELVIN).rename("tas_c")
        tdps = inst.select("dewpoint_temperature_2m").subtract(KELVIN).rename("tdps_c")
        wind = (
            inst.select("u_component_of_wind_10m")
            .hypot(inst.select("v_component_of_wind_10m"))
            .rename("wind_ms")
        )
        snd = inst.select("snow_depth").rename("snd_m")
        pr = (
            hourly.filterDate(noon.advance(-23, "hour"), noon.advance(1, "hour"))
            .select("total_precipitation_hourly")
            .sum()
            .multiply(1000)
            .rename("pr_mm")
        )
        return ee.Image.cat(tas, tdps, wind, snd, pr).set("system:time_start", day.millis())

    return ee.ImageCollection(ee.List.sequence(0, n_days - 1).map(one_day))
