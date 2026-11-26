"""Sentinel-2 L2A seasonal composites on Earth Engine (CLAUDE.md §7.1; phase 1c).

* Collection: ``COPERNICUS/S2_SR_HARMONIZED`` (surface reflectance, DN / 10000).
* Cloud mask: Cloud Score+ ``cs >= threshold`` (``mfis.yaml: preprocess``), linked per image.
* Snow mask: Scene Classification Layer class 11 (snow / ice).
* Composite: per-band median of clear observations within a season window; ``n_obs`` band
  counts the clear observations per pixel (used for low-confidence hatching, §9.4).
* Indices (docs/methods.md eq. 1.1-1.6): NDVI, NDMI, NBR, NDRE, EVI.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import ee

from pipelines.common.config import load_config, load_datasets

REFLECTANCE_BANDS = ["B2", "B3", "B4", "B5", "B8", "B8A", "B11", "B12"]
INDEX_BANDS = ["NDVI", "NDMI", "NBR", "NDRE", "EVI"]
SCL_SNOW = 11
DN_SCALE = 10000.0


@dataclass(frozen=True, slots=True)
class Season:
    """A named month-day window within a year (``mfis.yaml: preprocess.seasons``)."""

    name: str
    start_md: str
    end_md: str

    def dates(self, year: int) -> tuple[str, str]:
        """Inclusive start and exclusive end (end + 1 day) as ISO dates."""
        end = date.fromisoformat(f"{year}-{self.end_md}") + timedelta(days=1)
        return f"{year}-{self.start_md}", end.isoformat()


def seasons() -> dict[str, Season]:
    """Season windows from config."""
    cfg = load_config()["preprocess"]["seasons"]
    return {name: Season(name, str(win[0]), str(win[1])) for name, win in cfg.items()}


def clear_collection(region: ee.Geometry, start: str, end: str) -> ee.ImageCollection:
    """S2 images over ``region`` in [start, end) with cloud (CS+) and snow (SCL) masked."""
    datasets = load_datasets()
    cs_threshold = float(load_config()["preprocess"]["cloud_score_plus_threshold"])
    cs_band = str(load_config()["preprocess"]["cloud_score_plus_band"])
    s2 = (
        ee.ImageCollection(str(datasets["sentinel2_l2a"]["gee_id"]))
        .filterBounds(region)
        .filterDate(start, end)
    )
    cs = ee.ImageCollection(str(datasets["cloud_score_plus"]["gee_id"]))
    linked = s2.linkCollection(cs, [cs_band])

    def mask(img: ee.Image) -> ee.Image:
        clear = img.select(cs_band).gte(cs_threshold).And(img.select("SCL").neq(SCL_SNOW))
        refl = img.select(REFLECTANCE_BANDS).divide(DN_SCALE)
        return refl.updateMask(clear).copyProperties(img, ["system:time_start"])

    return linked.map(mask)


def add_indices(img: ee.Image) -> ee.Image:
    """Append NDVI, NDMI, NBR, NDRE (eq. 1.1-1.4) and EVI (eq. 1.5) to a reflectance image."""
    ndvi = img.normalizedDifference(["B8", "B4"]).rename("NDVI")
    ndmi = img.normalizedDifference(["B8", "B11"]).rename("NDMI")
    nbr = img.normalizedDifference(["B8A", "B12"]).rename("NBR")
    ndre = img.normalizedDifference(["B8A", "B5"]).rename("NDRE")
    evi = img.expression(
        "2.5 * (nir - red) / (nir + 6 * red - 7.5 * blue + 1)",
        {"nir": img.select("B8"), "red": img.select("B4"), "blue": img.select("B2")},
    ).rename("EVI")
    return img.addBands(ee.Image.cat(ndvi, ndmi, nbr, ndre, evi))


def seasonal_composite(region: ee.Geometry, year: int, season: Season) -> ee.Image:
    """Median composite of clear observations + indices + ``n_obs`` for one season."""
    start, end = season.dates(year)
    col = clear_collection(region, start, end)
    median = col.median()
    n_obs = col.select("B4").count().rename("n_obs").unmask(0)
    composite = add_indices(median).addBands(n_obs)
    return ee.Image(
        composite.set({"year": year, "season": season.name, "start": start, "end": end})
    )


def image_count(region: ee.Geometry, year: int, season: Season) -> int:
    """Number of S2 scenes intersecting ``region`` in the season window (before masking)."""
    start, end = season.dates(year)
    s2_id = str(load_datasets()["sentinel2_l2a"]["gee_id"])
    return int(
        ee.ImageCollection(s2_id).filterBounds(region).filterDate(start, end).size().getInfo()
    )
