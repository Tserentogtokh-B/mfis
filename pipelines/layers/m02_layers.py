"""Module 02 change layers: LandTrendr disturbance and dNBR burn severity (CLAUDE.md §7.3).

``disturbance`` — greatest LandTrendr disturbance (``pipelines.gee.landtrendr``) on forest
(Hansen treecover2000 >= ``m03_risk.forest_treecover_min``), compared with Hansen v1.13
``lossyear``. COG ``m02/landtrendr_disturbance.tif`` (int16, nodata -32768):

1. ``yod`` year of disturbance; 2. ``mag`` NBR x 1000; 3. ``dur`` years;
4. ``change_type``: 1 Hansen loss only, 2 both with years within ``year_agreement``,
   3 both with years further apart, 4 LandTrendr only = degradation / partial loss (§7.3).

``severity`` — for each fire year (MCD64A1 burned forest >= ``min_burned_ha`` or VIIRS forest
cells >= ``min_viirs_cells``): dNBR = NBR(summer y-1) - NBR(summer y) inside the fire evidence
(MCD64A1 burned in y or within ``viirs_buffer_m`` of a VIIRS detection of y) on forest, in
Key & Benson (2006) classes 0-4. COG ``m02/dnbr_severity_<y>.tif`` (int16): class, dNBR x 1000,
RBR x 1000. RBR = dNBR / (NBR_pre + 1.001) (Parks et al. 2014) agrees slightly better with
field CBI than dNBR (mean R^2 0.786 vs 0.761 over 18 fires); it is published as a continuous
band, and its class thresholds wait for CBI field plots (none yet in Mongolia's pilot).

Pixel counts are reported as shares only; areas need the reference sample (§7.8).

Usage::

    python -m pipelines.layers.m02_layers disturbance
    python -m pipelines.layers.m02_layers severity
"""

from __future__ import annotations

import argparse
import json
import logging
from typing import Any

import numpy as np
import pandas as pd
from scipy.ndimage import distance_transform_edt

from pipelines.common.config import load_config, load_datasets, reference_dir
from pipelines.gee.download import download
from pipelines.gee.landsat_c2 import nbr, summer_median
from pipelines.gee.landtrendr import DISTURBANCE_BANDS, greatest_disturbance, landtrendr
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog
from pipelines.layers.s2_layers import aoi_mask
from pipelines.models.m03_features import (
    TC_NODATA,
    aoi_grid,
    burned_image,
    forest_frame,
    hansen_on_grid,
)
from pipelines.models.m03_samples import detection_pixels

log = logging.getLogger("m02_layers")

FETCH_NODATA = -9999.0
I16_NODATA = -32768
BURNED_YEARS = list(range(2001, 2026))  # same image as m03_samples -> cached chunks reused
CHANGE_TYPES = {1: "hansen_only", 2: "agree", 3: "year_differs", 4: "landtrendr_only"}


def _cfg() -> dict[str, Any]:
    cfg: dict[str, Any] = load_config()["m02_change"]
    return cfg


def landsat_attribution() -> str:
    """Landsat + Hansen attributions for module 02 layers."""
    ds = load_datasets()
    return "; ".join(str(ds[k]["attribution"]) for k in ("landsat_c2_l2", "hansen_gfc"))


def change_type(yod: np.ndarray, lossyear: np.ndarray, tolerance: int) -> np.ndarray:
    """Classes 0-4 of LandTrendr ``yod`` (0 = none) vs Hansen ``lossyear`` (1-25, 0 = none)."""
    lt = yod > 0
    loss = lossyear.astype(np.int32)
    hansen = (loss > 0) & (loss != TC_NODATA)
    out = np.zeros(yod.shape, dtype=np.int16)
    out[hansen & ~lt] = 1
    both = hansen & lt
    close = np.abs(yod.astype(np.int32) - (loss + 2000)) <= tolerance
    out[both & close] = 2
    out[both & ~close] = 3
    out[lt & ~hansen] = 4
    return out


def rbr(dnbr: np.ndarray, nbr_pre: np.ndarray) -> np.ndarray:
    """Relativized Burn Ratio, RBR = dNBR / (NBR_pre + 1.001) (Parks et al. 2014)."""
    return dnbr / (nbr_pre + 1.001)


def severity_classes(dnbr: np.ndarray, bounds: dict[str, float]) -> np.ndarray:
    """Key & Benson classes 0 (unburned) .. 4 (high) from dNBR (lower bounds in ``bounds``)."""
    edges = [bounds["low"], bounds["moderate_low"], bounds["moderate_high"], bounds["high"]]
    return np.digitize(dnbr, edges).astype(np.int16)


