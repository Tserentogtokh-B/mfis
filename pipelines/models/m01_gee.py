"""Module 01 inputs on Earth Engine: feature stack and consensus ("silver") labels (§7.2).

Sentinel-2 features (43 bands): for each season in ``mfis.yaml: preprocess.seasons`` the
eight S2 reflectance bands and five indices (``<season>_<band>``), plus terrain from
Copernicus DEM (elevation, slope, aspect sin/cos). With ``m01_mapping.use_embedding`` the 64
bands of the AlphaEarth annual Satellite Embedding are added (model v2, 107 features; adopted
2026-11-30 after the paired reference-sample comparison, docs/methods.md 1b.8).

Silver labels (docs/methods.md 2.1): forest = WorldCover tree cover AND Dynamic World summer
P(trees) >= ``dw_tree_forest_min`` AND Hansen treecover2000 >= ``hansen_tc_forest_min``;
non-forest = WorldCover not tree AND P(trees) <= ``dw_tree_nonforest_max`` AND treecover2000
<= ``hansen_tc_nonforest_max``; pixels with Hansen loss 2001-2025 are excluded. Disagreeing
pixels get no label. These are *training* labels, not reference data for accuracy (§8).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import ee
import pandas as pd

from pipelines.common.config import load_config, load_datasets
from pipelines.gee.s2 import INDEX_BANDS, REFLECTANCE_BANDS, seasonal_composite, seasons

TERRAIN_BANDS = ["elevation_m", "slope_deg", "aspect_sin", "aspect_cos"]
EMBEDDING_BANDS = [f"A{i:02d}" for i in range(64)]

log = logging.getLogger("m01_gee")


def _cfg() -> dict[str, object]:
    cfg: dict[str, object] = load_config()["m01_mapping"]
    return cfg


def terrain(region: ee.Geometry) -> ee.Image:
    """Elevation, slope, aspect sin/cos from Copernicus DEM (bilinear)."""
    ds = load_datasets()["copernicus_dem_glo30"]
    col = ee.ImageCollection(str(ds["gee_id"])).filterBounds(region).select("DEM")
    dem = col.mosaic().setDefaultProjection(col.first().projection()).resample("bilinear")
    aspect = ee.Terrain.aspect(dem).multiply(3.141592653589793 / 180)
    return ee.Image.cat(
        dem.rename("elevation_m"),
        ee.Terrain.slope(dem).rename("slope_deg"),
        aspect.sin().rename("aspect_sin"),
        aspect.cos().rename("aspect_cos"),
    )


def use_embedding() -> bool:
    """Whether the model uses the AlphaEarth embedding (``m01_mapping.use_embedding``)."""
    return bool(_cfg().get("use_embedding", False))


def s2_feature_names() -> list[str]:
    """The 43 Sentinel-2 / terrain feature names."""
    names = [f"{s}_{b}" for s in seasons() for b in [*REFLECTANCE_BANDS, *INDEX_BANDS]]
    return [*names, *TERRAIN_BANDS]


def feature_names() -> list[str]:
    """Ordered feature names of the current model (S2 + terrain, + embedding when enabled)."""
    return [*s2_feature_names(), *(EMBEDDING_BANDS if use_embedding() else [])]


def s2_feature_image(region: ee.Geometry, year: int) -> ee.Image:
    """43-band Sentinel-2 / terrain feature stack for ``year``."""
    parts = []
    for name, season in seasons().items():
        comp = seasonal_composite(region, year, season).select([*REFLECTANCE_BANDS, *INDEX_BANDS])
        parts.append(comp.rename([f"{name}_{b}" for b in [*REFLECTANCE_BANDS, *INDEX_BANDS]]))
    parts.append(terrain(region))
    return ee.Image.cat(parts).toFloat()


def embedding_image(region: ee.Geometry, year: int) -> ee.Image:
    """The 64-band AlphaEarth annual embedding of ``year`` (native 10 m UTM tiles)."""
    gee_id = str(load_datasets()[str(_cfg()["embedding_dataset"])]["gee_id"])
    col = (
        ee.ImageCollection(gee_id)
        .filterBounds(region)
        .filterDate(f"{year}-01-01", f"{year + 1}-01-01")
        .select(EMBEDDING_BANDS)
    )
    return col.mosaic().setDefaultProjection(col.first().projection()).toFloat()


def feature_image(region: ee.Geometry, year: int) -> ee.Image:
    """Feature stack of the current model for ``year`` (band order = ``feature_names()``)."""
    image = s2_feature_image(region, year)
    if use_embedding():
        image = image.addBands(embedding_image(region, int(str(_cfg()["embedding_year"]))))
    return image.toFloat()


def silver_labels(region: ee.Geometry) -> ee.Image:
    """Band ``label`` (1 forest, 0 non-forest), masked where products disagree."""
    cfg = _cfg()
    ds = load_datasets()
    wc_ids = ds["esa_worldcover"]["gee_id"]
    worldcover = ee.ImageCollection(str(wc_ids[-1])).first().select("Map")
    label_year = int(str(cfg["label_year"]))
    summer = seasons()["summer"]
    start, end = summer.dates(label_year)
    dw = (
        ee.ImageCollection(str(ds["dynamic_world"]["gee_id"]))
        .filterBounds(region)
        .filterDate(start, end)
        .select("trees")
        .mean()
    )
    hansen = ee.Image(str(ds["hansen_gfc"]["gee_id"]))
    tc = hansen.select("treecover2000")
    stable = hansen.select("lossyear").unmask(0).eq(0)  # no-loss pixels are masked in GEE
    wc_tree = worldcover.eq(int(str(cfg["worldcover_tree_class"])))
    forest = wc_tree.And(dw.gte(float(str(cfg["dw_tree_forest_min"])))).And(
        tc.gte(float(str(cfg["hansen_tc_forest_min"])))
    )
    nonforest = (
        wc_tree.Not()
        .And(dw.lte(float(str(cfg["dw_tree_nonforest_max"]))))
        .And(tc.lte(float(str(cfg["hansen_tc_nonforest_max"]))))
    )
    label = ee.Image(0).where(forest, 1).updateMask(forest.Or(nonforest))
    if bool(cfg["exclude_hansen_loss"]):
        label = label.updateMask(stable)
    return label.rename("label").toByte().clip(region)


def label_points(region: ee.Geometry, seed: int) -> ee.FeatureCollection:
    """``samples_per_class`` stratified points per silver-label class (label band only)."""
    n = int(str(_cfg()["samples_per_class"]))
    return silver_labels(region).stratifiedSample(
        numPoints=n,
        classBand="label",
        region=region,
        scale=10,
        seed=seed,
        geometries=True,
        tileScale=8,
    )


def s2_features_at(
    points: ee.FeatureCollection, region: ee.Geometry, year: int
) -> ee.FeatureCollection:
    """43 S2 / terrain features at the given points on the map grid scale (keeps properties).

    Sampling at ``map_scale_m`` (30 m) requests the stack at the same scale as the prediction
    grid, so Earth Engine reads the same image-pyramid level for training and mapping.
    """
    scale = float(str(_cfg()["map_scale_m"]))
    return s2_feature_image(region, year).sampleRegions(
        collection=points, scale=scale, geometries=False, tileScale=4
    )


def embedding_at(
    points: ee.FeatureCollection, region: ee.Geometry, year: int
) -> ee.FeatureCollection:
    """Embedding bands at ``points`` on the map grid scale (same scale as the S2 features)."""
    scale = float(str(_cfg()["map_scale_m"]))
    return embedding_image(region, year).sampleRegions(
        collection=points, scale=scale, geometries=False, tileScale=4
    )


def _points(df: pd.DataFrame, id_col: str) -> ee.FeatureCollection:
    return ee.FeatureCollection(
        [
            ee.Feature(
                ee.Geometry.Point([float(r.lon), float(r.lat)]), {"pid": str(getattr(r, id_col))}
            )
            for r in df.itertuples()
        ]
    )


Sampler = Callable[[ee.FeatureCollection, ee.Geometry, int], ee.FeatureCollection]


def sample_cached(
    df: pd.DataFrame,
    id_col: str,
    cache: Path,
    sampler: Sampler,
    region: ee.Geometry,
    year: int,
    batch: int = 500,
) -> pd.DataFrame:
    """Sample ``sampler(points, region, year)`` at ``df`` rows in cached batches; key ``pid``.

    Every batch is cached as CSV, so reruns never repeat Earth Engine work (§11).
    """
    cache.mkdir(parents=True, exist_ok=True)
    parts = []
    for i in range(0, len(df), batch):
        path = cache / f"part_{i:06d}.csv"
        if not path.exists():
            fc = _points(df.iloc[i : i + batch], id_col)
            got = ee.data.computeFeatures(
                {"expression": sampler(fc, region, year), "fileFormat": "PANDAS_DATAFRAME"}
            )
            got = got.drop(columns=[c for c in ("geo",) if c in got.columns])
            got.to_csv(path, index=False)
            log.info("%s %d-%d: %d rows", cache.name, i, i + batch, len(got))
        parts.append(pd.read_csv(path, dtype={"pid": str}))
    return pd.concat(parts, ignore_index=True)


def n_obs_min(region: ee.Geometry, year: int) -> ee.Image:
    """Fewest clear observations over the three seasonal composites (``n_obs_min``, §9.4)."""
    counts = [seasonal_composite(region, year, s).select("n_obs") for s in seasons().values()]
    return ee.ImageCollection(counts).min().rename("n_obs_min").toFloat()
