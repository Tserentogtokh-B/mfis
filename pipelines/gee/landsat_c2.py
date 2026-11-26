"""Landsat 5/7/8/9 Collection 2 Level-2 multi-sensor summer composites (CLAUDE.md §4.1).

Every sensor is mapped to common band names (``red``, ``nir``, ``swir1``, ``swir2``), scaled
to surface reflectance (``landsat.sr_scale`` / ``sr_offset``) and masked with ``QA_PIXEL``
bits ``landsat.qa_mask_bits``; the composite is the per-band median of clear observations in
the summer window of ``preprocess.seasons``. Sensors are not cross-calibrated (TM/ETM+ vs OLI
differences in NBR/NDVI are small relative to fire and harvest signals; docs/methods.md).
"""

from __future__ import annotations

import ee

from pipelines.common.config import load_config, load_datasets
from pipelines.gee.landsat import qa_mask
from pipelines.gee.s2 import seasons

SENSOR_BANDS = {  # Collection 2 L2 surface reflectance band per common name
    "LANDSAT/LT05/C02/T1_L2": {"red": "SR_B3", "nir": "SR_B4", "swir1": "SR_B5", "swir2": "SR_B7"},
    "LANDSAT/LE07/C02/T1_L2": {"red": "SR_B3", "nir": "SR_B4", "swir1": "SR_B5", "swir2": "SR_B7"},
    "LANDSAT/LC08/C02/T1_L2": {"red": "SR_B4", "nir": "SR_B5", "swir1": "SR_B6", "swir2": "SR_B7"},
    "LANDSAT/LC09/C02/T1_L2": {"red": "SR_B4", "nir": "SR_B5", "swir1": "SR_B6", "swir2": "SR_B7"},
}
COMMON = ("red", "nir", "swir1", "swir2")


def clear_summer(region: ee.Geometry, year: int) -> ee.ImageCollection:
    """All clear Landsat 5/7/8/9 observations of the summer window of ``year``."""
    lcfg = load_config()["landsat"]
    scale = float(lcfg["sr_scale"])
    offset = float(lcfg["sr_offset"])
    bits = [int(b) for b in lcfg["qa_mask_bits"]]
    start, end = seasons()["summer"].dates(year)
    merged: ee.ImageCollection | None = None
    for col_id in load_datasets()["landsat_c2_l2"]["gee_id"]:
        names = SENSOR_BANDS[str(col_id)]
        source = [names[c] for c in COMMON]

        def prep(img: ee.Image, source: list[str] = source) -> ee.Image:
            sr = img.select(source, list(COMMON)).multiply(scale).add(offset)
            return sr.updateMask(qa_mask(img, bits))

        col = ee.ImageCollection(str(col_id)).filterBounds(region).filterDate(start, end).map(prep)
        merged = col if merged is None else merged.merge(col)
    return ee.ImageCollection(merged)


def summer_median(region: ee.Geometry, year: int) -> ee.Image:
    """Per-band median of :func:`clear_summer` (bands ``red``, ``nir``, ``swir1``, ``swir2``)."""
    return clear_summer(region, year).median()


def nbr(img: ee.Image) -> ee.Image:
    """Normalized Burn Ratio (NIR - SWIR2) / (NIR + SWIR2) (docs/methods.md 0.3)."""
    return img.normalizedDifference(["nir", "swir2"]).rename("NBR")
