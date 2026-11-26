"""Sentinel-2 data availability over the pilot AOI per year and season (phase 1c diagnostic).

Reports scenes intersecting the AOI and the AOI-median clear-observation count (``n_obs``)
after the Cloud Score+ and snow masks. Results go to ``data/reference/s2_availability.csv``.

Usage::

    python -m pipelines.gee.s2_availability
"""

from __future__ import annotations

import csv

import ee
from shapely.geometry import mapping

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.common.config import load_config, reference_dir
from pipelines.gee.s2 import clear_collection, image_count, seasons
from pipelines.gee.session import initialize

REDUCE_SCALE_M = 300  # coarse scale: availability statistics only


def aoi_geometry() -> ee.Geometry:
    """Pilot AOI as an EE geometry."""
    return ee.Geometry(mapping(load_pilot_aoi().simplify(0.002)))


def main() -> None:
    """Print and save the availability table."""
    initialize()
    region = aoi_geometry()
    y0, y1 = load_config()["preprocess"]["years"]
    rows = []
    for year in range(int(y0), int(y1) + 1):
        for season in seasons().values():
            start, end = season.dates(year)
            n_obs = clear_collection(region, start, end).select("B4").count().unmask(0)
            stats = n_obs.reduceRegion(
                reducer=ee.Reducer.median().combine(ee.Reducer.min(), sharedInputs=True),
                geometry=region,
                scale=REDUCE_SCALE_M,
                maxPixels=1e9,
            ).getInfo()
            row = {
                "year": year,
                "season": season.name,
                "scenes": image_count(region, year, season),
                "n_obs_median": stats.get("B4_median"),
                "n_obs_min": stats.get("B4_min"),
            }
            rows.append(row)
            print(
                f"{year} {season.name:7s} scenes={row['scenes']:4d} "
                f"n_obs median={row['n_obs_median']} min={row['n_obs_min']}"
            )
    out = reference_dir() / "s2_availability.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
