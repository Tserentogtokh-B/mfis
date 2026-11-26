"""Module 03 fire-susceptibility map for ``m03_risk.map_year`` on the 30 m AOI grid (§7.4).

Features: the same Earth Engine feature image as the training samples
(``m03_region.feature_image`` for ``map_year``, cached 30 m chunks) plus the pilot OSM
distances (``data/features/access_osm.tif``). Only forest pixels in ``map_year``
(``forest_frame``) inside the pilot AOI are scored with the trained XGBoost model.

Classes: ``risk_classes`` quantiles of the model score over those forest pixels (1 = "Маш
бага" ... 5 = "Маш өндөр"; isotonic calibration is monotone, so the ranking is the same).
Each class covers ~20 % of the forest; the legend also reports which share of the
temporal-holdout fire detections (scored with their own year's features) falls in each class.

Output COG ``m03/fire_susceptibility_<year>.tif`` (uint8, nodata 255): band 1 class 1-5,
band 2 calibrated probability x 100 (relative to the 1:3 design).

Usage::

    python -m pipelines.models.m03_predict
"""

from __future__ import annotations

import json
import logging
from typing import Any

import joblib
import numpy as np
import pandas as pd
import rasterio
from xgboost import DMatrix

from pipelines.common.config import data_dir, load_config, load_datasets, reference_dir
from pipelines.gee.download import download
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog
from pipelines.layers.s2_layers import aoi_mask
from pipelines.models.m03_features import aoi_grid, forest_frame, hansen_on_grid
from pipelines.models.m03_region import FEATURES, GEE_FEATURES, LABELS_MN, SAMPLES_NAME
from pipelines.models.m03_region import feature_image as region_feature_image
from pipelines.models.m03_train import MODEL_NAME, MODEL_VERSION, map_publishable

log = logging.getLogger("m03_predict")

FETCH_NODATA = -9999.0
U8_NODATA = 255
ROWS_PER_BATCH = 1_000_000
SHAP_PIXELS = 20_000


def load_bundle() -> dict[str, Any]:
    """Model, calibrator and feature order written by ``m03_train``."""
    path = data_dir() / "models" / f"{MODEL_NAME}_{MODEL_VERSION}.joblib"
    # Trusted: written by our own m03_train run into git-ignored data/models (never downloaded).
    bundle: dict[str, Any] = joblib.load(path)
    if not set(bundle["features"]) <= set(FEATURES):
        msg = "model features are not a subset of m03_region.FEATURES; retrain m03"
        raise RuntimeError(msg)
    return bundle


def quantile_classes(score: np.ndarray, breaks: np.ndarray) -> np.ndarray:
    """Class 1..k from interior quantile ``breaks`` (length k-1)."""
    return (np.searchsorted(breaks, score, side="right") + 1).astype(np.uint8)


def class_capture(classes: np.ndarray, k: int) -> list[float]:
    """Share of samples falling in each class 1..k."""
    if classes.size == 0:
        return [0.0] * k
    return [round(float(np.mean(classes == c)), 4) for c in range(1, k + 1)]