def build_disturbance() -> LayerRecord:
    """LandTrendr greatest-disturbance COG compared with Hansen."""
    cfg = _cfg()
    grid = aoi_grid()
    region = aoi_geometry()
    y0, y1 = (int(y) for y in cfg["lt_years"])
    image = greatest_disturbance(
        landtrendr(region, range(y0, y1 + 1)), float(cfg["min_magnitude"])
    ).clip(region)
    arr = download(
        image,
        grid,
        DISTURBANCE_BANDS,
        dtype="float32",
        nodata=FETCH_NODATA,
        chunk_px=256,
        workers=6,
    )
    inside = aoi_mask(grid.transform, grid.height, grid.width, grid.crs)
    tc = hansen_on_grid("treecover2000")
    loss = hansen_on_grid("lossyear")
    forest = forest_frame(tc, loss, 2000) & inside
    valid = forest & (arr[0] != FETCH_NODATA) & (arr[0] >= 2000) & (arr[0] <= y1)
    yod = np.where(valid, arr[0], 0).astype(np.int16)
    ctype = change_type(yod, np.where(forest, loss, 0), int(cfg["year_agreement"]))
    out = np.full((4, grid.height, grid.width), I16_NODATA, dtype=np.int16)
    out[0][valid] = yod[valid]
    out[1][valid] = np.round(arr[1][valid]).astype(np.int16)
    out[2][valid] = np.round(arr[2][valid]).astype(np.int16)
    changed = forest & (ctype > 0)
    out[3][changed] = ctype[changed]
    n_forest = int(forest.sum())
    counts = {name: int(np.sum(ctype[forest] == k)) for k, name in CHANGE_TYPES.items()}
    both = counts["agree"] + counts["year_differs"]
    stats = {
        "forest_pixels": n_forest,
        "change_share_of_forest": {k: round(v / n_forest, 4) for k, v in counts.items()},
        "year_agreement_where_both": round(counts["agree"] / both, 4) if both else None,
        "landtrendr_pixels_also_hansen": round(both / (both + counts["landtrendr_only"]), 4)
        if both + counts["landtrendr_only"]
        else None,
    }
    rel = "m02/landtrendr_disturbance.tif"
    dest = write_cog(
        out,
        grid.transform,
        grid.crs,
        cog_dir() / rel,
        nodata=I16_NODATA,
        band_names=["yod", "mag_nbr_x1000", "dur_years", "change_type"],
        tags={"years": f"{y0}-{y1}", "index": "NBR x -1000 (LandTrendr)"},
    )
    log.info("disturbance stats: %s", stats)
    return LayerRecord(
        module="m02",
        slug="disturbance-year",
        title_mn=f"Ойн эвдрэлийн он (LandTrendr, Landsat {y0}–{y1})",
        title_en=f"Forest disturbance year (LandTrendr, Landsat {y0}-{y1})",
        unit="year",
        cog_path=f"/data/cog/{rel}",
        dataset_version="Landsat C2 L2 (5/7/8/9) summer NBR; LandTrendr §7.3; Hansen v1.13",
        source_attribution=landsat_attribution(),
        license=str(load_datasets()["landsat_c2_l2"]["license"]),
        palette="magma",
        legend_json={
            "type": "ramp",
            "colormap": "magma",
            "bidx": 1,
            "rescale": [2000, y1],
            "value_offset": 0,
            "labels": {"2000": "2000", str(y1): str(y1)},
            "temporal": "cumulative",
            "change_type_bidx": 4,
            "min_magnitude_nbr_x1000": float(cfg["min_magnitude"]),
            **stats,
        },
        date_start=f"{y0}-06-16",
        date_end=f"{y1}-08-31",
        sha256=sha256_file(dest),
    )


