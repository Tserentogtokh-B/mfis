"""Checks of the reused global products against independent-as-possible data (methods 3d.2).

Before a global product informs any number it is compared with what we can measure:

* ``biomass_cci`` - ESA CCI AGB v6 (2022) at the quality-filtered GEDI L4A footprints of the
  module 06 sample (pilot) and against the module 06 map, per footprint and as 10 km block
  means. CCI v6 calibrated its allometry with GEDI, so the GEDI comparison is *not*
  independent; field plots (national forest inventory) will be the independent test.
* ``canopy_height`` - ETH 2020 height against GEDI L2A ``rh98`` (quality 1, not degraded,
  sensitivity >= ``gedi_min_sensitivity``) sampled over the pilot. ETH was trained on GEDI,
  so this too is a consistency check.
* ``burn_year`` - share of the in-forest VIIRS detections (confidence not low) of each year
  ``gabam_years`` that fall on a 375 m footprint with GABAM burned pixels of the same year:
  how much of the actively detected forest fire GABAM maps.

Writes ``data/reference/global_checks.json``.

Usage::

    python -m pipelines.validation.global_checks [--only biomass_cci,canopy_height,burn_year]
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable
from typing import Any

import ee
import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer

from pipelines.common.config import load_config, load_datasets, reference_dir
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.layers.cog import cog_dir
from pipelines.layers.global_products import gabam_years
from pipelines.models.m01_train import block_ids

log = logging.getLogger("global_checks")


def sample_cog(path: str, lon: np.ndarray, lat: np.ndarray, band: int = 1) -> np.ndarray:
    """Values of ``band`` at lon/lat points (NaN at nodata or outside the raster)."""
    with rasterio.open(cog_dir() / path) as src:
        xs, ys = Transformer.from_crs("EPSG:4326", src.crs.to_wkt(), always_xy=True).transform(
            lon, lat
        )
        vals = np.array(
            [v[0] for v in src.sample(list(zip(xs, ys, strict=True)), indexes=band)], dtype=float
        )
        if src.nodata is not None:
            vals[vals == src.nodata] = np.nan
    return vals


def agreement(pred: np.ndarray, obs: np.ndarray) -> dict[str, float]:
    """Bias, RMSE, rRMSE, R^2 (1 - SSE/SST) and Pearson r of ``pred`` vs ``obs`` (finite pairs).

    R^2 is the share of variance the product explains *as it stands*; r says whether it ranks
    places correctly. A product with r > 0 but R^2 < 0 has the right pattern on the wrong scale.
    """
    ok = np.isfinite(pred) & np.isfinite(obs)
    p, o = pred[ok], obs[ok]
    if len(o) < 3:
        return {"n": len(o)}
    resid = p - o
    rmse = float(np.sqrt(np.mean(resid**2)))
    ss_tot = float(np.sum((o - o.mean()) ** 2))
    return {
        "n": len(o),
        "mean_observed": round(float(o.mean()), 2),
        "mean_predicted": round(float(p.mean()), 2),
        "bias": round(float(resid.mean()), 2),
        "rmse": round(rmse, 2),
        "rrmse": round(rmse / float(o.mean()), 3) if o.mean() else float("nan"),
        "r2": round(1 - float(np.sum(resid**2)) / ss_tot, 3) if ss_tot else float("nan"),
        "pearson_r": round(float(np.corrcoef(p, o)[0, 1]), 3)
        if ss_tot and p.std()
        else float("nan"),
        "sd_observed": round(float(o.std(ddof=1)), 2),
        "sd_predicted": round(float(p.std(ddof=1)), 2),
    }


def block_means(df: pd.DataFrame, cols: list[str], min_n: int) -> pd.DataFrame:
    """Means of ``cols`` per 10 km block with at least ``min_n`` points."""
    cfg = load_config()
    blocks = block_ids(
        df["lon"].to_numpy(),
        df["lat"].to_numpy(),
        str(cfg["crs"]["storage_utm_khentii"]),
        float(cfg["validation"]["block_size_km"]) * 1000,
    )
    grouped = df.assign(block=blocks).groupby("block")
    means = grouped[cols].mean()
    return means[grouped.size() >= min_n]


def check_biomass_cci() -> dict[str, Any]:
    """CCI AGB vs GEDI L4A footprints and vs the module 06 map (pilot)."""
    gcfg = load_config()["global_products"]
    year = int(gcfg["cci_year"])
    gedi = pd.concat(
        [
            pd.read_csv(p, usecols=["lon", "lat", "agbd"])
            for p in sorted((reference_dir() / "m06").glob("batch_seed*.csv"))
        ],
        ignore_index=True,
    )
    lon, lat = gedi["lon"].to_numpy(), gedi["lat"].to_numpy()
    gedi["cci"] = sample_cog(f"national/biomass_cci_v6_{year}.tif", lon, lat)
    m06 = sorted((cog_dir() / "m06").glob("agb_*.tif"))
    if m06:
        gedi["m06"] = sample_cog(f"m06/{m06[-1].name}", lon, lat) / 10.0  # stored x10
    min_n = int(gcfg["check_block_min_points"])
    cols = ["agbd", "cci", *(["m06"] if m06 else [])]
    blocks = block_means(gedi.dropna(subset=cols), cols, min_n)
    out: dict[str, Any] = {
        "reference": "GEDI L4A footprints of the module 06 sample (quality-filtered, pilot)",
        "independent": False,
        "note": "CCI v6 allometry uses GEDI; NFI plots are needed for an independent test",
        "footprint_cci_vs_gedi": agreement(gedi["cci"].to_numpy(), gedi["agbd"].to_numpy()),
        "block_cci_vs_gedi": agreement(blocks["cci"].to_numpy(), blocks["agbd"].to_numpy()),
    }
    if m06:
        # The m06 model was fitted on these footprints: in-sample, not a fair comparison with
        # CCI. Its honest error is the block CV in data/reference/m06/metrics.json.
        out["m06_in_sample"] = True
        out["footprint_m06_vs_gedi"] = agreement(gedi["m06"].to_numpy(), gedi["agbd"].to_numpy())
        out["block_m06_vs_gedi"] = agreement(blocks["m06"].to_numpy(), blocks["agbd"].to_numpy())
        out["block_cci_vs_m06"] = agreement(blocks["cci"].to_numpy(), blocks["m06"].to_numpy())
    return out


def check_canopy_height() -> dict[str, Any]:
    """ETH 2020 height vs quality-filtered GEDI L2A rh98 footprints sampled over the pilot."""
    gcfg = load_config()["global_products"]
    seed = int(load_config()["validation"]["random_seed"])
    cache = reference_dir() / "global_checks" / f"gedi_rh98_seed{seed}.csv"
    if cache.exists():
        pts = pd.read_csv(cache)
    else:
        pts = _gedi_rh98(gcfg, seed)
        cache.parent.mkdir(parents=True, exist_ok=True)
        pts.to_csv(cache, index=False)
    pts["eth"] = sample_cog(
        "national/canopy_height_eth_2020.tif", pts["lon"].to_numpy(), pts["lat"].to_numpy()
    )
    trees = pts[pts["rh98"] >= float(gcfg["check_tree_min_height_m"])]
    blocks = block_means(
        trees.dropna(subset=["eth", "rh98"]), ["eth", "rh98"], int(gcfg["check_block_min_points"])
    )
    return {
        "reference": "GEDI L2A rh98, quality 1, not degraded, sensitivity >= "
        f"{gcfg['gedi_min_sensitivity']}, 2019-04..2020-12, pilot",
        "independent": False,
        "note": "ETH was trained on GEDI; the national 3 arc-second mean smooths 10 m detail",
        "all_footprints": agreement(pts["eth"].to_numpy(), pts["rh98"].to_numpy()),
        "tree_footprints": agreement(trees["eth"].to_numpy(), trees["rh98"].to_numpy()),
        "block_tree_footprints": {
            **agreement(blocks["eth"].to_numpy(), blocks["rh98"].to_numpy()),
            "min_points_per_block": int(gcfg["check_block_min_points"]),
        },
    }


def _gedi_rh98(gcfg: dict[str, Any], seed: int) -> pd.DataFrame:
    """Quality-filtered GEDI L2A rh98 footprints over the pilot (lon, lat, rh98)."""
    initialize()
    ds = load_datasets()["gedi"]
    l2a = next(i for i in ds["gee_id"] if "GEDI02_A" in i)
    region = aoi_geometry()
    col = ee.ImageCollection(str(l2a)).filterBounds(region).filterDate("2019-04-01", "2021-01-01")

    def good(img: ee.Image) -> ee.Image:
        keep = (
            img.select("quality_flag")
            .eq(1)
            .And(img.select("degrade_flag").eq(0))
            .And(img.select("sensitivity").gte(float(gcfg["gedi_min_sensitivity"])))
        )
        return img.select("rh98").updateMask(keep)

    rh98 = col.map(good).mosaic()
    # Footprints cover ~0.1 % of the 25 m grid, so random pixels would almost all be empty:
    # sample only footprint pixels (the class band is the footprint mask, as in m06_agb).
    fc = (
        rh98.addBands(rh98.mask().rename("c").selfMask().toInt()).stratifiedSample(
            numPoints=int(gcfg["check_gedi_points"]),
            classBand="c",
            region=region,
            scale=25,
            seed=seed,
            geometries=True,
            tileScale=16,
        )
    ).map(
        lambda f: f.set(
            {"lon": f.geometry().coordinates().get(0), "lat": f.geometry().coordinates().get(1)}
        )
    )
    pts = ee.data.computeFeatures({"expression": fc, "fileFormat": "PANDAS_DATAFRAME"})
    return pd.DataFrame(pts[["lon", "lat", "rh98"]])


def check_burn_year() -> dict[str, Any]:
    """Share of in-forest VIIRS detections per year that GABAM maps as burned (375 m box)."""
    initialize()
    ds = load_datasets()["gabam"]
    first, last = gabam_years()
    firms = pd.read_csv(reference_dir() / "firms" / "firms_national.csv")
    firms = firms[(firms["in_forest"] == 1) & (firms["confidence"].astype(str) != "l")]
    firms["year"] = pd.to_datetime(firms["acq_date"]).dt.year
    col = ee.ImageCollection(str(ds["gee_id"]))
    rows = []
    for year in range(max(first, int(firms["year"].min())), last + 1):
        det = firms[firms["year"] == year]
        if det.empty:
            continue
        burned = col.filterDate(f"{year}-01-01", f"{year + 1}-01-01").mosaic().select("b1")
        hits = 0
        for i in range(0, len(det), 2000):
            chunk = det.iloc[i : i + 2000]
            fc = ee.FeatureCollection(
                [
                    ee.Feature(ee.Geometry.Point([r.longitude, r.latitude]).buffer(187.5).bounds())
                    for r in chunk.itertuples()
                ]
            )
            got = burned.unmask(0).reduceRegions(fc, ee.Reducer.max(), scale=30, tileScale=4)
            vals = got.aggregate_array("max").getInfo()
            hits += int(np.sum(np.asarray(vals, dtype=float) >= 1))
        rows.append({"year": year, "detections": len(det), "in_gabam": hits})
        log.info("burn %d: %d of %d", year, hits, len(det))
    total = sum(r["detections"] for r in rows)
    hit = sum(r["in_gabam"] for r in rows)
    return {
        "reference": "NASA FIRMS VIIRS in-forest detections (confidence n/h), 375 m footprint",
        "independent": True,
        "by_year": rows,
        "share_detected_in_gabam": round(hit / total, 4) if total else None,
        "detections": total,
    }


CHECKS: dict[str, Callable[[], dict[str, Any]]] = {
    "biomass_cci": check_biomass_cci,
    "canopy_height": check_canopy_height,
    "burn_year": check_burn_year,
}


def main() -> None:
    """CLI entry point: run the selected checks and merge them into the JSON file."""
    parser = argparse.ArgumentParser(description="Checks of reused global products")
    parser.add_argument("--only", default=",".join(CHECKS))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    path = reference_dir() / "global_checks.json"
    out: dict[str, Any] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for name in args.only.split(","):
        out[name.strip()] = CHECKS[name.strip()]()
        path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(name, json.dumps(out[name.strip()], indent=2))


if __name__ == "__main__":
    main()
