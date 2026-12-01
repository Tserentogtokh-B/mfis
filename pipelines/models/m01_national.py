"""National forest model trained on the human-labelled national sample (plan 2026-12-01 #3).

Random Forest on the AlphaEarth Satellite Embedding 2025 (64 bands, 10 m) at the 600 points of
``national_sample.py``, labelled by interpreter A (forest 1 / non-forest 0). The same points
are the reference sample, so the model is scored only with **spatial block cross-validation**
(``GroupKFold`` on 50 km blocks; §8): every point is predicted by a model that never saw its
block. The CV predictions are then scored like any map with the stratified estimators of the
sample design (Stehman 2014) and compared with ESA WorldCover 2021 at the same points (paired
difference, CI > 0 required to adopt).

Outputs ``data/reference/m01/national_2025/model_cv.json`` (and the embedding cache).

Usage::

    python -m pipelines.models.m01_national
"""

from __future__ import annotations

import json
from typing import Any

import ee
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupKFold

from pipelines.common.config import load_config
from pipelines.gee.session import initialize
from pipelines.models.m01_gee import EMBEDDING_BANDS, embedding_image
from pipelines.validation.national_sample import out_dir

Z95 = 1.96
BLOCK_M = 50_000  # wider than the 10 km default: the sample spans the whole country


def embeddings(key: pd.DataFrame, year: int) -> pd.DataFrame:
    """Embedding vectors at the sample points (cached CSV)."""
    path = out_dir() / f"embedding_{year}.csv"
    if path.exists():
        return pd.read_csv(path)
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


def main() -> None:
    """Block-CV the national model and compare it with WorldCover at the same points."""
    cfg = load_config()
    seed = int(cfg["validation"]["random_seed"])
    year = int(cfg["national_reference"]["year"])
    root = out_dir()
    design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    cells = np.array(design["stratum_cells"], dtype=float)
    key = pd.read_csv(root / "key.csv")
    labels = pd.read_csv(root / "interpreter_a.csv", dtype={"label": str})[["sample_id", "label"]]
    df = key.merge(labels, on="sample_id").merge(embeddings(key, year), on="sample_id")
    df = df[df["label"].isin(["0", "1"])].dropna(subset=EMBEDDING_BANDS).reset_index(drop=True)
    x = df[EMBEDDING_BANDS].to_numpy()
    y = df["label"].astype(int).to_numpy()
    from pyproj import Transformer

    xs, ys = Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True).transform(
        df["lon"].to_numpy(), df["lat"].to_numpy()
    )
    groups = np.floor(np.asarray(xs) / BLOCK_M).astype(int) * 100_000 + np.floor(
        np.asarray(ys) / BLOCK_M
    ).astype(int)
    pred = np.zeros(len(y), dtype=int)
    prob = np.zeros(len(y))
    for train, test in GroupKFold(n_splits=5).split(x, y, groups):
        model = RandomForestClassifier(
            n_estimators=500,
            class_weight="balanced",
            min_samples_leaf=2,
            random_state=seed,
            n_jobs=-1,
        )
        model.fit(x[train], y[train])
        prob[test] = model.predict_proba(x[test])[:, 1]
        pred[test] = (prob[test] >= 0.5).astype(int)
    strata = df["stratum"].to_numpy()
    wc = df["worldcover_class"].to_numpy()
    d = (pred == y).astype(float) - (wc == y).astype(float)
    gain, se_gain = stratified_total(d, strata, cells)
    report = {
        "n": len(y),
        "features": "AlphaEarth Satellite Embedding 2025 (64 bands, 10 m)",
        "labels": "national sample, interpreter A (human, Esri + S2 chips)",
        "validation": f"GroupKFold(5), {BLOCK_M // 1000} km blocks; Stehman 2014 estimators",
        "n_blocks": len(np.unique(groups)),
        "model_cv": scores(pred, y, strata, cells),
        "worldcover": scores(wc, y, strata, cells),
        "oa_gain_vs_worldcover": round(gain, 4),
        "oa_gain_ci95": [round(gain - Z95 * se_gain, 4), round(gain + Z95 * se_gain, 4)],
        "significant": bool(gain - Z95 * se_gain > 0),
        "forest_area_ha_model_cv_map": round(
            float(sum(cells[h - 1] * pred[strata == h].mean() for h in range(1, len(cells) + 1)))
            * float(design["cell_ha"])
        ),
    }
    (root / "model_cv.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
