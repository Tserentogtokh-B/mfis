"""Module 06 above-ground biomass from GEDI L4A + Sentinel-2 + terrain (CLAUDE.md §7.7, §8).

1. **Footprints** — GEDI L4A monthly rasters (``LARSE/GEDI/GEDI04_A_002_MONTHLY``) inside the
   pilot AOI, filtered by ``m06_carbon.quality`` (good L4 quality, not degraded, leaf-on) and
   kept only where the forest was stable over ``stable_years`` (no Hansen loss, no MCD64A1
   burn). Up to ``max_footprints`` random footprints (``stratifiedSample``, 25 m).
2. **Features** — the module 01 stack (S2 2025 three seasons + terrain, 43 bands) at the
   footprints (30 m), identical to the cached 30 m map download.
3. **Model** — XGBoost regression of AGBD (Mg/ha); 10 km block ``GroupKFold`` (§8): R², RMSE,
   rRMSE, bias; a multi-quantile XGBoost gives the 90 % band and its CV coverage.
4. **Map** — point estimate and band on the 30 m grid, on the module 01 forest mask; COG
   ``m06/agb_<year>.tif`` (int16, Mg/ha x 10): AGB, lower, upper.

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
from pipelines.models.m01_gee import feature_image, feature_names, features_at, n_obs_min
from pipelines.models.m01_predict import CHUNK_PX, FETCH_NODATA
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
    feats = feature_names()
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
            with_x = features_at(with_gedi, region, year)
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


def cross_validate(df: pd.DataFrame, feats: list[str], seed: int) -> dict[str, Any]:
    """10 km block CV of the point model and band coverage of the quantile model (§8)."""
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
    for tr, te in GroupKFold(n_splits=int(cfg["validation"]["cv_folds"])).split(x, y, groups):
        pred[te] = make_model(params, seed).fit(x[tr], y[tr]).predict(x[te])
        band[te] = make_model(params, seed, [lo, hi]).fit(x[tr], y[tr]).predict(x[te])
    inside = (y >= band[:, 0]) & (y <= band[:, 1])
    # Area-level skill: block means of predictions vs block means of GEDI footprints.
    min_n = int(_cfg()["block_min_footprints"])
    blk = (
        pd.DataFrame({"g": groups, "y": y, "p": pred})
        .groupby("g")
        .agg(n=("y", "size"), y=("y", "mean"), p=("p", "mean"))
    )
    blk = blk[blk["n"] >= min_n]
    block_level = {
        **regression_metrics(blk["y"].to_numpy(), blk["p"].to_numpy()),
        "blocks": len(blk),
        "min_footprints": min_n,
    }
    return {
        "block_means": block_level,
        **regression_metrics(y, pred),
        "interval_coverage": float(inside.mean()),
        "nominal_coverage": hi - lo,
        "n": len(y),
        "blocks": len(set(groups)),
        "mean_observed": float(y.mean()),
    }


def predict_map(
    point: XGBRegressor, band: XGBRegressor, feats: list[str]
) -> tuple[np.ndarray, Any]:
    """AGB, lower, upper (Mg/ha x 10, int16) on the 30 m grid, from the cached m01 features."""
    region = aoi_geometry()
    year = int(load_config()["m01_mapping"]["feature_year"])
    grid = aoi_grid()
    image = feature_image(region, year).addBands(n_obs_min(region, year)).clip(region)

    def encode(arr: np.ndarray) -> np.ndarray:
        x = arr[:-1]
        valid = np.all(x != FETCH_NODATA, axis=0) & np.all(np.isfinite(x), axis=0)
        out = np.full((3, *x.shape[1:]), I16_NODATA, dtype=np.int16)
        if valid.any():
            rows = x[:, valid].T
            agb = np.clip(point.predict(rows), 0, None)
            q = np.clip(band.predict(rows), 0, None)
            out[0][valid] = np.round(agb * 10).astype(np.int16)
            out[1][valid] = np.round(np.minimum(q[:, 0], agb) * 10).astype(np.int16)
            out[2][valid] = np.round(np.maximum(q[:, 1], agb) * 10).astype(np.int16)
        return out

    out = download(
        image,
        grid,
        [*feats, "n_obs_min"],
        dtype="int16",
        nodata=FETCH_NODATA,
        chunk_px=CHUNK_PX,
        workers=4,
        encode=encode,
        out_fill=I16_NODATA,
        out_bands=3,
    )
    with rasterio.open(cog_dir() / "m01" / f"forest_{year}.tif") as src:
        forest = src.read(1) == 1
    out[:, ~forest] = I16_NODATA
    return out, grid


def main() -> None:
    """Sample, validate, fit, map and register module 06 AGB."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    cfg = load_config()
    seed = int(cfg["validation"]["random_seed"])
    params = dict(_cfg()["xgb"])
    lo, hi = (float(q) for q in _cfg()["interval"])
    feats = feature_names()
    df = sample_footprints(seed)
    cv = cross_validate(df, feats, seed)
    log.info("block CV: %s", cv)
    x, y = df[feats].to_numpy(), df["agbd"].to_numpy()
    point = make_model(params, seed).fit(x, y)
    band = make_model(params, seed, [lo, hi]).fit(x, y)
    bundle = data_dir() / "models" / f"{MODEL_NAME}_{MODEL_VERSION}.joblib"
    bundle.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"point": point, "band": band, "features": feats}, bundle)
    out, grid = predict_map(point, band, feats)
    forest = out[0] != I16_NODATA
    agb = out[0][forest] / 10.0
    pixel_ha = grid.scale**2 / 10_000
    cf = float(_cfg()["carbon_fraction"])
    stats: dict[str, Any] = {
        "forest_pixels": int(forest.sum()),
        "mean_agb_mg_ha": round(float(agb.mean()), 1),
        "mean_lower_mg_ha": round(float((out[1][forest] / 10.0).mean()), 1),
        "mean_upper_mg_ha": round(float((out[2][forest] / 10.0).mean()), 1),
        "total_agb_mg": round(float(agb.sum() * pixel_ha)),
        "total_band_mg": [
            round(float((out[1][forest] / 10.0).sum() * pixel_ha)),
            round(float((out[2][forest] / 10.0).sum() * pixel_ha)),
        ],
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
        "XGBoost регресс (squared error) — цэгэн утга; олон-квантиль XGBoost — 90% зурвас.",
        f"Параметр: {report['xgb_params']}.",
        "",
        "## Хэмжуур (10 км блок CV)",
        f"- R² {cv['r2']:.2f}, RMSE {cv['rmse']:.1f} Mg/га, rRMSE {cv['rrmse']:.0%},"
        f" bias {cv['bias']:+.1f} Mg/га (дундаж ажиглалт {cv['mean_observed']:.1f} Mg/га,"
        f" n = {cv['n']:,}).",
        f"- 90% зурвасны хамрах хувь {cv['interval_coverage']:.0%}"
        f" (нэрлэсэн {cv['nominal_coverage']:.0%}).",
        f"- 10 км блокийн дундаж (≥ {cv['block_means']['min_footprints']} цэгтэй"
        f" {cv['block_means']['blocks']} блок): R² {cv['block_means']['r2']:.2f},"
        f" RMSE {cv['block_means']['rmse']:.1f} Mg/га,"
        f" bias {cv['block_means']['bias']:+.1f} Mg/га —"
        " талбайн дундаж, нийт нөөцийн түвшний алдаа.",
        "",
        "## Газрын зураг (туршилтын бүс, модуль 01-ийн ойн маск)",
        f"- Дундаж AGB {m['mean_agb_mg_ha']} Mg/га (5–95%-ийн зурвасны дундаж"
        f" {m['mean_lower_mg_ha']}–{m['mean_upper_mg_ha']}).",
        "",
        "## Хязгаарлалт",
        "- GEDI L4A нь өөрөө загварын үнэлгээ (газар дээрх тооллогоор шалгаагүй); энэ загвар",
        "  түүнийг S2-оор өргөтгөнө — хоёр шатны алдаа нэмэгдэнэ. Тооллогын (FAO Microdata)",
        "  талбайгаар засна.",
        "- GEDI 51.6°N-ээс хойш байхгүй; туршилтын бүс 47.7–49.5°N тул бүрэн хамрагдсан.",
        "- Зурвасны нийлбэр (бүсийн нийт) нь алдаа бүрэн хамааралтай гэж үзсэн өргөн хязгаар.",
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
