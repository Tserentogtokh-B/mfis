"""Module 01 forest map: apply the block-CV Random Forest to the 30 m feature stack (§7.2).

The model's features (``m01_gee.feature_image``: 43 S2 / terrain bands, + 64 AlphaEarth
embedding bands for model v2) plus ``n_obs_min`` are downloaded on the shared AOI grid in
cached chunks; each chunk is classified as it arrives with the *same* scikit-learn
model whose spatial block CV is reported in ``data/reference/m01/metrics.json``.

Output COG ``m01/forest_<year>.tif`` (uint8, nodata 255):

1. ``forest``: 1 forest, 0 non-forest (probability >= ``prob_threshold``)
2. ``forest_probability_pct``: P(forest) x 100
3. ``low_confidence``: 1 where P(forest) lies in ``low_confidence_band`` or any seasonal
   composite has fewer than ``validation.low_confidence_min_obs`` clear observations (§9.4)

Pixel counts of this map are **not** areas (§7.2, §7.8): area comes from the reference sample.

Usage::

    python -m pipelines.models.m01_predict              # full map
    python -m pipelines.models.m01_predict --profile    # EECU profile of one chunk only
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from typing import Any

import ee
import joblib
import numpy as np

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.common.config import data_dir, load_config, load_datasets
from pipelines.common.grid import Grid, chunk_windows, grid_for
from pipelines.gee.download import _request, download, download_stacked
from pipelines.gee.s2_availability import aoi_geometry
from pipelines.gee.session import initialize
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest, write_cog
from pipelines.layers.s2_layers import aoi_mask
from pipelines.models.m01_gee import (
    EMBEDDING_BANDS,
    embedding_image,
    feature_image,
    feature_names,
    n_obs_min,
    s2_feature_image,
    s2_feature_names,
    use_embedding,
)
from pipelines.models.m01_train import MODEL_NAME, MODEL_VERSION

log = logging.getLogger("m01_predict")

FETCH_NODATA = -9999.0
U8_NODATA = 255
REQUEST_BYTES = 30_000_000  # computePixels returns at most ~48 MB per request
S2_CHUNK_PX = 384  # chunk size of the cached v1 S2 stack (44 float32 bands, 26 MB per request)
BAND_NAMES = ["forest", "forest_probability_pct", "low_confidence"]


def chunk_px(n_bands: int) -> int:
    """Largest chunk side (multiple of 64) keeping one float32 request under REQUEST_BYTES."""
    side = int((REQUEST_BYTES / (4 * n_bands)) ** 0.5)
    return max(64, side - side % 64)


def load_model() -> tuple[Any, list[str]]:
    """The fitted RF and its feature order (written by ``m01_train``)."""
    path = data_dir() / "models" / f"{MODEL_NAME}_{MODEL_VERSION}.joblib"
    # Trusted: written by our own m01_train run into git-ignored data/models (never downloaded).
    bundle = joblib.load(path)
    feats = list(bundle["features"])
    if feats != feature_names():
        msg = "model feature order differs from m01_gee.feature_names(); retrain m01"
        raise RuntimeError(msg)
    return bundle["model"], feats


def classify_chunk(
    arr: np.ndarray,
    model: Any,
    *,
    threshold: float,
    low_band: tuple[float, float],
    min_obs: int,
) -> np.ndarray:
    """Encode one ``(n_features + 1, h, w)`` chunk (last band ``n_obs_min``) to 3 uint8 bands."""
    feats, nobs = arr[:-1], arr[-1]
    valid = np.all(feats != FETCH_NODATA, axis=0) & np.all(np.isfinite(feats), axis=0)
    out = np.full((3, *nobs.shape), U8_NODATA, dtype=np.uint8)
    if not valid.any():
        return out
    forest_col = int(np.flatnonzero(model.classes_ == 1)[0])
    prob = model.predict_proba(feats[:, valid].T)[:, forest_col]
    lo, hi = low_band
    low = ((prob > lo) & (prob < hi)) | (nobs[valid] < min_obs)
    out[0][valid] = (prob >= threshold).astype(np.uint8)
    out[1][valid] = np.round(prob * 100).astype(np.uint8)
    out[2][valid] = low.astype(np.uint8)
    return out


def map_stats(out: np.ndarray, inside: np.ndarray) -> dict[str, float]:
    """Shares inside the AOI (legend / QA; **not** area estimates)."""
    predicted = inside & (out[0] != U8_NODATA)
    n_inside = int(inside.sum())
    n_pred = int(predicted.sum())
    if n_pred == 0:
        return {"predicted_share": 0.0}
    return {
        "predicted_share": round(n_pred / n_inside, 4),
        "forest_pixel_share_unadjusted": round(float(np.mean(out[0][predicted] == 1)), 4),
        "low_confidence_share": round(float(np.mean(out[2][predicted] == 1)), 4),
    }


def profile_one_chunk(image: ee.Image, grid: Grid, bands: list[str]) -> None:
    """Print Earth Engine's compute profile (EECU) for one central chunk (quota planning)."""
    windows = list(chunk_windows(grid, chunk_px(len(bands))))
    window = windows[len(windows) // 2]
    img = image.select(bands).unmask(FETCH_NODATA, sameFootprint=False).toFloat()
    with ee.profilePrinting(destination=sys.stdout):
        _request(img, grid, window, bands)
    print(f"chunks in full map: {len(windows)} ({grid.width}x{grid.height} px)")


def v2_feature_parts(region: ee.Geometry, year: int) -> list[tuple[ee.Image, list[str]]]:
    """Source images and band order of the two cached stacks used for the v2 map."""
    s2 = s2_feature_image(region, year).addBands(n_obs_min(region, year)).clip(region)
    emb_year = int(load_config()["m01_mapping"]["embedding_year"])
    emb = embedding_image(region, emb_year).clip(region)
    return [(s2, [*s2_feature_names(), "n_obs_min"]), (emb, EMBEDDING_BANDS)]


def main() -> None:
    """Predict the forest map for ``m01_mapping.feature_year`` and register the layer."""
    parser = argparse.ArgumentParser(description="Module 01 forest map prediction")
    parser.add_argument("--profile", action="store_true", help="profile one chunk and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    cfg = load_config()
    mcfg = cfg["m01_mapping"]
    year = int(mcfg["feature_year"])
    crs = str(cfg["crs"]["storage_utm_khentii"])
    aoi = load_pilot_aoi()
    grid = grid_for(aoi, crs, float(mcfg["map_scale_m"]))
    region = aoi_geometry()
    bands = [*feature_names(), "n_obs_min"]
    # Clipping skips composites outside the AOI (one chunk ~75 EECU-s unclipped; 195 chunks).
    image = feature_image(region, year).addBands(n_obs_min(region, year)).clip(region)
    if args.profile:
        profile_one_chunk(image, grid, bands)
        return
    model, _ = load_model()
    lo, hi = (float(v) for v in mcfg["low_confidence_band"])
    threshold = float(mcfg["prob_threshold"])
    min_obs = int(cfg["validation"]["low_confidence_min_obs"])

    def encode(arr: np.ndarray) -> np.ndarray:
        return classify_chunk(arr, model, threshold=threshold, low_band=(lo, hi), min_obs=min_obs)

    if use_embedding():
        # The S2 stack (+ n_obs) is read from the cache of the v1 map and only the embedding is
        # fetched (§11). Chunks arrive as [43 S2, n_obs, 64 embedding]; the model wants
        # [43 S2, 64 embedding] with n_obs last.
        n_s2 = len(s2_feature_names())

        def encode_v2(arr: np.ndarray) -> np.ndarray:
            order = [*range(n_s2), *range(n_s2 + 1, arr.shape[0]), n_s2]
            return encode(arr[order])

        out = download_stacked(
            v2_feature_parts(region, year),
            grid,
            dtype="uint8",
            nodata=FETCH_NODATA,
            encode=encode_v2,
            out_bands=3,
            out_fill=U8_NODATA,
            chunk_px=S2_CHUNK_PX,
            workers=6,
        )
    else:
        out = download(
            image,
            grid,
            bands,
            dtype="uint8",
            nodata=FETCH_NODATA,
            chunk_px=chunk_px(len(bands)),
            workers=4,
            encode=encode,
            out_fill=U8_NODATA,
            out_bands=3,
        )
    inside = aoi_mask(grid.transform, grid.height, grid.width, crs)
    out[:, ~inside] = U8_NODATA
    stats = map_stats(out, inside)
    rel = f"m01/forest_{year}.tif"
    dest = write_cog(
        out,
        grid.transform,
        crs,
        cog_dir() / rel,
        nodata=U8_NODATA,
        band_names=BAND_NAMES,
        tags={"model": f"{MODEL_NAME} {MODEL_VERSION}", "year": str(year)},
    )
    datasets = load_datasets()
    s2 = datasets["sentinel2_l2a"]
    attribution = "; ".join(
        [
            str(s2["attribution"]).replace("{year}", str(year)),
            str(datasets["copernicus_dem_glo30"]["attribution"]),
            *([str(datasets["satellite_embedding"]["attribution"])] if use_embedding() else []),
        ]
    )
    inputs = "S2 + AlphaEarth" if use_embedding() else "Random Forest"
    record = LayerRecord(
        module="m01",
        slug="forest-mask",
        title_mn=f"Ойн маск, {year} (Random Forest, {inputs}, 30 м)",
        title_en=f"Forest mask, {year} (Random Forest, {inputs}, 30 m)",
        unit="",
        cog_path=f"/data/cog/{rel}",
        dataset_version=f"{MODEL_NAME} {MODEL_VERSION}; S2 L2A + Cloud Score+ V1; GLO30_2024_1"
        + ("; AlphaEarth Satellite Embedding V1" if use_embedding() else ""),
        source_attribution=attribution,
        license=str(s2["license"]),
        palette="forest",
        legend_json={
            "type": "classes",
            "bidx": 1,
            "values": [1],
            "probability_bidx": 2,
            "low_confidence_bidx": 3,
            "temporal": "static",
            "model": f"{MODEL_NAME} {MODEL_VERSION}",
            "low_confidence_band": [lo, hi],
            "low_confidence_min_obs": min_obs,
            **stats,
        },
        year=year,
        date_start=f"{year}-05-01",
        date_end=f"{year}-10-10",
        sha256=sha256_file(dest),
    )
    update_manifest([record])
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
