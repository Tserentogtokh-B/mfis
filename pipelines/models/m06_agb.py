"""Module 06 above-ground biomass from GEDI L4A + Sentinel-2 + terrain (CLAUDE.md §7.7, §8).

1. **Footprints** — GEDI L4A monthly rasters (``LARSE/GEDI/GEDI04_A_002_MONTHLY``) inside the
   pilot AOI, filtered by ``m06_carbon.quality`` (good L4 quality, not degraded, leaf-on) and
   kept only where the forest was stable over ``stable_years`` (no Hansen loss, no MCD64A1
   burn). Up to ``max_footprints`` random footprints (``stratifiedSample``, 25 m).
2. **Features** — the module 01 stack (S2 2025 three seasons + terrain, 43 bands) at the
   footprints (30 m), identical to the cached 30 m map download.
3. **Model** — XGBoost regression of AGBD (Mg/ha); 10 km block ``GroupKFold`` (§8): R², RMSE,
   rRMSE, bias. A multi-quantile XGBoost gives the 5-95 % band, conformalized (CQR, Romano et
   al. 2019): with OOF scores E_i = max(q05_i - y_i, y_i - q95_i) the band is widened by Q, the
   ceil((1 - a)(n + 1))-th smallest E_i (a = 0.10), which guarantees >= 90 % marginal coverage
   for exchangeable footprints. Its coverage is checked cross-conformally (Q from the other
   folds, coverage on the held-out fold).
4. **Map** — point estimate and band on the 30 m grid, on the module 01 forest mask; COG
   ``m06/agb_<year>.tif`` (int16, Mg/ha x 10): AGB, lower, upper. The per-pixel band is a
   prediction interval for one GEDI footprint; it is NOT an interval for an area mean.
5. **Area means** — the interval of a mean over an area of about one 10 km block comes from the
   block-CV errors of block means e_b = mean(pred) - mean(GEDI): [m - q95(e), m - q05(e)]. The
   pilot total uses Monte Carlo (§7.7, N = ``monte_carlo_draws``): forest area ~ Normal(A, SE_A)
   from the module 01 reference sample, mean ~ m - e* with e* resampled from the block errors.

Carbon in the API/UI uses C = AGB x CF (CF = ``carbon_fraction``, §7.7). Below-ground biomass
needs a sourced root:shoot ratio R (``root_shoot_ratio``) and is not computed until set.

Usage::

    python -m pipelines.models.m06_agb
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import ee
import joblib
import numpy as np
import pandas as pd
import rasterio
from sklearn.model_selection import GroupKFold
from xgboost import XGBRegressor

from pipelines.common.config import REPO_ROOT, data_dir, load_config, load_datasets, reference_dir
from pipelines.gee.download import download
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog
from pipelines.models import registry
from pipelines.models.m01_gee import n_obs_min, s2_feature_image, s2_feature_names, s2_features_at
from pipelines.models.m01_predict import FETCH_NODATA, chunk_px
from pipelines.models.m01_train import block_ids, git_commit
from pipelines.models.m03_features import aoi_grid

log = logging.getLogger("m06_agb")

MODEL_NAME = "m06_xgb_agb"
MODEL_VERSION = "v1"
I16_NODATA = -32768
BATCH = 500
GEDI_L4A = "LARSE/GEDI/GEDI04_A_002_MONTHLY"


def _cfg() -> dict[str, Any]:
    cfg: dict[str, Any] = load_config()["m06_carbon"]
    return cfg


def gedi_image(region: ee.Geometry) -> ee.Image:
    """Quality-filtered GEDI L4A ``agbd`` / ``agbd_se`` on stable forest (latest shot on top)."""
    cfg = _cfg()
    q = cfg["quality"]
    start, end = (str(d) for d in cfg["gedi_dates"])

    def keep(img: ee.Image) -> ee.Image:
        ok = (
            img.select("l4_quality_flag")
            .eq(int(q["l4_quality_flag"]))
            .And(img.select("degrade_flag").eq(int(q["degrade_flag"])))
            .And(img.select("leaf_off_flag").eq(int(q["leaf_off_flag"])))
        )
        return img.select(["agbd", "agbd_se"]).updateMask(ok)

    shots = ee.ImageCollection(GEDI_L4A).filterBounds(region).filterDate(start, end).map(keep)
    return shots.mosaic().updateMask(stable_forest(region))


def stable_forest(region: ee.Geometry) -> ee.Image:
    """Hansen forest (treecover2000 >= 10) without loss or MCD64A1 burn in ``stable_years``."""
    ds = load_datasets()
    y0, y1 = (int(y) for y in _cfg()["stable_years"])
    tc_min = int(load_config()["m03_risk"]["forest_treecover_min"])
    hansen = ee.Image(str(ds["hansen_gfc"]["gee_id"]))
    loss = hansen.select("lossyear").unmask(0)
    no_loss = loss.eq(0).Or(loss.add(2000).lt(y0))
    burned = (
        ee.ImageCollection(str(ds["modis_burned_area"]["gee_id"]))
        .filterBounds(region)
        .filterDate(f"{y0}-01-01", f"{y1 + 1}-01-01")
        .select("BurnDate")
        .max()
        .unmask(0)
        .gt(0)
    )
    return hansen.select("treecover2000").gte(tc_min).And(no_loss).And(burned.Not())


def sample_footprints(seed: int) -> pd.DataFrame:
    """GEDI footprints with AGBD and the 43 module 01 features (cached CSV)."""
    root = reference_dir() / "m06"
    root.mkdir(parents=True, exist_ok=True)
    out = root / f"footprints_seed{seed}.csv"
    if out.exists():
        return pd.read_csv(out)
    region = aoi_geometry()
    gedi = gedi_image(region)
    pts = (
        gedi.select("agbd")
        .mask()
        .rename("c")
        .selfMask()
        .toInt()
        .stratifiedSample(
            numPoints=int(_cfg()["max_footprints"]),
            classBand="c",
            region=region,
            scale=25,
            seed=seed,
            geometries=True,
            tileScale=16,
        )
    )
    year = int(load_config()["m01_mapping"]["feature_year"])
    feats = s2_feature_names()
    parts = []
    n = int(pts.size().getInfo())
    log.info("GEDI footprints: %d", n)
    plist = pts.toList(n)
    for i in range(0, n, BATCH):
        path = root / f"batch_seed{seed}_{i:06d}.csv"
        if not path.exists():
            chunk = ee.FeatureCollection(plist.slice(i, i + BATCH)).map(
                lambda f: f.set(
                    {
                        "lon": f.geometry().coordinates().get(0),
                        "lat": f.geometry().coordinates().get(1),
                    }
                )
            )
            with_gedi = gedi.sampleRegions(collection=chunk, scale=25, tileScale=4, geometries=True)
            with_x = s2_features_at(with_gedi, region, year)
            got = ee.data.computeFeatures({"expression": with_x, "fileFormat": "PANDAS_DATAFRAME"})
            keep = ["lon", "lat", "agbd", "agbd_se", *feats]
            got[[c for c in keep if c in got.columns]].to_csv(path, index=False)
            log.info("batch %d-%d", i, i + BATCH)
        parts.append(pd.read_csv(path))
    df = pd.concat(parts, ignore_index=True).dropna(subset=["agbd", *feats])
    df.to_csv(out, index=False)
    return df


def make_model(
    params: dict[str, Any], seed: int, quantiles: list[float] | None = None
) -> XGBRegressor:
    """Squared-error (point) or multi-quantile (band) XGBoost regressor."""
    if quantiles is None:
        return XGBRegressor(
            objective="reg:squarederror", tree_method="hist", random_state=seed, n_jobs=-1, **params
        )
    return XGBRegressor(
        objective="reg:quantileerror",
        quantile_alpha=np.array(quantiles),
        tree_method="hist",
        random_state=seed,
        n_jobs=-1,
        **params,
    )


def regression_metrics(y: np.ndarray, pred: np.ndarray) -> dict[str, float]:
    """R², RMSE, rRMSE (RMSE / mean observed) and bias (mean prediction - observation)."""
    resid = pred - y
    rmse = float(np.sqrt(np.mean(resid**2)))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    return {
        "r2": 1.0 - float(np.sum(resid**2)) / ss_tot if ss_tot else float("nan"),
        "rmse": rmse,
        "rrmse": rmse / float(y.mean()) if y.mean() else float("nan"),
        "bias": float(resid.mean()),
    }


def cqr_scores(y: np.ndarray, band: np.ndarray) -> np.ndarray:
    """CQR conformity scores E_i = max(lower_i - y_i, y_i - upper_i) (Romano et al. 2019)."""
    return np.maximum(band[:, 0] - y, y - band[:, 1])


def conformal_quantile(scores: np.ndarray, alpha: float) -> float:
    """The ceil((1 - alpha)(n + 1))-th smallest score; +inf when n is too small."""
    n = int(scores.size)
    k = int(np.ceil((1.0 - alpha) * (n + 1)))
    if k > n:
        return float("inf")
    return float(np.sort(scores)[k - 1])


def cross_conformal_coverage(scores: np.ndarray, folds: np.ndarray, alpha: float) -> float:
    """Share of samples inside the band widened by Q computed from the other folds only."""
    covered = np.zeros(scores.size, dtype=bool)
    for f in np.unique(folds):
        held = folds == f
        covered[held] = scores[held] <= conformal_quantile(scores[~held], alpha)
    return float(covered.mean())


def cross_validate(df: pd.DataFrame, feats: list[str], seed: int) -> dict[str, Any]:
    """10 km block CV of the point model, conformalized band coverage, block-mean errors (§8)."""
    cfg = load_config()
    params = dict(_cfg()["xgb"])
    lo, hi = (float(q) for q in _cfg()["interval"])
    crs = str(cfg["crs"]["storage_utm_khentii"])
    groups = block_ids(
        df["lon"].to_numpy(),
        df["lat"].to_numpy(),
        crs,
        float(cfg["validation"]["block_size_km"]) * 1000,
    )
    x, y = df[feats].to_numpy(), df["agbd"].to_numpy()
    pred = np.zeros_like(y)
    band = np.zeros((len(y), 2))
    folds = np.zeros(len(y), dtype=int)
    splitter = GroupKFold(n_splits=int(cfg["validation"]["cv_folds"]))
    for k, (tr, te) in enumerate(splitter.split(x, y, groups)):
        pred[te] = make_model(params, seed).fit(x[tr], y[tr]).predict(x[te])
        band[te] = make_model(params, seed, [lo, hi]).fit(x[tr], y[tr]).predict(x[te])
        folds[te] = k
    band = np.sort(band, axis=1)  # guard against quantile crossing
    inside = (y >= band[:, 0]) & (y <= band[:, 1])
    alpha = 1.0 - (hi - lo)
    scores = cqr_scores(y, band)
    q_conformal = conformal_quantile(scores, alpha)
    # Area-level skill: block means of predictions vs block means of GEDI footprints.
    min_n = int(_cfg()["block_min_footprints"])
    blk = (
        pd.DataFrame({"g": groups, "y": y, "p": pred})
        .groupby("g")
        .agg(n=("y", "size"), y=("y", "mean"), p=("p", "mean"))
    )
    blk = blk[blk["n"] >= min_n]
    errors = (blk["p"] - blk["y"]).to_numpy()
    block_level = {
        **regression_metrics(blk["y"].to_numpy(), blk["p"].to_numpy()),
        "blocks": len(blk),
        "min_footprints": min_n,
        "error_quantiles_mg_ha": [
            float(np.quantile(errors, alpha / 2)),
            float(np.quantile(errors, 1 - alpha / 2)),
        ],
        "errors_mg_ha": [round(float(e), 3) for e in errors],
    }
    return {
        "block_means": block_level,
        **regression_metrics(y, pred),
        "interval_coverage_quantile_only": float(inside.mean()),
        "conformal_q_mg_ha": q_conformal,
        "interval_coverage": cross_conformal_coverage(scores, folds, alpha),
        "nominal_coverage": hi - lo,
        "n": len(y),
        "blocks": len(set(groups)),
        "mean_observed": float(y.mean()),
    }


def predict_map(
    point: XGBRegressor, band: XGBRegressor, feats: list[str], q_conformal: float
) -> tuple[np.ndarray, Any]:
    """AGB and the conformalized band (Mg/ha x 10, int16) on the 30 m grid (cached features)."""
    region = aoi_geometry()
    year = int(load_config()["m01_mapping"]["feature_year"])
    grid = aoi_grid()
    image = s2_feature_image(region, year).addBands(n_obs_min(region, year)).clip(region)

    def encode(arr: np.ndarray) -> np.ndarray:
        x = arr[:-1]
        valid = np.all(x != FETCH_NODATA, axis=0) & np.all(np.isfinite(x), axis=0)
        out = np.full((3, *x.shape[1:]), I16_NODATA, dtype=np.int16)
        if valid.any():
            rows = x[:, valid].T
            agb = np.clip(point.predict(rows), 0, None)
            q = np.sort(band.predict(rows), axis=1)
            lower = np.clip(q[:, 0] - q_conformal, 0, None)
            upper = q[:, 1] + q_conformal
            out[0][valid] = np.round(agb * 10).astype(np.int16)
            out[1][valid] = np.round(np.minimum(lower, agb) * 10).astype(np.int16)
            out[2][valid] = np.round(np.clip(np.maximum(upper, agb), 0, 3276) * 10).astype(np.int16)
        return out

    out = download(
        image,
        grid,
        [*feats, "n_obs_min"],
        dtype="int16",
        nodata=FETCH_NODATA,
        chunk_px=chunk_px(len(feats) + 1),
        workers=4,
        encode=encode,
        out_fill=I16_NODATA,
        out_bands=3,
    )
    with rasterio.open(cog_dir() / "m01" / f"forest_{year}.tif") as src:
        forest = src.read(1) == 1
    out[:, ~forest] = I16_NODATA
    return out, grid


def pilot_totals(mean_agb: float, block_errors: np.ndarray, cf: float, seed: int) -> dict[str, Any]:
    """Monte Carlo (§7.7) total AGB and carbon of the pilot forest: median and 5-95 %.

    Forest area ~ Normal(A, SE_A) from the module 01 reference sample (Olofsson 2014); the
    forest mean AGB ~ m - e* with e* resampled from the block-mean CV errors. CF is fixed
    (§7.7); BGB is excluded until R is sourced. Empty when the reference sample is missing.
    """
    year = int(load_config()["m01_mapping"]["feature_year"])
    path = reference_dir() / "m01" / f"reference_{year}" / "accuracy.json"
    acc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not acc.get("complete"):
        return {}
    n_draws = int(_cfg()["monte_carlo_draws"])
    rng = np.random.default_rng(seed)
    area = float(acc["forest_area_ha"])
    se_area = (float(acc["forest_area_ci95_ha"][1]) - area) / 1.96
    areas = rng.normal(area, se_area, n_draws)
    means = mean_agb - rng.choice(block_errors, n_draws, replace=True)
    totals = np.clip(areas, 0, None) * np.clip(means, 0, None)
    q05, q50, q95 = (float(v) for v in np.percentile(totals, [5, 50, 95]))
    return {
        "monte_carlo_draws": n_draws,
        "total_agb_mg": round(q50),
        "total_agb_interval_mg": [round(q05), round(q95)],
        "total_carbon_t": round(q50 * cf),
        "total_carbon_interval_t": [round(q05 * cf), round(q95 * cf)],
        "forest_area_ha": area,
    }


def main() -> None:
    """Sample, validate, fit, map and register module 06 AGB."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    cfg = load_config()
    seed = int(cfg["validation"]["random_seed"])
    params = dict(_cfg()["xgb"])
    lo, hi = (float(q) for q in _cfg()["interval"])
    feats = s2_feature_names()
    df = sample_footprints(seed)
    cv = cross_validate(df, feats, seed)
    log.info("block CV: %s", cv)
    x, y = df[feats].to_numpy(), df["agbd"].to_numpy()
    point = make_model(params, seed).fit(x, y)
    band = make_model(params, seed, [lo, hi]).fit(x, y)
    bundle = data_dir() / "models" / f"{MODEL_NAME}_{MODEL_VERSION}.joblib"
    bundle.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"point": point, "band": band, "features": feats}, bundle)
    out, grid = predict_map(point, band, feats, float(cv["conformal_q_mg_ha"]))
    forest = out[0] != I16_NODATA
    agb = out[0][forest] / 10.0
    cf = float(_cfg()["carbon_fraction"])
    mean_agb = float(agb.mean())
    e_lo, e_hi = cv["block_means"]["error_quantiles_mg_ha"]
    stats: dict[str, Any] = {
        "forest_pixels": int(forest.sum()),
        "mean_agb_mg_ha": round(mean_agb, 1),
        # 90 % interval of an area mean (~10 km block scale) from block-CV errors (module doc 5).
        "mean_agb_interval_mg_ha": [round(mean_agb - e_hi, 1), round(mean_agb - e_lo, 1)],
        "area_mean_error_quantiles_mg_ha": [round(e_lo, 2), round(e_hi, 2)],
        "conformal_q_mg_ha": round(float(cv["conformal_q_mg_ha"]), 2),
        **pilot_totals(mean_agb, np.asarray(cv["block_means"]["errors_mg_ha"]), cf, seed),
        "p99_agb_mg_ha": round(float(np.percentile(agb, 99)), 1),
    }
    year = int(cfg["m01_mapping"]["feature_year"])
    rel = f"m06/agb_{year}.tif"
    dest = write_cog(
        out,
        grid.transform,
        grid.crs,
        cog_dir() / rel,
        nodata=I16_NODATA,
        band_names=["agb_mg_ha_x10", "agb_q05_x10", "agb_q95_x10"],
        overview_resampling="average",
        tags={"model": f"{MODEL_NAME} {MODEL_VERSION}", "year": str(year)},
    )
    s2 = load_datasets()["sentinel2_l2a"]
    vmax = int(np.ceil(float(np.percentile(agb, 99)) / 10.0) * 10)
    update_manifest(
        [
            LayerRecord(
                module="m06",
                slug="biomass",
                title_mn=f"Газар дээрх биомасс, {year} (GEDI + S2, 30 м)",
                title_en=f"Above-ground biomass, {year} (GEDI + S2, 30 m)",
                unit="Mg/ha",
                cog_path=f"/data/cog/{rel}",
                dataset_version=f"{MODEL_NAME} {MODEL_VERSION}; GEDI04_A_002; S2 L2A 2025",
                source_attribution="GEDI L4A (Dubayah et al., NASA/UMD); "
                + str(s2["attribution"]).replace("{year}", str(year)),
                license="NASA open data; " + str(s2["license"]),
                palette="viridis",
                legend_json={
                    "type": "ramp",
                    "colormap": "viridis",
                    "bidx": 1,
                    "rescale": [0, vmax * 10],
                    "scale_factor": 0.1,
                    "label_min": "0",
                    "label_max": f"{vmax} Mg/га",
                    "temporal": "static",
                    "carbon_fraction": cf,
                    **stats,
                },
                year=year,
                date_start=str(_cfg()["gedi_dates"][0]),
                date_end=str(_cfg()["gedi_dates"][1]),
                sha256=sha256_file(dest),
            )
        ]
    )
    report = {
        "model": MODEL_NAME,
        "version": MODEL_VERSION,
        "trained_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "random_seed": seed,
        "features": feats,
        "footprints": len(df),
        "xgb_params": params,
        "interval": [lo, hi],
        "block_cv": cv,
        "map": stats,
        "carbon_fraction": cf,
        "root_shoot_ratio": _cfg()["root_shoot_ratio"],
    }
    (reference_dir() / "m06" / "metrics.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    write_model_card(report)
    registry.upsert("m06", MODEL_NAME, MODEL_VERSION, report)
    print(json.dumps({"block_cv": cv, "map": stats}, indent=2))


def write_model_card(report: dict[str, Any]) -> Path:
    """docs/model_cards/m06.md (§9.4)."""
    cv = report["block_cv"]
    m = report["map"]
    lines = [
        f"# Загварын карт — {report['model']} {report['version']}",
        "",
        "## Зорилго",
        "Газар дээрх биомасс (AGB, Mg/га) ба түүний нүүрстөрөгч (C = AGB × CF, CF = 0.47; §7.7).",
        "Газар доорх биомасс (BGB = R × AGB) R-ийн эх сурвалж тогтоогдох хүртэл тооцоогүй.",
        "",
        "## Өгөгдөл",
        f"- GEDI L4A ({GEDI_L4A}) цэг, {report['footprints']:,} ширхэг, туршилтын бүс;",
        "  шүүлт: l4_quality_flag = 1, degrade_flag = 0, навчтай үе; 2019–2025 онд хорогдол,",
        "  түймэргүй тогтвортой ой (Hansen, MCD64A1).",
        "- Шинж: модуль 01-ийн 43 шинж (S2 2025 оны 3 улирал + GLO-30 рельеф).",
        f"- Seed {report['random_seed']}, git {report['git_commit']},"
        f" сургасан {report['trained_at']}.",
        "",
        "## Арга",
        "XGBoost регресс (squared error) — цэгэн утга; олон-квантиль XGBoost — 5–95% зурвас,",
        "CQR-ээр (Romano et al. 2019) Q-аар өргөсгөсөн: хамрах хувь ≥ 90% (солилцох нөхцөлд).",
        f"Параметр: {report['xgb_params']}.",
        "",
        "## Хэмжуур (10 км блок CV)",
        f"- R² {cv['r2']:.2f}, RMSE {cv['rmse']:.1f} Mg/га, rRMSE {cv['rrmse']:.0%},"
        f" bias {cv['bias']:+.1f} Mg/га (дундаж ажиглалт {cv['mean_observed']:.1f} Mg/га,"
        f" n = {cv['n']:,}).",
        f"- 90% зурвасны хамрах хувь: зөвхөн квантиль регресс"
        f" {cv['interval_coverage_quantile_only']:.1%}; CQR-ийн дараа (cross-conformal)"
        f" {cv['interval_coverage']:.1%}, Q = {cv['conformal_q_mg_ha']:.1f} Mg/га"
        f" (нэрлэсэн {cv['nominal_coverage']:.0%}).",
        f"- 10 км блокийн дундаж (≥ {cv['block_means']['min_footprints']} цэгтэй"
        f" {cv['block_means']['blocks']} блок): R² {cv['block_means']['r2']:.2f},"
        f" RMSE {cv['block_means']['rmse']:.1f} Mg/га,"
        f" bias {cv['block_means']['bias']:+.1f} Mg/га —"
        " талбайн дундаж, нийт нөөцийн түвшний алдаа.",
        "",
        "## Газрын зураг (туршилтын бүс, модуль 01-ийн ойн маск)",
        f"- Дундаж AGB {m['mean_agb_mg_ha']} Mg/га; 10 км блокийн түвшний 90% зурвас"
        f" {m['mean_agb_interval_mg_ha'][0]}–{m['mean_agb_interval_mg_ha'][1]} Mg/га"
        " (блок дунджийн CV алдааны 5–95 персентил).",
        *(
            [
                f"- Нийт AGB (Monte Carlo, N = {m['monte_carlo_draws']:,}; ойн талбай Olofsson"
                f" CI-аар): {m['total_agb_mg'] / 1e6:.1f} сая Mg"
                f" ({m['total_agb_interval_mg'][0] / 1e6:.1f}–"
                f"{m['total_agb_interval_mg'][1] / 1e6:.1f}); нүүрстөрөгч"
                f" {m['total_carbon_t'] / 1e6:.1f} сая t C"
                f" ({m['total_carbon_interval_t'][0] / 1e6:.1f}–"
                f"{m['total_carbon_interval_t'][1] / 1e6:.1f}).",
            ]
            if "total_agb_mg" in m
            else []
        ),
        "- Пикселийн зурвас нь нэг GEDI цэгийн таамаглалын зурвас; бүсийн дунджийн зурвас биш.",
        "",
        "## Хязгаарлалт",
        "- GEDI L4A нь өөрөө загварын үнэлгээ (газар дээрх тооллогоор шалгаагүй); энэ загвар",
        "  түүнийг S2-оор өргөтгөнө — хоёр шатны алдаа нэмэгдэнэ. Тооллогын (FAO Microdata)",
        "  талбайгаар засна.",
        "- GEDI 51.6°N-ээс хойш байхгүй; туршилтын бүс 47.7–49.5°N тул бүрэн хамрагдсан.",
        "- Бүсийн дунджийн зурвас ~10 км блокийн (100 км²) хэмжээнд тохируулсан: том бүсэд",
        "  консерватив, 100 км²-ээс жижиг бүсэд бүрэн хамрахгүй байж болно.",
        "- S2 2025 ба GEDI 2019–2025 хугацааны зөрүүг тогтвортой ойгоор хязгаарласан.",
        "",
        "## Хэрэглэж болохгүй нөхцөл",
        "- Нүүрстөрөгчийн кредит, албан ёсны тайланд шууд ашиглахгүй.",
        "",
    ]
    path = REPO_ROOT / "docs" / "model_cards" / "m06.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


if __name__ == "__main__":
    main()