def fire_years(
    burned: np.ndarray, firms: pd.DataFrame, tc: np.ndarray, loss: np.ndarray, inside: np.ndarray
) -> list[int]:
    """Years with enough burned forest (MCD64A1) or VIIRS forest cells (module doc)."""
    cfg = _cfg()["severity"]
    grid = aoi_grid()
    pixel_ha = grid.scale**2 / 10_000
    cell = float(str(load_config()["m03_risk"]["dedupe_m"])) / grid.scale
    years = []
    for i, year in enumerate(BURNED_YEARS):
        frame = forest_frame(tc, loss, year) & inside
        burned_ha = float(np.sum(burned[i].astype(bool) & frame)) * pixel_ha
        det = firms[(firms["year"] == year) & firms["confidence"].isin(["n", "h"])]
        on_forest = det[frame[det["row"].to_numpy(), det["col"].to_numpy()]]
        cells = len(
            {
                (int(r // cell), int(c // cell))
                for r, c in zip(on_forest["row"], on_forest["col"], strict=True)
            }
        )
        if burned_ha >= float(cfg["min_burned_ha"]) or cells >= int(cfg["min_viirs_cells"]):
            years.append(year)
            log.info("fire year %d: MCD64A1 %.0f ha, VIIRS %d cells", year, burned_ha, cells)
    return years


def build_severity() -> list[LayerRecord]:
    """dNBR severity COG for every fire year."""
    cfg = _cfg()
    grid = aoi_grid()
    region = aoi_geometry()
    inside = aoi_mask(grid.transform, grid.height, grid.width, grid.crs)
    tc = hansen_on_grid("treecover2000")
    loss = hansen_on_grid("lossyear")
    burned = download(
        burned_image(BURNED_YEARS),
        grid,
        [f"burned_{y}" for y in BURNED_YEARS],
        dtype="uint8",
        nodata=0,
        chunk_px=512,
        workers=4,
    )
    firms = detection_pixels(
        pd.read_csv(reference_dir() / "firms" / "firms_aoi.csv", dtype={"acq_time": str})
    )
    bounds = {k: float(v) for k, v in cfg["dnbr_classes"].items()}
    buffer_m = float(cfg["severity"]["viirs_buffer_m"])
    records = []
    for year in fire_years(burned, firms, tc, loss, inside):
        dnbr_img = nbr(summer_median(region, year - 1)).subtract(nbr(summer_median(region, year)))
        arr = download(
            dnbr_img.rename("dNBR").clip(region),
            grid,
            ["dNBR"],
            dtype="float32",
            nodata=FETCH_NODATA,
            chunk_px=1024,
            workers=6,
        )[0]
        pre = download(
            nbr(summer_median(region, year - 1)).rename("NBR_pre").clip(region),
            grid,
            ["NBR_pre"],
            dtype="float32",
            nodata=FETCH_NODATA,
            chunk_px=1024,
            workers=6,
        )[0]
        near = np.zeros(inside.shape, dtype=bool)
        det = firms[firms["year"] == year]
        near[det["row"].to_numpy(), det["col"].to_numpy()] = True
        if near.any():
            near = distance_transform_edt(~near) * grid.scale <= buffer_m
        evidence = burned[BURNED_YEARS.index(year)].astype(bool) | near
        area = (
            evidence
            & forest_frame(tc, loss, year)
            & inside
            & (arr != FETCH_NODATA)
            & (pre != FETCH_NODATA)
        )
        cls = severity_classes(arr, bounds)
        out = np.full((3, grid.height, grid.width), I16_NODATA, dtype=np.int16)
        out[0][area] = cls[area]
        out[1][area] = np.round(np.clip(arr[area], -2, 2) * 1000).astype(np.int16)
        rbr_area = rbr(arr[area], pre[area])
        out[2][area] = np.round(np.clip(rbr_area, -2, 2) * 1000).astype(np.int16)
        shares = {
            str(k): round(float(np.mean(cls[area] == k)), 4) if area.any() else 0.0
            for k in range(5)
        }
        rel = f"m02/dnbr_severity_{year}.tif"
        dest = write_cog(
            out,
            grid.transform,
            grid.crs,
            cog_dir() / rel,
            nodata=I16_NODATA,
            band_names=["severity_class", "dnbr_x1000", "rbr_x1000"],
            tags={"year": str(year), "pre": f"summer {year - 1}", "post": f"summer {year}"},
        )
        records.append(
            LayerRecord(
                module="m02",
                slug="burn-severity",
                title_mn=f"Түймрийн хүнд байдал (dNBR), {year}",
                title_en=f"Burn severity (dNBR), {year}",
                unit="",
                cog_path=f"/data/cog/{rel}",
                dataset_version="Landsat C2 L2 summer NBR; MCD64A1 v6.1; FIRMS VIIRS",
                source_attribution=landsat_attribution(),
                license=str(load_datasets()["landsat_c2_l2"]["license"]),
                palette="dnbr",
                legend_json={
                    "type": "classes",
                    "bidx": 1,
                    "values": [0, 1, 2, 3, 4],
                    "temporal": "yearly",
                    "class_share": shares,
                    "fire_pixels": int(area.sum()),
                    "assessment": "initial (summer y-1 vs summer y)",
                    "rbr_bidx": 3,
                    "rbr_median": round(float(np.median(rbr_area)), 3) if area.any() else None,
                    "rbr_note": "continuous; class thresholds await CBI field calibration",
                },
                year=year,
                date_start=f"{year - 1}-06-16",
                date_end=f"{year}-08-31",
                sha256=sha256_file(dest),
            )
        )
        log.info("severity %d: %d px, shares %s", year, int(area.sum()), json.dumps(shares))
    return records


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Module 02 change layers")
    parser.add_argument("product", choices=["disturbance", "severity"])
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    if args.product == "disturbance":
        update_manifest([build_disturbance()])
    else:
        update_manifest(build_severity())


if __name__ == "__main__":
    main()
