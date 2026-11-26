"""Module 03 samples: burned forest vs 1:3 unburned forest, by year (CLAUDE.md §7.4, §8).

Training years (``train_years``, 2001-2023) — positives from MODIS MCD64A1 burned area
(§4.1 "historical labels"): forest pixels (``forest_frame``) inside burned 500 m pixels, one
random 30 m pixel per ``modis_cell_px`` cell, at most ``max_positives_per_year`` per year.

Test years (``test_years``, 2024-2026) — positives from VIIRS active fires (confidence n/h),
on forest, one per ``dedupe_m`` cell per year (temporal holdout, §8).

Negatives (every year with positives): ``negative_to_positive_ratio`` x positives, uniform
random forest pixels inside the AOI at least ``negative_min_distance_m`` from that year's
burned area and VIIRS detections (any confidence).

Features: static stack (local) + year-varying Landsat bands (Earth Engine ``sampleRegions``,
cached batches). Output ``data/reference/m03/samples_v2_seed<seed>.csv``.

Usage::

    python -m pipelines.models.m03_samples
"""

from __future__ import annotations

import logging

import ee
import numpy as np
import pandas as pd
from pyproj import Transformer
from scipy.ndimage import distance_transform_edt

from pipelines.common.config import load_config, reference_dir
from pipelines.gee.download import download
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.layers.s2_layers import aoi_mask
from pipelines.models.m01_train import block_ids
from pipelines.models.m03_features import (
    STATIC,
    YEARLY,
    aoi_grid,
    burned_image,
    forest_frame,
    hansen_on_grid,
    load_static_stack,
    pixel_index,
    year_image,
)

log = logging.getLogger("m03_samples")

BATCH = 500
SAMPLES_NAME = "samples_v2"


def _cfg() -> dict[str, object]:
    cfg: dict[str, object] = load_config()["m03_risk"]
    return cfg


def detection_pixels(firms: pd.DataFrame) -> pd.DataFrame:
    """FIRMS rows with grid row/col (inside the grid only) and year."""
    grid = aoi_grid()
    rows, cols = pixel_index(firms["longitude"].to_numpy(), firms["latitude"].to_numpy(), grid)
    ok = (rows >= 0) & (rows < grid.height) & (cols >= 0) & (cols < grid.width)
    out = firms[ok].copy()
    out["row"], out["col"] = rows[ok], cols[ok]
    out["year"] = out["acq_date"].str[:4].astype(int)
    return out


