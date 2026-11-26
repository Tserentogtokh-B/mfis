"""LandTrendr on annual Landsat summer NBR composites (CLAUDE.md §7.3, docs/methods.md 2.1).

* Series: one median summer composite per year (``pipelines.gee.landsat_c2``), band
  ``nbr_inv`` = round(-1000 * NBR) so disturbance is a positive change (LT-GEE convention).
* Segmentation: ``ee.Algorithms.TemporalSegmentation.LandTrendr`` with the parameters of
  ``m02_change.landtrendr`` (§7.3).
* Greatest disturbance: among fitted segments, the one with the largest positive change of
  ``nbr_inv``; ``yod`` = first year after the start vertex, ``mag`` = change (NBR x 1000),
  ``dur`` = years, ``preval`` = NBR x 1000 before the disturbance. Masked when ``mag`` is below
  ``min_magnitude`` (NBR x 1000).
"""

from __future__ import annotations

import ee

from pipelines.common.config import load_config
from pipelines.gee.landsat_c2 import nbr, summer_median

DISTURBANCE_BANDS = ["yod", "mag", "dur", "preval"]


def nbr_series(region: ee.Geometry, years: range) -> ee.ImageCollection:
    """Annual ``nbr_inv`` images with ``system:time_start`` on 1 August of each year."""
    images = []
    for year in years:
        img = nbr(summer_median(region, year)).multiply(-1000).round().toShort().rename("nbr_inv")
        images.append(img.set("system:time_start", ee.Date.fromYMD(year, 8, 1).millis()))
    return ee.ImageCollection(images)


def landtrendr(region: ee.Geometry, years: range) -> ee.Image:
    """LandTrendr output array band ``LandTrendr`` (rows: year, source, fitted, is_vertex)."""
    params = dict(load_config()["m02_change"]["landtrendr"])
    return ee.Algorithms.TemporalSegmentation.LandTrendr(
        timeSeries=nbr_series(region, years), **params
    ).select("LandTrendr")


def greatest_disturbance(lt: ee.Image, min_magnitude: float) -> ee.Image:
    """``yod``, ``mag``, ``dur``, ``preval`` of the largest disturbance segment (module doc)."""
    vertex_mask = lt.arraySlice(0, 3, 4)
    vertices = lt.arrayMask(vertex_mask)
    left = vertices.arraySlice(1, 0, -1)
    right = vertices.arraySlice(1, 1, None)
    start_year = left.arraySlice(0, 0, 1)
    start_val = left.arraySlice(0, 2, 3)
    end_year = right.arraySlice(0, 0, 1)
    end_val = right.arraySlice(0, 2, 3)
    seg = ee.Image.cat(
        [start_year.add(1), end_val.subtract(start_val), end_year.subtract(start_year), start_val]
    ).toArray(0)
    order = seg.arraySlice(0, 1, 2).multiply(-1)  # descending magnitude
    biggest = seg.arraySort(order).arraySlice(1, 0, 1)
    out = ee.Image.cat(
        [
            biggest.arraySlice(0, i, i + 1).arrayProject([1]).arrayFlatten([[name]])
            for i, name in enumerate(DISTURBANCE_BANDS)
        ]
    )
    out = out.addBands(out.select("preval").multiply(-1), overwrite=True)  # back to NBR x 1000
    return out.updateMask(out.select("mag").gte(min_magnitude)).toFloat()
