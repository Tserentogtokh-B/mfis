"""Module 04 forest health: NDVI/NDMI anomaly z-scores and multi-year trend (CLAUDE.md §7.5).

``health`` — for each 16-day window ``w`` of the peak season (``window_starts``) and pixel
``p``: z = (x_{p,w,y} - mu_{p,w}) / sigma_{p,w} (eq. 7.5) with mu and the sample standard
deviation sigma (divisor n - 1) over ``baseline_years``; the summer anomaly of year ``y`` is the
mean z over its windows. Var(mean z) = (1/k^2) sum_ij rho_ij <= 1, so the -1 / -2 class limits
applied to the mean are at least as strict as for a single window. Computed
in Earth Engine for all target years at once (baseline composites are shared), then encoded
per year on the module 01 forest mask. COG ``m04/health_z_<y>.tif`` (int16, nodata -32768):

1. display class 1-7 (``display_bins``, BrBG; brown = stress, §6.3);
2. NDVI z x 100; 3. NDMI z x 100;
4. health class from NDVI z: 1 normal (z >= -1), 2 stress (-2 < z < -1), 3 severe (z <= -2).

``trend`` — Theil–Sen slope and exact Mann–Kendall test of the annual summer NDVI composites
(``trend_years``; the existing ``m01/s2_ndvi_summer_<y>.tif``), on forest. COG
``m04/ndvi_trend_<y0>_<y1>.tif`` (int16): class 1 significant decline, 2 no significant trend,
3 significant increase; slope (NDVI per year x 10000); p-value x 1000.

Usage::

    python -m pipelines.layers.m04_health health
    python -m pipelines.layers.m04_health trend
"""

from __future__ import annotations

import argparse
import itertools
import logging
from datetime import date, timedelta
from functools import cache
from typing import Any

import ee
import numpy as np
import rasterio
from rasterio.transform import Affine

from pipelines.common.config import load_config, load_datasets
from pipelines.common.grid import Grid
from pipelines.gee.download import download
from pipelines.gee.s2 import clear_collection
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog
from pipelines.models.m03_features import aoi_grid

log = logging.getLogger("m04_health")

FETCH_NODATA = -9999.0
I16_NODATA = -32768
INDICES = ("NDVI", "NDMI")


def _cfg() -> dict[str, Any]:
    cfg: dict[str, Any] = load_config()["m04_health"]
    return cfg


def windows(year: int) -> list[tuple[str, str]]:
    """``[start, end)`` ISO dates of the 16-day windows of ``year``."""
    days = int(_cfg()["window_days"])
    out = []
    for md in _cfg()["window_starts"]:
        start = date.fromisoformat(f"{year}-{md}")
        out.append((start.isoformat(), (start + timedelta(days=days)).isoformat()))
    return out


def window_indices(region: ee.Geometry, start: str, end: str) -> ee.Image:
    """Median NDVI (eq. 1.1) and NDMI (eq. 1.2) of clear S2 observations in one window.

    Only B4, B8 and B11 enter the median: about a third of the cost of all eight bands.
    """
    med = clear_collection(region, start, end).select(["B4", "B8", "B11"]).median()
    return ee.Image.cat(
        med.normalizedDifference(["B8", "B4"]).rename("NDVI"),
        med.normalizedDifference(["B8", "B11"]).rename("NDMI"),
    )