def modis_positives(
    burned: np.ndarray, frame: np.ndarray, cell_px: int, cap: int, rng: np.random.Generator
) -> tuple[np.ndarray, np.ndarray]:
    """One random burned forest pixel per ``cell_px`` cell, capped at ``cap`` per year."""
    rows, cols = np.nonzero(burned.astype(bool) & frame)
    if rows.size == 0:
        return rows, cols
    cell = (rows // cell_px).astype(np.int64) * 1_000_000 + cols // cell_px
    perm = rng.permutation(rows.size)
    _, first = np.unique(cell[perm], return_index=True)
    pick = np.sort(perm[first])
    if pick.size > cap:
        pick = np.sort(rng.choice(pick, size=cap, replace=False))
    return rows[pick], cols[pick]


def viirs_positives(det: pd.DataFrame, frame: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """VIIRS n/h detections on forest, one per ``dedupe_m`` cell (earliest kept)."""
    cell = float(str(_cfg()["dedupe_m"])) / aoi_grid().scale
    d = det[det["confidence"].isin(["n", "h"])]
    d = d[frame[d["row"].to_numpy(), d["col"].to_numpy()]]
    d = d.assign(cell=(d["row"] // cell).astype(int) * 1_000_000 + (d["col"] // cell).astype(int))
    d = d.sort_values(["acq_date", "acq_time"]).drop_duplicates("cell")
    return d["row"].to_numpy(), d["col"].to_numpy()


def far_from(exclusion: np.ndarray, min_m: float) -> np.ndarray:
    """True at pixels at least ``min_m`` from every True pixel of ``exclusion``."""
    if not exclusion.any():
        return np.ones_like(exclusion, dtype=bool)
    dist_m = distance_transform_edt(~exclusion) * aoi_grid().scale
    return np.asarray(dist_m >= min_m)


def year_samples(
    year: int,
    frame: np.ndarray,
    burned: np.ndarray | None,
    det: pd.DataFrame,
    *,
    train: bool,
    rng: np.random.Generator,
) -> pd.DataFrame:
    """Positives and 1:3 negatives of one year (empty when the year has no positives)."""
    cfg = _cfg()
    if train:
        if burned is None:
            msg = f"no MCD64A1 burned-area band for training year {year}"
            raise ValueError(msg)
        rows, cols = modis_positives(
            burned,
            frame,
            int(str(cfg["modis_cell_px"])),
            int(str(cfg["max_positives_per_year"])),
            rng,
        )
        source = "MCD64A1"
    else:
        rows, cols = viirs_positives(det, frame)
        source = "VIIRS"
    if rows.size == 0:
        return pd.DataFrame()
    exclusion = np.zeros_like(frame, dtype=bool)
    exclusion[det["row"].to_numpy(), det["col"].to_numpy()] = True
    if burned is not None:
        exclusion |= burned.astype(bool)
    eligible = np.flatnonzero(
        frame & far_from(exclusion, float(str(cfg["negative_min_distance_m"])))
    )
    n_neg = int(str(cfg["negative_to_positive_ratio"])) * rows.size
    neg = np.sort(rng.choice(eligible, size=n_neg, replace=False))
    nr, nc = np.unravel_index(neg, frame.shape)
    return pd.DataFrame(
        {
            "year": year,
            "label": np.r_[np.ones(rows.size, dtype=int), np.zeros(n_neg, dtype=int)],
            "source": [source] * rows.size + ["random"] * n_neg,
            "row": np.r_[rows, nr],
            "col": np.r_[cols, nc],
        }
    )


def add_static(df: pd.DataFrame, stack: np.ndarray) -> pd.DataFrame:
    """Static features and pixel-centre lon/lat for each sample."""
    grid = aoi_grid()
    out = df.copy()
    out[STATIC] = stack[:, df["row"].to_numpy(), df["col"].to_numpy()].T
    x, y = grid.transform @ (df["col"].to_numpy() + 0.5, df["row"].to_numpy() + 0.5)
    lon, lat = Transformer.from_crs(grid.crs, "EPSG:4326", always_xy=True).transform(x, y)
    out["lon"], out["lat"] = np.round(lon, 7), np.round(lat, 7)
    return out


def add_yearly(df: pd.DataFrame, seed: int) -> pd.DataFrame:
    """Earth Engine year-varying features, cached per year and batch."""
    root = reference_dir() / "m03" / f"yearly_v2_seed{seed}"
    root.mkdir(parents=True, exist_ok=True)
    region = aoi_geometry()
    parts = []
    for year, group in df.groupby("year"):
        image = year_image(region, int(year))
        for i in range(0, len(group), BATCH):
            path = root / f"{year}_{i:06d}.csv"
            chunk = group.iloc[i : i + BATCH]
            if not path.exists():
                fc = ee.FeatureCollection(
                    [
                        ee.Feature(
                            ee.Geometry.Point([float(r.lon), float(r.lat)]), {"sid": int(r.sid)}
                        )
                        for r in chunk.itertuples()
                    ]
                )
                got = ee.data.computeFeatures(
                    {
                        "expression": image.sampleRegions(
                            collection=fc, scale=30, geometries=False, tileScale=4
                        ),
                        "fileFormat": "PANDAS_DATAFRAME",
                    }
                )
                got = got.drop(columns=[c for c in ("geo",) if c in got.columns])
                got.to_csv(path, index=False)
                log.info("yearly %d %d-%d: %d rows", year, i, i + len(chunk), len(got))
            parts.append(pd.read_csv(path))
    yearly = pd.concat(parts, ignore_index=True)
    return df.merge(yearly[["sid", *YEARLY]], on="sid", how="left")


def build() -> pd.DataFrame:
    """All training and test samples with features; cached CSV."""
    cfg = load_config()
    mcfg = cfg["m03_risk"]
    seed = int(cfg["validation"]["random_seed"])
    out_path = reference_dir() / "m03" / f"{SAMPLES_NAME}_seed{seed}.csv"
    if out_path.exists():
        return pd.read_csv(out_path)
    t0, t1 = (int(v) for v in mcfg["train_years"])
    s0, s1 = (int(v) for v in mcfg["test_years"])
    grid = aoi_grid()
    inside = aoi_mask(grid.transform, grid.height, grid.width, grid.crs)
    tc = hansen_on_grid("treecover2000")
    loss = hansen_on_grid("lossyear")
    burned_years = list(range(t0, min(s1, 2025) + 1))  # MCD64A1 complete through 2025
    burned = download(
        burned_image(burned_years),
        grid,
        [f"burned_{y}" for y in burned_years],
        dtype="uint8",
        nodata=0,
        chunk_px=512,
        workers=4,
    )
    firms = detection_pixels(
        pd.read_csv(reference_dir() / "firms" / "firms_aoi.csv", dtype={"acq_time": str})
    )
    rng = np.random.default_rng(seed)
    parts = []
    for year in range(t0, s1 + 1):
        if t1 < year < s0:
            continue
        frame = forest_frame(tc, loss, year) & inside
        b = burned[burned_years.index(year)] if year in burned_years else None
        part = year_samples(year, frame, b, firms[firms["year"] == year], train=year <= t1, rng=rng)
        if len(part):
            log.info("%d: %d positives", year, int(part["label"].sum()))
            parts.append(part)
    df = pd.concat(parts, ignore_index=True)
    df["sid"] = np.arange(len(df))
    df = add_static(df, load_static_stack())
    block_m = float(cfg["validation"]["block_size_km"]) * 1000
    df["block_id"] = block_ids(df["lon"].to_numpy(), df["lat"].to_numpy(), grid.crs, block_m)
    df = add_yearly(df, seed)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_path, index=False)
    return df


def main() -> None:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    df = build()
    print(df.groupby(["year", "label"]).size().unstack(fill_value=0).to_string())


if __name__ == "__main__":
    main()
