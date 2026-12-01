"""Sentinel-2 image chips for visual interpretation on the labelling page (§5.4, §8).

Interpreters of a national sample cannot use the pilot's true-colour COG, so every sample gets
small PNG chips computed once in Earth Engine and cached on disk (§11: never recompute):

* ``summer`` — true colour (B4, B3, B2) of the clear-sky median, 16 Jun - 31 Aug;
* ``autumn`` — true colour, 1 Sep - 10 Oct: larch turns yellow, pine and cedar stay dark;
* ``pre`` / ``post`` — SWIR false colour (B12, B8A, B4) before and after a fire: burnt ground
  is dark red, live vegetation green (the colour combination MTBS analysts use).

Each chip is ``chips.size_px`` pixels at ``chips.scale_m`` in the sample's UTM zone, centred on
the point, so the labelling page can draw the 30 m footprint exactly in the middle.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import ee

from pipelines.common.config import load_config
from pipelines.gee.s2 import clear_collection, seasons

log = logging.getLogger(__name__)

TRUE_COLOUR = ("B4", "B3", "B2")
SWIR_COLOUR = ("B12", "B8A", "B4")
MAX_RETRIES = 4


@dataclass(frozen=True, slots=True)
class Chip:
    """One chip to compute: where, which dates, which bands, and the output file."""

    path: Path
    lon: float
    lat: float
    start: str
    end: str
    bands: tuple[str, str, str]
    stretch_max: float
    size_km: float | None = None


def utm_epsg(lon: float, lat: float) -> str:
    """EPSG code of the UTM zone containing the point (Mongolia: 32645-32650)."""
    zone = int((lon + 180) // 6) + 1
    return f"EPSG:{32600 + zone if lat >= 0 else 32700 + zone}"


def chip_grid(lon: float, lat: float, size_px: int, scale_m: float) -> dict[str, Any]:
    """computePixels grid of ``size_px`` cells of ``scale_m`` centred on the point."""
    from pyproj import Transformer

    crs = utm_epsg(lon, lat)
    x, y = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(lon, lat)
    half = size_px * scale_m / 2
    return {
        "dimensions": {"width": size_px, "height": size_px},
        "affineTransform": {
            "scaleX": scale_m,
            "shearX": 0,
            "translateX": x - half,
            "shearY": 0,
            "scaleY": -scale_m,
            "translateY": y + half,
        },
        "crsCode": crs,
    }


def _image(chip: Chip, region: ee.Geometry) -> ee.Image:
    composite = clear_collection(region, chip.start, chip.end).median()
    return composite.select(list(chip.bands)).visualize(min=0, max=chip.stretch_max)


def fetch_chip(chip: Chip) -> Path:
    """Compute and cache one chip (skipped when the PNG exists)."""
    if chip.path.exists() and chip.path.stat().st_size > 0:
        return chip.path
    cfg = load_config()["chips"]
    size_px = int(cfg["size_px"])
    scale = (
        float(cfg["scale_m"])
        if chip.size_km is None
        else max(float(cfg["scale_m"]), chip.size_km * 1000 / size_px)
    )
    grid = chip_grid(chip.lon, chip.lat, size_px, scale)
    region = ee.Geometry.Point([chip.lon, chip.lat]).buffer(size_px * scale).bounds()
    body = {"expression": _image(chip, region), "fileFormat": "PNG", "grid": grid}
    for attempt in range(MAX_RETRIES):
        try:
            data = ee.data.computePixels(body)
            break
        except ee.EEException as exc:
            if attempt == MAX_RETRIES - 1:
                raise
            wait = 2.0 ** (attempt + 1)
            log.warning("chip %s failed (%s); retry in %.0fs", chip.path.name, str(exc)[:80], wait)
            time.sleep(wait)
    chip.path.parent.mkdir(parents=True, exist_ok=True)
    tmp = chip.path.with_suffix(".tmp")
    tmp.write_bytes(data)
    tmp.replace(chip.path)
    return chip.path


def fetch_all(chips: Iterable[Chip]) -> int:
    """Fetch every missing chip in parallel; returns how many were computed."""
    todo = [c for c in chips if not (c.path.exists() and c.path.stat().st_size > 0)]
    log.info("chips to compute: %d", len(todo))
    workers = int(load_config()["chips"]["workers"])
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i, _ in enumerate(pool.map(fetch_chip, todo), start=1):
            if i % 50 == 0:
                log.info("chips %d/%d", i, len(todo))
    return len(todo)


def season_chips(root: Path, sample_id: str, lon: float, lat: float, year: int) -> list[Chip]:
    """Summer and autumn true-colour chips of one reference point."""
    stretch = float(load_config()["chips"]["stretch_max"])
    windows = seasons()
    return [
        Chip(
            root / f"{sample_id}_{name}.png",
            lon,
            lat,
            *windows[name].dates(year),
            TRUE_COLOUR,
            stretch,
        )
        for name in ("summer", "autumn")
    ]