def anomaly_image(region: ee.Geometry, years: list[int]) -> ee.Image:
    """Bands ``<INDEX>_z_<year>``: mean window z-score of each target year (eq. 7.5)."""
    cfg = _cfg()
    b0, b1 = (int(y) for y in cfg["baseline_years"])
    floor = float(cfg["sigma_floor"])
    min_obs = int(cfg["min_baseline_obs"])
    n_windows = len(cfg["window_starts"])
    per_year: dict[int, list[ee.Image]] = {y: [] for y in years}
    for w in range(n_windows):
        base = ee.ImageCollection(
            [window_indices(region, *windows(y)[w]) for y in range(b0, b1 + 1)]
        )
        mu = base.mean()
        # Sample SD (divisor n - 1): ee.Reducer.stdDev is the population SD (divisor n), which
        # with n <= 5 baseline years underestimates sigma by sqrt((n - 1) / n) and inflates z.
        sigma = base.reduce(ee.Reducer.sampleStdDev()).rename(list(INDICES)).max(floor)
        count = base.select("NDVI").count()
        for y in years:
            x = window_indices(region, *windows(y)[w])
            per_year[y].append(x.subtract(mu).divide(sigma).updateMask(count.gte(min_obs)))
    bands = []
    for y in years:
        z = ee.ImageCollection(per_year[y]).mean()
        bands.append(z.rename([f"{i}_z_{y}" for i in INDICES]))
    return ee.Image.cat(bands).toFloat()


