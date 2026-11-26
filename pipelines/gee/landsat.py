"""Landsat 8 OLI Collection 2 Level-2 summer composites (CLAUDE.md §4.1, phase 1c gap filling).

Surface reflectance = DN * ``sr_scale`` + ``sr_offset`` (USGS C2 L2). Pixels flagged in
``QA_PIXEL`` bits ``qa_mask_bits`` (dilated cloud, cirrus, cloud, cloud shadow, snow) are masked.
The composite takes per-band medians of clear observations, then NDVI = (B5 - B4) / (B5 + B4),
mirroring the Sentinel-2 composite (median bands -> index, ``pipelines/gee/s2.py``).
"""

from __future__ import annotations

import ee

from pipelines.common.config import load_config
from pipelines.gee.s2 import Season


def _cfg() -> dict[str, object]:
    cfg: dict[str, object] = load_config()["landsat"]
    return cfg


def qa_mask(img: ee.Image, bits: list[int]) -> ee.Image:
    """True where none of the QA_PIXEL ``bits`` is set."""
    qa = img.select("QA_PIXEL")
    flags = sum(1 << b for b in bits)
    return qa.bitwiseAnd(flags).eq(0)


def clear_collection(region: ee.Geometry, start: str, end: str) -> ee.ImageCollection:
    """Landsat 8 red/NIR surface reflectance with clouds, shadows and snow masked."""
    cfg = _cfg()
    scale = float(str(cfg["sr_scale"]))
    offset = float(str(cfg["sr_offset"]))
    bits = [int(b) for b in cfg["qa_mask_bits"]]  # type: ignore[attr-defined]

    def prep(img: ee.Image) -> ee.Image:
        sr = img.select(["SR_B4", "SR_B5"], ["red", "nir"]).multiply(scale).add(offset)
        return sr.updateMask(qa_mask(img, bits)).copyProperties(img, ["system:time_start"])

    return (
        ee.ImageCollection(str(cfg["collection"]))
        .filterBounds(region)
        .filterDate(start, end)
        .map(prep)
    )


def summer_ndvi(region: ee.Geometry, year: int, season: Season) -> ee.Image:
    """Median red/NIR composite -> NDVI, plus ``n_obs`` clear observations."""
    start, end = season.dates(year)
    col = clear_collection(region, start, end)
    median = col.median()
    ndvi = median.normalizedDifference(["nir", "red"]).rename("NDVI")
    n_obs = col.select("red").count().rename("n_obs").unmask(0)
    return ee.Image(ndvi.addBands(n_obs).set({"year": year, "sensor": "OLI"}))
