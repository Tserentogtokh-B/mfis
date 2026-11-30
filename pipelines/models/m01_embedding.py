"""Module 01 candidate inputs: the AlphaEarth Satellite Embedding (plan #4, methods 1b.8).

The baseline (``m01_train``) uses 43 Sentinel-2 / terrain features. This module trains, on the
same silver-label points and the same 10 km block cross-validation, three Random Forests:

* ``baseline`` - the 43 features (reproduces the current model);
* ``embedding`` - the 64 AlphaEarth bands of ``embedding_year``;
* ``combined`` - both (107 features).

Each full model then predicts the forest class at the interpreted reference sample, and its
accuracy is estimated from that sample with the stratified estimators of Stehman (2014): the
strata are the current map's classes, as for the Hansen and WorldCover comparisons. The gain
over the current map is the stratified mean of ``d = 1[candidate correct] - 1[map correct]``
with its 95 % CI, a paired comparison on the same samples. A candidate may replace the current
model only when that interval lies above zero (plan rule: adopt only what measurably helps).

Writes ``data/reference/m01/candidates.json``.

Usage::

    python -m pipelines.models.m01_embedding
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier

from pipelines.common.config import load_config, reference_dir
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.models.m01_gee import (
    EMBEDDING_BANDS,
    embedding_at,
    s2_feature_names,
    s2_features_at,
    sample_cached,
)
from pipelines.models.m01_train import (
    block_ids,
    class_metrics,
    download_samples,
    git_commit,
    oof_predictions,
)
from pipelines.validation.area_estimation import stratified_mean
from pipelines.validation.m01_accuracy import ci95, compile_labels, product_report

log = logging.getLogger("m01_embedding")


def reference_labels(root: Path) -> pd.DataFrame:
    """Compiled reference labels (single-interpreter mode reads interpreter A twice)."""

    def read(path: Path) -> pd.Series:
        frame = pd.read_csv(path, dtype={"label": "string"})
        return frame.set_index("sample_id")["label"].str.strip().str.lower()

    key = pd.read_csv(root / "key.csv")
    rcfg = load_config()["m01_mapping"]["reference"]
    a = read(root / "interpreter_a.csv")
    b = a if int(rcfg.get("interpreters", 2)) == 1 else read(root / "interpreter_b.csv")
    consensus = read(root / "consensus.csv") if (root / "consensus.csv").exists() else None
    return compile_labels(key, a, b, consensus)


def paired_gain(
    key: pd.DataFrame,
    labels: pd.DataFrame,
    design: dict[str, Any],
    current: np.ndarray,
    candidate: np.ndarray,
) -> dict[str, Any]:
    """Stratified mean and 95 % CI of 1[candidate correct] - 1[current correct] (Stehman 2014)."""
    frame = key[["sample_id"]].assign(current=current, candidate=candidate)
    final = labels[labels["status"].isin(["agreed", "resolved"])].merge(frame, on="sample_id")
    ref = final["label"].astype(int).to_numpy()
    d = (final["candidate"].to_numpy() == ref).astype(float) - (
        final["current"].to_numpy() == ref
    ).astype(float)
    strata = final["map_class"].astype(int).to_numpy()
    sizes = {h: float(n) for h, n in enumerate(design["mapped_pixels"])}
    est = stratified_mean(d, strata, sizes)
    lo, hi = ci95(est.mean, est.se)
    return {
        "oa_gain": round(est.mean, 4),
        "oa_gain_ci95": [lo, hi],
        "n_changed": int(np.sum(final["candidate"].to_numpy() != final["current"].to_numpy())),
        "significant": bool(lo > 0),
    }


def main() -> None:
    """Cross-validate the three variants, compare them on the reference sample, write JSON."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    cfg = load_config()
    mcfg = cfg["m01_mapping"]
    seed = int(cfg["validation"]["random_seed"])
    year = int(mcfg["feature_year"])
    emb_year = int(mcfg["embedding_year"])
    region = aoi_geometry()
    root = reference_dir() / "m01"

    silver = download_samples(year, seed)
    silver["pid"] = silver["pid"].astype(str)
    emb = sample_cached(
        silver[["pid", "lon", "lat"]],
        "pid",
        root / f"samples_{year}_seed{seed}" / f"embedding_{emb_year}",
        embedding_at,
        region,
        emb_year,
    )
    silver = silver.merge(emb, on="pid", how="left")
    s2 = s2_feature_names()
    variants = {"baseline": s2, "embedding": EMBEDDING_BANDS, "combined": [*s2, *EMBEDDING_BANDS]}

    ref_root = root / f"reference_{year}"
    design = json.loads((ref_root / "design.json").read_text(encoding="utf-8"))
    key = pd.read_csv(ref_root / "key.csv")
    labels = reference_labels(ref_root)
    ref_feats = sample_cached(
        key, "sample_id", ref_root / "features_cache", s2_features_at, region, year
    )
    ref_emb = sample_cached(
        key, "sample_id", ref_root / f"embedding_{emb_year}_cache", embedding_at, region, emb_year
    )
    ref = key.assign(pid=key["sample_id"].astype(str)).merge(ref_feats, on="pid", how="left")
    ref = ref.merge(ref_emb, on="pid", how="left")
    current = key["map_class"].astype(int).to_numpy()

    block_m = float(cfg["validation"]["block_size_km"]) * 1000
    folds = int(cfg["validation"]["cv_folds"])
    trees = int(mcfg["rf_trees"])
    threshold = float(mcfg["prob_threshold"])
    out: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "feature_year": year,
        "embedding_year": emb_year,
        "estimator": "Stehman (2014) stratified; strata = current module 01 map classes",
        "rule": "adopt a candidate only if the 95 % CI of the paired OA gain is above zero",
        "current_map": product_report(key, labels, design, current, "current m01_rf_forest v1 map"),
        "variants": {},
    }
    for name, cols in variants.items():
        df = silver.dropna(subset=[*cols, "label"])
        x = df[cols].to_numpy(dtype=float)
        y = df["label"].to_numpy(dtype=int)
        groups = block_ids(
            df["lon"].to_numpy(),
            df["lat"].to_numpy(),
            str(cfg["crs"]["storage_utm_khentii"]),
            block_m,
        )
        pred, _ = oof_predictions(x, y, groups, trees=trees, seed=seed, folds=folds)
        rf = RandomForestClassifier(
            n_estimators=trees, class_weight="balanced", n_jobs=-1, random_state=seed
        ).fit(x, y)
        xr = ref[cols].to_numpy(dtype=float)
        ok = ~np.isnan(xr).any(axis=1)
        candidate = current.copy()  # samples without inputs keep the current map class
        if ok.any():
            candidate[ok] = (rf.predict_proba(xr[ok])[:, 1] >= threshold).astype(int)
        importance = sorted(
            zip(cols, rf.feature_importances_, strict=True), key=lambda kv: kv[1], reverse=True
        )
        out["variants"][name] = {
            "n_features": len(cols),
            "n_train": len(df),
            "cv_vs_silver_labels": class_metrics(y, pred),
            "reference_samples_without_inputs": int((~ok).sum()),
            "reference": product_report(key, labels, design, candidate, f"RF on {name} features"),
            "vs_current_map": paired_gain(key, labels, design, current, candidate),
            "top_features": [[n, round(float(v), 4)] for n, v in importance[:10]],
        }
        log.info("%s: %s", name, out["variants"][name]["vs_current_map"])
    path = root / "candidates.json"
    path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v["reference"]["oa"] for k, v in out["variants"].items()}, indent=2))
    print(json.dumps({k: v["vs_current_map"] for k, v in out["variants"].items()}, indent=2))


if __name__ == "__main__":
    main()
