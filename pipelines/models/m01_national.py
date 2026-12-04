"""National forest model trained on the human-labelled national sample (plan 2026-12-01 #3).

Random Forest on the AlphaEarth Satellite Embedding 2025 (64 bands, 10 m) at the 600 points of
``national_sample.py`` with their final labels (``national_labels.final_labels``: A/B
agreement, joint decision on disputes, else A; forest 1 / non-forest 0). The same points
are the reference sample, so the model is scored only with **spatial block cross-validation**
(``GroupKFold`` on 50 km blocks; §8): every point is predicted by a model that never saw its
block. The CV predictions are then scored like any map with the stratified estimators of the
sample design (Stehman 2014) and compared with ESA WorldCover 2021 at the same points (paired
difference, CI > 0 required to adopt).

**Training-only labels** (``national_sample.py --train``, set ``m01-national-train``): when
they exist, every fold also trains on the training points *outside the fold's test blocks*
(never on a training point inside a tested block), and the result is reported next to the
reference-only model with the paired OA difference between the two.

Outputs ``data/reference/m01/national_2025/model_cv.json`` (and the embedding caches).

Usage::

    python -m pipelines.models.m01_national
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import ee
import numpy as np
import pandas as pd
from pyproj import Transformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupKFold

from pipelines.common.config import load_config
from pipelines.gee.session import initialize
from pipelines.models.m01_gee import EMBEDDING_BANDS, embedding_image
from pipelines.validation.national_labels import final_labels, status_counts
from pipelines.validation.national_sample import out_dir, train_dir

Z95 = 1.96
BLOCK_M = 50_000  # wider than the 10 km default: the sample spans the whole country


def embeddings(key: pd.DataFrame, year: int, root: Path | None = None) -> pd.DataFrame:
    """Embedding vectors at the sample points (cached CSV next to the sample)."""
    path = (out_dir() if root is None else root) / f"embedding_{year}.csv"
    if path.exists():
        cached = pd.read_csv(path)
        if set(key["sample_id"]) <= set(cached["sample_id"]):
            return cached
    initialize()
    feats = [
        ee.Feature(ee.Geometry.Point([float(r.lon), float(r.lat)]), {"sample_id": str(r.sample_id)})
        for r in key.itertuples()
    ]
    fc = ee.FeatureCollection(feats)
    image = embedding_image(fc.geometry().bounds(), year)
    parts = []
    for i in range(0, len(feats), 200):
        sub = ee.FeatureCollection(feats[i : i + 200])
        sampled = image.sampleRegions(collection=sub, scale=10, geometries=False, tileScale=4)
        parts.append(
            ee.data.computeFeatures({"expression": sampled, "fileFormat": "PANDAS_DATAFRAME"})
        )
    out = pd.concat(parts, ignore_index=True)[["sample_id", *EMBEDDING_BANDS]]
    out.to_csv(path, index=False)
    return out


def _mean_var(v: np.ndarray, strata: np.ndarray, k: int) -> tuple[np.ndarray, np.ndarray]:
    means, var = np.zeros(k), np.zeros(k)
    for h in range(1, k + 1):
        x = v[strata == h]
        means[h - 1] = x.mean() if len(x) else 0.0
        var[h - 1] = x.var(ddof=1) / len(x) if len(x) > 1 else 0.0
    return means, var


def stratified_total(v: np.ndarray, strata: np.ndarray, cells: np.ndarray) -> tuple[float, float]:
    """Stratified estimate of the population mean of ``v`` and its standard error."""
    w = cells / cells.sum()
    m, var = _mean_var(v, strata, len(cells))
    return float(np.sum(w * m)), float(np.sqrt(np.sum(w**2 * var)))


def stratified_ratio(
    y: np.ndarray, x: np.ndarray, strata: np.ndarray, cells: np.ndarray
) -> tuple[float, float]:
    """Ratio of stratified totals Y/X with its linearised standard error (Stehman 2014)."""
    k = len(cells)
    w = cells / cells.sum()
    my, _ = _mean_var(y, strata, k)
    mx, _ = _mean_var(x, strata, k)
    r = float(np.sum(w * my) / np.sum(w * mx)) if np.sum(w * mx) else float("nan")
    resid = y - r * x
    _, vr = _mean_var(resid, strata, k)
    se = float(np.sqrt(np.sum(w**2 * vr)) / np.sum(w * mx)) if np.sum(w * mx) else float("nan")
    return r, se


def ci(v: float, se: float) -> list[float]:
    """95 % normal interval."""
    return [round(v - Z95 * se, 4), round(v + Z95 * se, 4)]


def scores(
    pred: np.ndarray, ref: np.ndarray, strata: np.ndarray, cells: np.ndarray
) -> dict[str, Any]:
    """OA, forest UA, PA and F1 of a map at the reference points (stratified estimators)."""
    oa, se_oa = stratified_total((pred == ref).astype(float), strata, cells)
    hit = ((pred == 1) & (ref == 1)).astype(float)
    ua, se_ua = stratified_ratio(hit, (pred == 1).astype(float), strata, cells)
    pa, se_pa = stratified_ratio(hit, (ref == 1).astype(float), strata, cells)
    return {
        "oa": round(oa, 4),
        "oa_ci95": ci(oa, se_oa),
        "users_forest": round(ua, 4),
        "users_forest_ci95": ci(ua, se_ua),
        "producers_forest": round(pa, 4),
        "producers_forest_ci95": ci(pa, se_pa),
        "f1_forest": round(2 * ua * pa / (ua + pa), 4) if ua + pa else 0.0,
    }


def blocks(lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """50 km EPSG:6933 block id of each point (the CV groups)."""
    xs, ys = Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True).transform(lon, lat)
    return np.floor(np.asarray(xs) / BLOCK_M).astype(int) * 100_000 + np.floor(
        np.asarray(ys) / BLOCK_M
    ).astype(int)


def block_cv(
    x: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    seed: int,
    extra: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None,
) -> np.ndarray:
    """Out-of-block forest probability of every reference point.

    ``extra`` = (x, y, groups) of training-only points: each fold adds those whose block is
    not tested in that fold, so no model ever saw a point of the block it predicts.
    """
    prob = np.zeros(len(y))
    for train, test in GroupKFold(n_splits=5).split(x, y, groups):
        xt, yt = x[train], y[train]
        if extra is not None:
            use = ~np.isin(extra[2], np.unique(groups[test]))
            xt = np.vstack([xt, extra[0][use]])
            yt = np.concatenate([yt, extra[1][use]])
        model = RandomForestClassifier(
            n_estimators=500,
            class_weight="balanced",
            min_samples_leaf=2,
            random_state=seed,
            n_jobs=-1,
        )
        model.fit(xt, yt)
        prob[test] = model.predict_proba(x[test])[:, 1]
    return prob


def paired_gain(
    pred_new: np.ndarray, pred_old: np.ndarray, y: np.ndarray, strata: np.ndarray, cells: np.ndarray
) -> dict[str, Any]:
    """Stratified OA difference new - old at the same points with its 95 % CI."""
    d = (pred_new == y).astype(float) - (pred_old == y).astype(float)
    gain, se = stratified_total(d, strata, cells)
    return {
        "oa_gain": round(gain, 4),
        "oa_gain_ci95": ci(gain, se),
        "significant": bool(gain - Z95 * se > 0),
    }


def training_points(year: int) -> pd.DataFrame | None:
    """Labelled (0/1) training-only points with embeddings, or None when there are none."""
    root = train_dir()
    sheet = root / "interpreter_a.csv"
    if not sheet.exists():
        return None
    key = pd.read_csv(root / "key.csv", dtype={"sample_id": str})
    lab = pd.read_csv(sheet, dtype={"label": str, "sample_id": str})[["sample_id", "label"]]
    lab = lab[lab["label"].isin(["0", "1"])]
    if lab.empty:
        return None
    key = key[key["sample_id"].isin(lab["sample_id"])]
    df = key.merge(lab, on="sample_id").merge(embeddings(key, year, root), on="sample_id")
    return df.dropna(subset=EMBEDDING_BANDS).reset_index(drop=True)


def main() -> None:
    """Block-CV the national model and compare it with WorldCover at the same points."""
    cfg = load_config()
    seed = int(cfg["validation"]["random_seed"])
    year = int(cfg["national_reference"]["year"])
    root = out_dir()
    design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    cells = np.array(design["stratum_cells"], dtype=float)
    key = pd.read_csv(root / "key.csv", dtype={"sample_id": str})
    labels = final_labels(root)
    df = key.merge(labels[["sample_id", "label"]], on="sample_id").merge(
        embeddings(key, year), on="sample_id"
    )
    df = df[df["label"].isin(["0", "1"])].dropna(subset=EMBEDDING_BANDS).reset_index(drop=True)
    x = df[EMBEDDING_BANDS].to_numpy()
    y = df["label"].astype(int).to_numpy()
    groups = blocks(df["lon"].to_numpy(), df["lat"].to_numpy())
    pred = (block_cv(x, y, groups, seed) >= 0.5).astype(int)
    strata = df["stratum"].to_numpy()
    wc = df["worldcover_class"].to_numpy()
    vs_wc = paired_gain(pred, wc, y, strata, cells)
    report: dict[str, Any] = {
        "n": len(y),
        "features": "AlphaEarth Satellite Embedding 2025 (64 bands, 10 m)",
        "labels": "national sample, final labels (A/B agreement + joint decision, else A)",
        "label_status": status_counts(labels),
        "validation": f"GroupKFold(5), {BLOCK_M // 1000} km blocks; Stehman 2014 estimators",
        "n_blocks": len(np.unique(groups)),
        "model_cv": scores(pred, y, strata, cells),
        "worldcover": scores(wc, y, strata, cells),
        "oa_gain_vs_worldcover": vs_wc["oa_gain"],
        "oa_gain_ci95": vs_wc["oa_gain_ci95"],
        "significant": vs_wc["significant"],
        "forest_area_ha_model_cv_map": round(
            float(sum(cells[h - 1] * pred[strata == h].mean() for h in range(1, len(cells) + 1)))
            * float(design["cell_ha"])
        ),
    }
    extra = training_points(year)
    if extra is not None:
        ex = (
            extra[EMBEDDING_BANDS].to_numpy(),
            extra["label"].astype(int).to_numpy(),
            blocks(extra["lon"].to_numpy(), extra["lat"].to_numpy()),
        )
        pred_t = (block_cv(x, y, groups, seed, extra=ex) >= 0.5).astype(int)
        report["with_training_labels"] = {
            "n_training": len(extra),
            "model_cv": scores(pred_t, y, strata, cells),
            "vs_reference_only": paired_gain(pred_t, pred, y, strata, cells),
            "vs_worldcover": paired_gain(pred_t, wc, y, strata, cells),
        }
    (root / "model_cv.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
