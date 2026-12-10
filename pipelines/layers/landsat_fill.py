"""Fill 2017-2018 summer NDVI with Landsat 8, harmonised to Sentinel-2 (phase 1c).

Sentinel-2 L2A is near-empty over the pilot before 2019 (``s2_availability``). Landsat 8 OLI is
in the approved source list (CLAUDE.md §4.1), but its NDVI differs slightly from MSI NDVI, so a
linear cross-calibration is **estimated on this AOI** instead of using borrowed coefficients:

    NDVI_S2 = a + b * NDVI_L8                                   (docs/methods.md eq. 1.7)

* Pairs: same 30 m grid, same summer window, inside the AOI, S2 ``n_obs >= min_s2_obs``,
  L8 ``n_obs >= 1``; ``samples_per_year`` random pixels per year (fixed seed).
* Fit on ``calibration_years``; report RMSE / bias / R² on ``holdout_years`` (temporal holdout,
  before and after calibration); the coefficients applied to the fill years are refit on all
  overlap years. Everything is written to ``data/reference/landsat_s2_ndvi_calibration.json``.

Usage::

    python -m pipelines.layers.landsat_fill
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass

import numpy as np
import rasterio
from rasterio.features import geometry_mask
from rasterio.warp import transform_geom
from shapely.geometry import mapping

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.common.config import load_config, load_datasets, reference_dir
from pipelines.common.grid import Grid, grid_for
from pipelines.gee.download import download
from pipelines.gee.landsat import summer_ndvi
from pipelines.gee.s2 import seasons
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog
from pipelines.layers.mask_cogs import clip_to_extent
from pipelines.layers.s2_layers import (
    FETCH_NODATA,
    INT16_NODATA,
    NDVI_SCALE,
    encode_ndvi,
    obs_stats,
)

log = logging.getLogger("landsat_fill")


@dataclass(frozen=True, slots=True)
class Fit:
    """Linear calibration NDVI_S2 = a + b * NDVI_L8."""

    a: float
    b: float
    n: int


@dataclass(frozen=True, slots=True)
class Scores:
    """Agreement of predicted vs reference NDVI."""

    n: int
    rmse: float
    bias: float
    r2: float


def fit_linear(x: np.ndarray, y: np.ndarray) -> Fit:
    """Ordinary least squares of ``y`` on ``x`` (eq. 1.7)."""
    design = np.column_stack([np.ones_like(x), x])
    (a, b), *_ = np.linalg.lstsq(design, y, rcond=None)
    return Fit(float(a), float(b), int(x.size))


def score(y_true: np.ndarray, y_pred: np.ndarray) -> Scores:
    """RMSE, mean bias (pred - true) and R² (1 - SSE/SST)."""
    err = y_pred - y_true
    sst = float(((y_true - y_true.mean()) ** 2).sum())
    r2 = 1.0 - float((err**2).sum()) / sst if sst > 0 else float("nan")
    return Scores(int(y_true.size), float(np.sqrt((err**2).mean())), float(err.mean()), r2)


def paired_samples(
    s2: np.ndarray,
    s2_obs: np.ndarray,
    l8: np.ndarray,
    l8_obs: np.ndarray,
    inside: np.ndarray,
    *,
    min_s2_obs: int,
    n: int,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray]:
    """Random pixel pairs (x = L8 NDVI, y = S2 NDVI) where both composites are reliable."""
    ok = inside & np.isfinite(s2) & np.isfinite(l8) & (s2_obs >= min_s2_obs) & (l8_obs >= 1)
    idx = np.flatnonzero(ok)
    if idx.size > n:
        idx = rng.choice(idx, size=n, replace=False)
    return l8.ravel()[idx], s2.ravel()[idx]


def _aoi_mask(grid: Grid) -> np.ndarray:
    geom = transform_geom("EPSG:4326", grid.crs, mapping(load_pilot_aoi()))
    return ~geometry_mask([geom], out_shape=(grid.height, grid.width), transform=grid.transform)


def _l8(year: int, grid: Grid) -> tuple[np.ndarray, np.ndarray]:
    img = summer_ndvi(aoi_geometry(), year, seasons()["summer"])
    arr = download(img, grid, ["NDVI", "n_obs"], dtype="float32", nodata=FETCH_NODATA, workers=8)
    ndvi = np.where((arr[0] == FETCH_NODATA) | (arr[1] <= 0), np.nan, arr[0])
    n_obs = np.where(arr[1] == FETCH_NODATA, 0, arr[1])
    return ndvi, n_obs


def _s2(year: int) -> tuple[np.ndarray, np.ndarray]:
    with rasterio.open(cog_dir() / f"m01/s2_ndvi_summer_{year}.tif") as src:
        band, n_obs = src.read(1), src.read(2)
    ndvi = np.where(band == INT16_NODATA, np.nan, band / NDVI_SCALE)
    return ndvi.astype("float32"), n_obs.astype("float32")


def calibrate(grid: Grid) -> dict[str, object]:
    """Estimate the L8 -> S2 NDVI calibration and its temporal-holdout skill."""
    cfg = load_config()["landsat"]
    seed = int(load_config()["validation"]["random_seed"])
    rng = np.random.default_rng(seed)
    inside = _aoi_mask(grid)
    pairs: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    per_year: dict[str, dict[str, float]] = {}
    for year in [*cfg["calibration_years"], *cfg["holdout_years"]]:
        l8, l8_obs = _l8(int(year), grid)
        s2, s2_obs = _s2(int(year))
        x, y = paired_samples(
            s2,
            s2_obs,
            l8,
            l8_obs,
            inside,
            min_s2_obs=int(cfg["min_s2_obs"]),
            n=int(cfg["samples_per_year"]),
            rng=rng,
        )
        pairs[int(year)] = (x, y)
        per_year[str(year)] = {
            "pairs": int(x.size),
            "l8_n_obs_median_in_aoi": float(np.median(l8_obs[inside])),
        }
        log.info("year %s: %d pairs", year, x.size)

    def stack(years: list[int]) -> tuple[np.ndarray, np.ndarray]:
        return (
            np.concatenate([pairs[y][0] for y in years]),
            np.concatenate([pairs[y][1] for y in years]),
        )

    train_years = [int(y) for y in cfg["calibration_years"]]
    test_years = [int(y) for y in cfg["holdout_years"]]
    xt, yt = stack(train_years)
    xh, yh = stack(test_years)
    fit_train = fit_linear(xt, yt)
    fit_all = fit_linear(*stack(train_years + test_years))
    return {
        "equation": "NDVI_S2 = a + b * NDVI_L8 (summer median composites, 30 m)",
        "fit_train": asdict(fit_train),
        "fit_applied": asdict(fit_all),
        "holdout_years": test_years,
        "holdout_raw": asdict(score(yh, xh)),
        "holdout_calibrated": asdict(score(yh, fit_train.a + fit_train.b * xh)),
        "per_year": per_year,
        "random_seed": seed,
    }


def build_fill_year(
    year: int, grid: Grid, fit: Fit, holdout: dict[str, float] | None = None
) -> LayerRecord:
    """Calibrated Landsat NDVI COG for one fill year (same encoding as S2 layers)."""
    ndvi, n_obs = _l8(year, grid)
    calibrated = np.where(np.isnan(ndvi), FETCH_NODATA, fit.a + fit.b * ndvi)
    out = encode_ndvi(calibrated.astype("float32"), n_obs.astype("float32"), FETCH_NODATA)
    min_obs = int(load_config()["validation"]["low_confidence_min_obs"])
    stats = obs_stats(out[1], _aoi_mask(grid), min_obs)
    calibration = {
        "a": round(fit.a, 5),
        "b": round(fit.b, 5),
        **({k: round(float(v), 4) for k, v in holdout.items()} if holdout else {}),
    }
    crs = grid.crs
    rel = f"m01/ndvi_summer_{year}_landsat8.tif"
    dest = write_cog(
        out,
        grid.transform,
        crs,
        cog_dir() / rel,
        nodata=INT16_NODATA,
        band_names=["ndvi_x10000", "n_obs"],
        overview_resampling="average",
        tags={"sensor": "Landsat 8 OLI", "calibration": f"a={fit.a:.5f} b={fit.b:.5f}"},
    )
    clip_to_extent(dest)  # the grid is the AOI's bounding box
    ds = load_datasets()["landsat_c2_l2"]
    start, end = seasons()["summer"].dates(year)
    return LayerRecord(
        module="m01",
        slug="ndvi-summer",
        title_mn=f"NDVI, {year} оны зун (Landsat 8, S2-д тааруулсан)",
        title_en=f"NDVI, summer {year} (Landsat 8 harmonised to S2)",
        unit="",
        cog_path=f"/data/cog/{rel}",
        dataset_version=(
            f"{load_config()['landsat']['collection']} harmonised to S2 "
            f"(NDVI_S2 = {fit.a:.4f} + {fit.b:.4f} * NDVI_L8)"
        ),
        source_attribution=str(ds["attribution"]),
        license=str(ds["license"]),
        palette="viridis",
        legend_json={
            "type": "ramp",
            "colormap": "viridis",
            "rescale": [0, NDVI_SCALE],
            "scale_factor": 1 / NDVI_SCALE,
            "bidx": 1,
            "label_min": "0",
            "label_max": "1",
            "temporal": "yearly",
            "source": "landsat8_harmonized",
            "calibration": calibration,
            **stats,
        },
        year=year,
        date_start=start,
        date_end=end,
        sha256=sha256_file(dest),
    )


def main() -> None:
    """Calibrate, report, and build the fill-year layers."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    cfg = load_config()
    grid = grid_for(load_pilot_aoi(), str(cfg["crs"]["storage_utm_khentii"]), 30.0)
    report = calibrate(grid)
    path = reference_dir() / "landsat_s2_ndvi_calibration.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in report if k != "per_year"}, indent=2))
    applied = report["fit_applied"]
    assert isinstance(applied, dict)
    fit = Fit(float(applied["a"]), float(applied["b"]), int(applied["n"]))
    hold = report["holdout_calibrated"]
    assert isinstance(hold, dict)
    holdout = {"holdout_rmse": float(hold["rmse"]), "holdout_bias": float(hold["bias"])}
    for year in cfg["landsat"]["fill_years"]:
        rec = build_fill_year(int(year), grid, fit, holdout)
        update_manifest([rec])
        print(f"{rec.slug} {year}: {rec.cog_path} sha256={rec.sha256[:12]}…")


if __name__ == "__main__":
    main()