def coarse_grid(grid: Grid, factor: int) -> Grid:
    """A grid with ``factor`` x larger pixels and the same origin (exact 2x2 nesting)."""
    t = grid.transform
    return Grid(
        grid.crs,
        Affine(t.a * factor, 0.0, t.c, 0.0, t.e * factor, t.f),
        -(-grid.width // factor),
        -(-grid.height // factor),
    )


def upsample(band: np.ndarray, factor: int, shape: tuple[int, int]) -> np.ndarray:
    """Repeat coarse pixels onto the nested fine grid and crop to ``shape``."""
    return np.repeat(np.repeat(band, factor, axis=0), factor, axis=1)[: shape[0], : shape[1]]


def health_class(z: np.ndarray) -> np.ndarray:
    """1 normal (z >= stress), 2 stress (severe < z < stress), 3 severe (z <= severe)."""
    cls = _cfg()["classes"]
    out = np.ones(z.shape, dtype=np.int16)
    out[z < float(cls["stress"])] = 2
    out[z <= float(cls["severe"])] = 3
    return out


def display_class(z: np.ndarray) -> np.ndarray:
    """1..7 bins of z for the diverging BrBG legend (``display_bins``)."""
    return (np.digitize(z, [float(b) for b in _cfg()["display_bins"]]) + 1).astype(np.int16)


def forest_mask(shape: tuple[int, int]) -> np.ndarray:
    """Module 01 forest (band 1 == 1) on the shared 30 m grid."""
    year = int(load_config()["m01_mapping"]["feature_year"])
    with rasterio.open(cog_dir() / "m01" / f"forest_{year}.tif") as src:
        band = src.read(1)
    if band.shape != shape:
        msg = f"forest mask {band.shape} is not on the AOI grid {shape}"
        raise ValueError(msg)
    return np.asarray(band == 1)


def _s2_attribution(years: str) -> str:
    return str(load_datasets()["sentinel2_l2a"]["attribution"]).replace("{year}", years)


def build_health() -> list[LayerRecord]:
    """Per-year anomaly COGs on the forest mask."""
    cfg = _cfg()
    y0, y1 = (int(y) for y in cfg["target_years"])
    years = list(range(y0, y1 + 1))
    grid = aoi_grid()
    coarse = coarse_grid(grid, round(float(cfg["scale_m"]) / grid.scale))
    bands = [f"{i}_z_{y}" for y in years for i in INDICES]
    arr = download(
        anomaly_image(aoi_geometry(), years).clip(aoi_geometry()),
        coarse,
        bands,
        dtype="float32",
        nodata=FETCH_NODATA,
        chunk_px=512,
        workers=6,
    )
    factor = round(coarse.scale / grid.scale)
    forest = forest_mask((grid.height, grid.width))
    records = []
    for k, year in enumerate(years):
        ndvi_z = upsample(arr[2 * k], factor, (grid.height, grid.width))
        ndmi_z = upsample(arr[2 * k + 1], factor, (grid.height, grid.width))
        valid = forest & (ndvi_z != FETCH_NODATA) & np.isfinite(ndvi_z)
        out = np.full((4, grid.height, grid.width), I16_NODATA, dtype=np.int16)
        out[0][valid] = display_class(ndvi_z[valid])
        out[1][valid] = np.round(np.clip(ndvi_z[valid], -9, 9) * 100).astype(np.int16)
        ok_ndmi = valid & (ndmi_z != FETCH_NODATA) & np.isfinite(ndmi_z)
        out[2][ok_ndmi] = np.round(np.clip(ndmi_z[ok_ndmi], -9, 9) * 100).astype(np.int16)
        hc = health_class(ndvi_z[valid])
        out[3][valid] = hc
        n = int(valid.sum())
        stats = {
            "forest_pixels_with_z": n,
            "mean_ndvi_z": round(float(np.mean(ndvi_z[valid])), 3) if n else None,
            "class_share": {
                str(c): round(float(np.mean(hc == c)), 4) if n else 0.0 for c in (1, 2, 3)
            },
            "display_share": {
                str(c): round(float(np.mean(out[0][valid] == c)), 4) if n else 0.0
                for c in range(1, 8)
            },
        }
        rel = f"m04/health_z_{year}.tif"
        dest = write_cog(
            out,
            grid.transform,
            grid.crs,
            cog_dir() / rel,
            nodata=I16_NODATA,
            band_names=["display_class", "ndvi_z_x100", "ndmi_z_x100", "health_class"],
            tags={"year": str(year), "baseline": "-".join(str(b) for b in cfg["baseline_years"])},
        )
        log.info("health %d: %s", year, stats)
        records.append(
            LayerRecord(
                module="m04",
                slug="health-z",
                title_mn=f"Ойн эрүүл мэндийн аномали (NDVI z), {year} оны зун",
                title_en=f"Forest health anomaly (NDVI z), summer {year}",
                unit="z",
                cog_path=f"/data/cog/{rel}",
                dataset_version=(
                    f"S2 L2A + Cloud Score+ V1; 16-day windows; {coarse.scale:.0f} m;"
                    f" baseline {'–'.join(str(b) for b in cfg['baseline_years'])}"
                ),
                source_attribution=_s2_attribution(str(year)),
                license=str(load_datasets()["sentinel2_l2a"]["license"]),
                palette="brbg",
                legend_json={
                    "type": "classes",
                    "bidx": 1,
                    "values": list(range(1, 8)),
                    "temporal": "yearly",
                    "baseline_years": list(cfg["baseline_years"]),
                    "windows": list(cfg["window_starts"]),
                    "class_share": stats["display_share"],
                    "health_share": stats["class_share"],
                    "mean_ndvi_z": stats["mean_ndvi_z"],
                },
                year=year,
                date_start=windows(year)[0][0],
                date_end=windows(year)[-1][1],
                sha256=sha256_file(dest),
            )
        )
    return records


@cache
def mk_null(n: int) -> tuple[np.ndarray, np.ndarray]:
    """Exact null distribution of the Mann–Kendall S for ``n`` untied values: (S, P(S))."""
    if n > 9:
        msg = "exact Mann–Kendall enumeration is limited to n <= 9"
        raise ValueError(msg)
    pairs = list(itertools.combinations(range(n), 2))
    s_values = [
        sum(int(np.sign(perm[j] - perm[i])) for i, j in pairs)
        for perm in itertools.permutations(range(n))
    ]
    values, counts = np.unique(s_values, return_counts=True)
    return values, counts / counts.sum()


def mk_pvalue(s: np.ndarray, n: int) -> np.ndarray:
    """Two-sided exact p-value P(|S| >= |s|) under no trend."""
    values, probs = mk_null(n)
    s_max = n * (n - 1) // 2
    table = np.ones(2 * s_max + 1)
    for v in values:
        table[v + s_max] = probs[np.abs(values) >= abs(v)].sum()
    idx = np.clip(np.rint(s).astype(int) + s_max, 0, 2 * s_max)
    return np.asarray(table[idx])


def theil_sen_mk(series: np.ndarray, years: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Theil–Sen slope and Mann–Kendall S per column of ``series`` (n_years x n_pixels)."""
    pairs = list(itertools.combinations(range(len(years)), 2))
    slopes = np.stack([(series[j] - series[i]) / float(years[j] - years[i]) for i, j in pairs])
    s = np.sum(np.stack([np.sign(series[j] - series[i]) for i, j in pairs]), axis=0)
    return np.median(slopes, axis=0), s


def build_trend() -> LayerRecord:
    """Theil–Sen / Mann–Kendall trend of summer NDVI on forest."""
    cfg = _cfg()
    y0, y1 = (int(y) for y in cfg["trend_years"])
    years = np.arange(y0, y1 + 1)
    grid = aoi_grid()
    stack = []
    for y in years:
        with rasterio.open(cog_dir() / "m01" / f"s2_ndvi_summer_{y}.tif") as src:
            band = src.read(1).astype(np.float32)
            band[band == src.nodata] = np.nan
            stack.append(band / 10000.0)
    series = np.stack(stack)
    forest = forest_mask((grid.height, grid.width))
    valid = forest & np.all(np.isfinite(series), axis=0)
    idx = np.flatnonzero(valid)
    flat = series.reshape(len(years), -1)
    slope = np.full(idx.size, np.nan, dtype=np.float32)
    pval = np.full(idx.size, np.nan, dtype=np.float32)
    step = 1_000_000
    for i in range(0, idx.size, step):
        cols = flat[:, idx[i : i + step]]
        sl, s = theil_sen_mk(cols, years)
        slope[i : i + step] = sl
        pval[i : i + step] = mk_pvalue(s, len(years))
    alpha = float(cfg["trend_alpha"])
    cls = np.full(idx.size, 2, dtype=np.int16)
    cls[(pval < alpha) & (slope < 0)] = 1
    cls[(pval < alpha) & (slope > 0)] = 3
    out = np.full((3, grid.height, grid.width), I16_NODATA, dtype=np.int16)
    out[0].flat[idx] = cls
    out[1].flat[idx] = np.round(np.clip(slope, -3, 3) * 10000).astype(np.int16)
    out[2].flat[idx] = np.round(pval * 1000).astype(np.int16)
    share = {str(c): round(float(np.mean(cls == c)), 4) for c in (1, 2, 3)}
    rel = f"m04/ndvi_trend_{y0}_{y1}.tif"
    dest = write_cog(
        out,
        grid.transform,
        grid.crs,
        cog_dir() / rel,
        nodata=I16_NODATA,
        band_names=["trend_class", "slope_ndvi_per_yr_x10000", "mk_p_x1000"],
        tags={"years": f"{y0}-{y1}", "test": "Theil-Sen + exact Mann-Kendall"},
    )
    log.info("trend: %s (alpha %.2f, n=%d)", share, alpha, len(years))
    return LayerRecord(
        module="m04",
        slug="health-trend",
        title_mn=f"NDVI-ийн чиг хандлага {y0}–{y1} (Theil–Sen, Mann–Kendall)",
        title_en=f"NDVI trend {y0}-{y1} (Theil-Sen, Mann-Kendall)",
        unit="NDVI/yr",
        cog_path=f"/data/cog/{rel}",
        dataset_version=f"S2 L2A summer NDVI {y0}-{y1}",
        source_attribution=_s2_attribution(f"{y0}-{y1}"),
        license=str(load_datasets()["sentinel2_l2a"]["license"]),
        palette="trend",
        legend_json={
            "type": "classes",
            "bidx": 1,
            "values": [1, 2, 3],
            "temporal": "static",
            "class_share": share,
            "alpha": alpha,
            "n_years": len(years),
            # Per-pixel tests: under H0 the exact two-sided test has size <= alpha, so at most
            # alpha / 2 of the pixels per direction are expected to be flagged by chance.
            "null_share_bound_per_direction": alpha / 2,
        },
        date_start=f"{y0}-06-16",
        date_end=f"{y1}-08-31",
        sha256=sha256_file(dest),
    )


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Module 04 forest health layers")
    parser.add_argument("product", choices=["health", "trend"])
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.product == "health":
        initialize()
        update_manifest(build_health())
    else:
        update_manifest([build_trend()])


if __name__ == "__main__":
    main()
