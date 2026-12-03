"""Evaluate additional Khentii training labels against the published annual forest map.

Run after m01_predict with python -m pipelines.models.m01_review. Inputs are the
versioned supplementary labels and the same cached pixel features used for mapping.
The fitted candidate and paired evaluation are saved outside the production registry.
"""

from __future__ import annotations

import json

import joblib
import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from scipy.spatial import cKDTree
from sklearn.base import clone

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.common.config import data_dir, load_config, reference_dir
from pipelines.common.grid import grid_for
from pipelines.gee.download import cache_key
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.models.m01_embedding import paired_gain, reference_labels
from pipelines.models.m01_predict import (
    FETCH_NODATA,
    S2_CHUNK_PX,
    load_model,
    v2_feature_parts,
)
from pipelines.models.m01_train import training_frame
from pipelines.validation.m01_accuracy import current_map_at, product_report


def map_features(points: pd.DataFrame, year: int) -> pd.DataFrame:
    """Read points at the exact grid cells, band order and resolution of the deployed map."""
    cfg = load_config()
    crs = str(cfg["crs"]["storage_utm_khentii"])
    grid = grid_for(load_pilot_aoi(), crs, float(cfg["m01_mapping"]["map_scale_m"]))
    xy = Transformer.from_crs(4326, crs, always_xy=True).transform(points.lon, points.lat)
    rows, cols = map(np.asarray, rasterio.transform.rowcol(grid.transform, *xy))
    if ((rows < 0) | (cols < 0) | (rows >= grid.height) | (cols >= grid.width)).any():
        raise ValueError("Supplementary and reference points must lie on the Khentii grid")
    tiles = pd.DataFrame({"r": rows // S2_CHUNK_PX, "c": cols // S2_CHUNK_PX})
    parts = []
    for image, bands in v2_feature_parts(aoi_geometry(), year):
        image = image.select(bands).unmask(FETCH_NODATA, sameFootprint=False).toFloat()
        cache = reference_dir() / "gee_cache" / cache_key(image, grid, bands)
        values = np.empty((len(points), len(bands)), dtype=np.float32)
        for (row, col), idx in tiles.groupby(["r", "c"]).indices.items():
            r, c = row * S2_CHUNK_PX, col * S2_CHUNK_PX
            block = np.load(cache / f"{r}_{c}.npy", mmap_mode="r")
            values[idx] = block[:, rows[idx] - r, cols[idx] - c].T
        parts.append(pd.DataFrame(values, columns=bands))
    result = pd.concat(parts, axis=1).drop(columns="n_obs_min")
    if not np.isfinite(result).all().all() or (result == FETCH_NODATA).any().any():
        raise ValueError("Missing map features at review or reference points")
    return result


def main() -> None:
    """Fit once with the frozen labels and compare both maps on the same reference points."""
    initialize()
    cfg = load_config()
    year = int(cfg["m01_mapping"]["feature_year"])
    seed = int(cfg["validation"]["random_seed"])
    root = reference_dir() / "m01" / f"reference_{year}"
    design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    key = pd.read_csv(root / "key.csv")
    extra = pd.read_csv(
        data_dir() / "training" / "m01" / f"khentii_{year}.csv", dtype={"label": str}
    )
    if not extra.label.isin(["0", "1", "x"]).all() or extra.duplicated(["lon", "lat"]).any():
        raise ValueError("Invalid or duplicate supplementary labels")
    reviewed = extra[extra.label != "x"].reset_index(drop=True)
    tr = Transformer.from_crs(4326, cfg["crs"]["storage_utm_khentii"], always_xy=True)
    training_xy = np.column_stack(tr.transform(reviewed.lon, reviewed.lat))
    reference_xy = np.column_stack(tr.transform(key.lon, key.lat))
    if cKDTree(reference_xy).query(training_xy)[0].min() < 1000:
        raise ValueError("Supplementary labels overlap the reference sample buffer")

    baseline, features = load_model()
    original = training_frame(year, seed).dropna(subset=[*features, "label"])
    both = map_features(pd.concat([reviewed, key], ignore_index=True), year)[features]
    extra_x = both.iloc[: len(reviewed)]
    test_x = both.iloc[len(reviewed) :].to_numpy()
    current = current_map_at(key, year)
    threshold = float(cfg["m01_mapping"]["prob_threshold"])
    if not np.array_equal(baseline.predict_proba(test_x)[:, 1] >= threshold, current):
        raise ValueError("Cached features and baseline model do not reproduce the published map")
    x = pd.concat([original[features], extra_x]).to_numpy()
    y = np.concatenate([original.label.to_numpy(dtype=int), reviewed.label.to_numpy(dtype=int)])
    candidate = clone(baseline).fit(x, y)
    pred = (candidate.predict_proba(test_x)[:, 1] >= threshold).astype(int)

    labels = reference_labels(root)
    metrics = {}
    for name, predictions in [("baseline", current), ("candidate", pred)]:
        result = product_report(key, labels, design, predictions, name)
        result["predicted_forest_share_at_sample"] = result.pop("hansen_forest_share_at_sample")
        metrics[name] = result
    report = {
        "year": year,
        "baseline_version": cfg["m01_mapping"]["model_version"],
        "threshold": threshold,
        "original_training_points": len(original),
        "supplementary_labels": extra.groupby(["source", "label"])
        .size()
        .unstack(fill_value=0)
        .to_dict("index"),
        "training_points": len(y),
        **metrics,
        "paired_difference": paired_gain(key, labels, design, current, pred),
    }
    out = reference_dir() / "m01" / f"review_{year}"
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": candidate, "features": features}, out / "candidate.joblib")
    (out / "evaluation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