def main() -> None:
    """Score forest pixels, write the class COG and register the layer."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    cfg = load_config()
    mcfg = cfg["m03_risk"]
    year = int(mcfg["map_year"])
    k = int(mcfg["risk_classes"])
    grid = aoi_grid()
    metrics = json.loads((reference_dir() / "m03" / "metrics.json").read_text(encoding="utf-8"))
    if not map_publishable(metrics):
        log.warning(
            "holdout ROC-AUC %.3f (95%% CI %s) is not above chance: map not published",
            metrics["temporal_holdout"]["roc_auc"],
            metrics["temporal_holdout"]["ci95"]["roc_auc"],
        )
        return
    bundle = load_bundle()
    model, calibrator = bundle["model"], bundle["calibrator"]
    feats: list[str] = list(bundle["features"])

    gee = download(
        region_feature_image(aoi_geometry(), year).clip(aoi_geometry()),
        grid,
        GEE_FEATURES,
        dtype="float32",
        nodata=FETCH_NODATA,
        chunk_px=768,  # 9 bands: 1024 px exceeded the 48 MB request limit
        workers=4,
    )
    gee[gee == FETCH_NODATA] = np.nan
    with rasterio.open(data_dir() / "features" / "access_osm.tif") as src:
        access = src.read().astype(np.float32)
    inside = aoi_mask(grid.transform, grid.height, grid.width, grid.crs)
    forest = forest_frame(hansen_on_grid("treecover2000"), hansen_on_grid("lossyear"), year)
    stack = np.concatenate([gee, access])[[FEATURES.index(f) for f in feats]]
    del gee, access
    target = inside & forest & np.all(np.isfinite(stack), axis=0)
    flat = np.flatnonzero(target)
    log.info("scoring %d forest pixels", flat.size)
    x_all = stack.reshape(len(feats), -1)
    raw = np.empty(flat.size, dtype=np.float32)
    for i in range(0, flat.size, ROWS_PER_BATCH):
        idx = flat[i : i + ROWS_PER_BATCH]
        x = pd.DataFrame(x_all[:, idx].T, columns=feats)
        raw[i : i + ROWS_PER_BATCH] = model.predict_proba(x)[:, 1]
    breaks = np.quantile(raw, np.linspace(0, 1, k + 1)[1:-1])
    cal = calibrator.predict(raw)

    out = np.full((2, grid.height, grid.width), U8_NODATA, dtype=np.uint8)
    out[0].flat[flat] = quantile_classes(raw, breaks)
    out[1].flat[flat] = np.round(np.clip(cal, 0, 1) * 100).astype(np.uint8)

    samples = pd.read_csv(
        reference_dir() / "m03" / f"{SAMPLES_NAME}_seed{int(cfg['validation']['random_seed'])}.csv"
    ).dropna(subset=feats)
    s0, s1 = (int(v) for v in mcfg["test_years"])
    test_pos = samples[
        (samples["label"] == 1) & samples["year"].between(s0, s1) & samples["in_pilot"]
    ]
    test_cls = quantile_classes(model.predict_proba(test_pos[feats])[:, 1], breaks)
    cls_flat = out[0].flat[flat]
    class_stats = [
        {
            "class": c,
            "forest_share": round(float(np.mean(cls_flat == c)), 4),
            "mean_probability": round(float(np.mean(cal[cls_flat == c])), 4),
        }
        for c in range(1, k + 1)
    ]
    capture = class_capture(test_cls, k)
    for st, share in zip(class_stats, capture, strict=True):
        st["holdout_fire_share"] = share

    rng = np.random.default_rng(int(cfg["validation"]["random_seed"]))
    sub = rng.choice(flat.size, size=min(SHAP_PIXELS, flat.size), replace=False)
    x_sub = pd.DataFrame(x_all[:, flat[sub]].T, columns=feats)
    contrib = model.get_booster().predict(DMatrix(x_sub), pred_contribs=True)[:, :-1]
    mean_contrib = contrib.mean(axis=0)
    order = np.argsort(np.abs(mean_contrib))[::-1][:3]
    aoi_drivers = [
        {
            "feature": feats[i],
            "label_mn": LABELS_MN[feats[i]],
            "mean_shap": round(float(mean_contrib[i]), 4),
            "aoi_mean_value": round(float(np.mean(x_sub[feats[i]])), 3),
        }
        for i in order
    ]

    rel = f"m03/fire_susceptibility_{year}.tif"
    dest = write_cog(
        out,
        grid.transform,
        grid.crs,
        cog_dir() / rel,
        nodata=U8_NODATA,
        band_names=["susceptibility_class", "probability_pct"],
        tags={"model": f"{MODEL_NAME} {MODEL_VERSION}", "year": str(year)},
    )
    ds = load_datasets()
    attribution = "; ".join(
        str(ds[key]["attribution"]).replace("{year}", str(year - 1))
        for key in ("firms_viirs", "era5_land", "copernicus_dem_glo30", "hansen_gfc", "osm")
        if key in ds and "attribution" in ds[key]
    )
    record = LayerRecord(
        module="m03",
        slug="fire-susceptibility",
        title_mn=f"Түймрийн мэдрэмтгий байдал, {year} (XGBoost, 30 м)",
        title_en=f"Fire susceptibility, {year} (XGBoost, 30 m)",
        unit="",
        cog_path=f"/data/cog/{rel}",
        dataset_version=f"{MODEL_NAME} {MODEL_VERSION}",
        source_attribution=attribution,
        license="CC BY 4.0 / ODbL / public domain (see sources)",
        palette="ylorrd",
        legend_json={
            "type": "classes",
            "bidx": 1,
            "values": list(range(1, k + 1)),
            "probability_bidx": 2,
            "temporal": "static",
            "model": f"{MODEL_NAME} {MODEL_VERSION}",
            "score_breaks": [round(float(b), 5) for b in breaks],
            "class_stats": class_stats,
            "holdout_years": [s0, s1],
            "holdout_positives": len(test_pos),
            "holdout_roc_auc": round(float(metrics["temporal_holdout"]["roc_auc"]), 3),
            "aoi_drivers": aoi_drivers,
            "features": feats,
        },
        year=year,
        date_start=f"{year}-01-01",
        date_end=f"{year}-12-31",
        sha256=sha256_file(dest),
    )
    update_manifest([record])
    print(json.dumps({"class_stats": class_stats, "aoi_drivers": aoi_drivers}, indent=2))


if __name__ == "__main__":
    main()
