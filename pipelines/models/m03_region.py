"""Module 03 v3: samples and features over the training region (CLAUDE.md §7.4, §8).

The pilot alone has too few independent fire events (docs/methods.md 3.3-3.5), so v3 samples
the forests of ``m03_risk.training_region`` (Khentii, Selenge, Töv + enclaves) entirely in
Earth Engine, and reads the same feature image for the pilot map (``m03_predict``).

Labels (per year ``y``), forest = Hansen treecover2000 >= ``forest_treecover_min`` and no loss
before ``y``:

* training years — positive: forest burned in ``y`` (MCD64A1, any month); negative: forest at
  least ``negative_min_distance_m`` from that year's burned area. Points come from
  ``stratifiedSample`` on a ``sample_scale_m`` grid, thinned to one per ``modis_cell_px`` x 30 m
  cell, capped at ``max_positives_per_year``; negatives = ratio x positives.
* holdout years — positive: VIIRS (n/h) detections on forest, one per ``dedupe_m`` cell;
  negative: forest away from that year's detections (any confidence) and burned area.

Features (``FEATURES``): terrain (GLO-30), Hansen treecover2000, previous-summer Landsat
NDVI/NDMI, fire-window climatology from ERA5-Land daily aggregates (``CLIMATE``), and OSM
distances (local raster ``access_osm_region_m03.tif``, 90 m, nearest pixel).

Usage::

    python -m pipelines.models.m03_region
"""

from __future__ import annotations

import logging

import ee
import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from scipy.spatial import cKDTree
from shapely import contains_xy

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.aoi.region import region_geometry
from pipelines.common.config import data_dir, load_config, load_datasets, reference_dir
from pipelines.gee.session import initialize
from pipelines.models.m01_gee import terrain
from pipelines.models.m01_train import block_ids
from pipelines.models.m03_features import landsat_summer

log = logging.getLogger("m03_region")

TERRAIN = ["elevation_m", "slope_deg", "aspect_sin", "aspect_cos"]
CLIMATE = ["clim_tmax_c", "clim_precip_mm", "clim_soil_moisture"]
GEE_FEATURES = [*TERRAIN, "treecover2000_pct", "ndvi_prev", "ndmi_prev", *CLIMATE]
ACCESS = ["dist_road_km", "dist_settlement_km"]
FEATURES = [*GEE_FEATURES, *ACCESS]

LABELS_MN = {
    "elevation_m": "Өндөршил",
    "slope_deg": "Налуу",
    "aspect_sin": "Хараа (зүүн–баруун)",
    "aspect_cos": "Хараа (хойд–өмнөд)",
    "treecover2000_pct": "Модны титмийн бүрхэц",
    "ndvi_prev": "Өмнөх зуны NDVI",
    "ndmi_prev": "Өмнөх зуны NDMI (чийг)",
    "clim_tmax_c": "4–7-р сарын дундаж хамгийн их температур",
    "clim_precip_mm": "4–7-р сарын хоногийн дундаж хур тунадас",
    "clim_soil_moisture": "4–7-р сарын хөрсний чийг (0–7 см)",
    "dist_road_km": "Зам хүртэлх зай",
    "dist_settlement_km": "Суурин хүртэлх зай",
}

BATCH = 500
SAMPLES_NAME = "samples_v3"


def _cfg() -> dict[str, object]:
    cfg: dict[str, object] = load_config()["m03_risk"]
    return cfg


def _hansen() -> ee.Image:
    return ee.Image(str(load_datasets()["hansen_gfc"]["gee_id"]))


def forest_image(year: int) -> ee.Image:
    """1 where forest at the start of ``year`` (treecover2000 threshold, no earlier loss)."""
    h = _hansen()
    loss = h.select("lossyear").unmask(0)
    tc_min = int(str(_cfg()["forest_treecover_min"]))
    no_loss_before = loss.eq(0).Or(loss.add(2000).gte(year))
    return h.select("treecover2000").gte(tc_min).And(no_loss_before).rename("forest")


def burned_year(year: int) -> ee.Image:
    """1 where MCD64A1 mapped a burn in any month of ``year`` (0 elsewhere)."""
    col = ee.ImageCollection(str(load_datasets()["modis_burned_area"]["gee_id"])).select("BurnDate")
    return (
        col.filterDate(f"{year}-01-01", f"{year + 1}-01-01").max().unmask(0).gt(0).rename("burned")
    )


def climatology(region: ee.Geometry) -> ee.Image:
    """Fire-window (``fire_window``) means over ``climatology_years`` from ERA5-Land daily."""
    cfg = _cfg()
    y0, y1 = (int(y) for y in cfg["climatology_years"])  # type: ignore[attr-defined]
    m0, m1 = (int(str(w).split("-")[0]) for w in cfg["fire_window"])  # type: ignore[attr-defined]
    col = (
        ee.ImageCollection("ECMWF/ERA5_LAND/DAILY_AGGR")
        .filterBounds(region)
        .filterDate(f"{y0}-01-01", f"{y1 + 1}-01-01")
        .filter(ee.Filter.calendarRange(m0, m1, "month"))
        .select(["temperature_2m_max", "total_precipitation_sum", "volumetric_soil_water_layer_1"])
    )
    mean = col.mean()
    return ee.Image.cat(
        mean.select("temperature_2m_max").subtract(273.15).rename("clim_tmax_c"),
        mean.select("total_precipitation_sum").multiply(1000).rename("clim_precip_mm"),
        mean.select("volumetric_soil_water_layer_1").rename("clim_soil_moisture"),
    ).resample("bilinear")


def feature_image(region: ee.Geometry, year: int) -> ee.Image:
    """``GEE_FEATURES`` for target ``year`` (shared by sampling and the pilot map)."""
    tc = _hansen().select("treecover2000").rename("treecover2000_pct")
    return ee.Image.cat(
        terrain(region), tc, landsat_summer(region, year - 1), climatology(region)
    ).toFloat()


def thin(df: pd.DataFrame, cell_m: float, crs: str, rng: np.random.Generator) -> pd.DataFrame:
    """Keep one random point per ``cell_m`` square cell (in ``crs``)."""
    if df.empty:
        return df
    x, y = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform(
        df["lon"].to_numpy(), df["lat"].to_numpy()
    )
    cell = np.floor(np.asarray(x) / cell_m).astype(np.int64) * 10_000_000 + np.floor(
        np.asarray(y) / cell_m
    ).astype(np.int64)
    order = rng.permutation(len(df))
    _, first = np.unique(cell[order], return_index=True)
    return df.iloc[np.sort(order[first])].reset_index(drop=True)


def _points(fc: ee.FeatureCollection) -> pd.DataFrame:
    fc = fc.map(
        lambda f: ee.Feature(
            None,
            {
                "lon": f.geometry().coordinates().get(0),
                "lat": f.geometry().coordinates().get(1),
            },
        )
    )
    got = ee.data.computeFeatures({"expression": fc, "fileFormat": "PANDAS_DATAFRAME"})
    if got.empty:
        return pd.DataFrame(columns=["lon", "lat"])
    return got[["lon", "lat"]]


def stratified(label: ee.Image, value: int, n: int, region: ee.Geometry, seed: int) -> pd.DataFrame:
    """Up to ``n`` random points of class ``value`` of ``label`` on the sampling grid."""
    scale = float(load_config()["m03_risk"]["training_region"]["sample_scale_m"])
    fc = label.rename("label").stratifiedSample(
        numPoints=0,
        classBand="label",
        classValues=[value],
        classPoints=[n],
        region=region,
        scale=scale,
        seed=seed,
        geometries=True,
        tileScale=16,
    )
    return _points(fc)


def far_from(mask: ee.Image) -> ee.Image:
    """1 where no pixel of ``mask`` lies within ``negative_min_distance_m``."""
    dist = float(str(_cfg()["negative_min_distance_m"]))
    return mask.focalMax(radius=dist, kernelType="circle", units="meters").Not()


def train_year(year: int, region: ee.Geometry, seed: int) -> pd.DataFrame:
    """MCD64A1-labelled positives and 1:ratio negatives for a training year (cached)."""
    path = reference_dir() / "m03" / "v3_labels" / f"{year}.csv"
    if path.exists():
        return pd.read_csv(path)
    cfg = _cfg()
    crs = str(load_config()["crs"]["storage_utm_khentii"])
    cap = int(str(cfg["max_positives_per_year"]))
    ratio = int(str(cfg["negative_to_positive_ratio"]))
    cell_m = int(str(cfg["modis_cell_px"])) * 30.0
    forest = forest_image(year)
    burned = burned_year(year)
    rng = np.random.default_rng(seed + year)
    pos = stratified(forest.And(burned).selfMask(), 1, 3 * cap, region, seed + year)
    pos = thin(pos, cell_m, crs, rng)
    if len(pos) > cap:
        pos = pos.sample(n=cap, random_state=seed + year).reset_index(drop=True)
    frames = [pos.assign(label=1, source="MCD64A1")]
    if len(pos):
        neg_mask = forest.And(far_from(burned))
        neg = stratified(
            ee.Image(0).updateMask(neg_mask), 0, ratio * len(pos), region, seed + year + 1000
        )
        frames.append(neg.assign(label=0, source="random"))
    out = pd.concat(frames, ignore_index=True).assign(year=year)
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    log.info("%d: %d positives, %d negatives", year, out["label"].sum(), (out["label"] == 0).sum())
    return out


def test_year(year: int, det: pd.DataFrame, region: ee.Geometry, seed: int) -> pd.DataFrame:
    """VIIRS-labelled positives on forest and negatives for a holdout year (cached)."""
    path = reference_dir() / "m03" / "v3_labels" / f"{year}.csv"
    if path.exists():
        return pd.read_csv(path)
    cfg = _cfg()
    crs = str(load_config()["crs"]["storage_utm_khentii"])
    ratio = int(str(cfg["negative_to_positive_ratio"]))
    rng = np.random.default_rng(seed + year)
    forest = forest_image(year)
    d = det[det["year"] == year]
    conf = d[d["confidence"].isin(["n", "h"])].rename(
        columns={"longitude": "lon", "latitude": "lat"}
    )
    conf = thin(conf.sort_values(["acq_date", "acq_time"]), float(str(cfg["dedupe_m"])), crs, rng)
    on_forest = _sample_band(forest, conf[["lon", "lat"]])
    pos = conf[on_forest == 1][["lon", "lat"]].reset_index(drop=True)
    frames = [pos.assign(label=1, source="VIIRS")]
    if len(pos):
        # Painting thousands of detections over the region times out in Earth Engine, so the
        # burned-area exclusion runs there and the detection distance is checked locally.
        neg_mask = forest
        if year <= 2025:  # MCD64A1 complete through 2025
            neg_mask = forest.And(far_from(burned_year(year)))
        need = ratio * len(pos)
        cand = stratified(ee.Image(0).updateMask(neg_mask), 0, 2 * need, region, seed + year + 1000)
        min_d = float(str(cfg["negative_min_distance_m"]))
        keep = distance_to(cand, d, crs) >= min_d
        neg = cand[keep].head(need).reset_index(drop=True)
        frames.append(neg.assign(label=0, source="random"))
    out = pd.concat(frames, ignore_index=True).assign(year=year)
    path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path, index=False)
    log.info(
        "%d (holdout): %d positives, %d negatives",
        year,
        out["label"].sum(),
        (out["label"] == 0).sum(),
    )
    return out


def distance_to(pts: pd.DataFrame, det: pd.DataFrame, crs: str) -> np.ndarray:
    """Metres from each point to the nearest detection (``longitude``/``latitude``)."""
    if det.empty:
        return np.full(len(pts), np.inf)
    to_utm = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    px, py = to_utm.transform(pts["lon"].to_numpy(), pts["lat"].to_numpy())
    dx, dy = to_utm.transform(det["longitude"].to_numpy(), det["latitude"].to_numpy())
    dist, _ = cKDTree(np.column_stack([dx, dy])).query(np.column_stack([px, py]))
    return np.asarray(dist)


def _sample_band(image: ee.Image, pts: pd.DataFrame) -> np.ndarray:
    """Value of a one-band ``image`` at points (30 m), NaN where masked."""
    out = np.full(len(pts), np.nan)
    names: list[str] = image.bandNames().getInfo() or []
    band = str(names[0])
    for i in range(0, len(pts), BATCH):
        chunk = pts.iloc[i : i + BATCH]
        fc = ee.FeatureCollection(
            [
                ee.Feature(ee.Geometry.Point([float(r.lon), float(r.lat)]), {"k": int(k)})
                for k, r in zip(range(i, i + len(chunk)), chunk.itertuples(), strict=True)
            ]
        )
        got = ee.data.computeFeatures(
            {
                "expression": image.sampleRegions(collection=fc, scale=30, tileScale=4),
                "fileFormat": "PANDAS_DATAFRAME",
            }
        )
        if not got.empty:
            out[got["k"].to_numpy(dtype=int)] = got[band].to_numpy(dtype=float)
    return out


def add_gee_features(df: pd.DataFrame, region: ee.Geometry, seed: int) -> pd.DataFrame:
    """``GEE_FEATURES`` at each sample for its year (cached per year and batch)."""
    root = reference_dir() / "m03" / f"v3_features_seed{seed}"
    root.mkdir(parents=True, exist_ok=True)
    parts = []
    for year, group in df.groupby("year"):
        image = feature_image(region, int(year))
        for i in range(0, len(group), BATCH):
            path = root / f"{year}_{i:06d}.csv"
            chunk = group.iloc[i : i + BATCH]
            if not path.exists():
                fc = ee.FeatureCollection(
                    [
                        ee.Feature(
                            ee.Geometry.Point([float(r.lon), float(r.lat)]), {"sid": int(r.sid)}
                        )
                        for r in chunk.itertuples()
                    ]
                )
                got = ee.data.computeFeatures(
                    {
                        "expression": image.sampleRegions(collection=fc, scale=30, tileScale=4),
                        "fileFormat": "PANDAS_DATAFRAME",
                    }
                )
                got = got.drop(columns=[c for c in ("geo",) if c in got.columns])
                got.to_csv(path, index=False)
                log.info("features %d %d-%d: %d rows", year, i, i + len(chunk), len(got))
            parts.append(pd.read_csv(path))
    feats = pd.concat(parts, ignore_index=True)
    return df.merge(feats[["sid", *GEE_FEATURES]], on="sid", how="left")


def add_access(df: pd.DataFrame) -> pd.DataFrame:
    """OSM distances from the region raster (nearest 90 m pixel)."""
    with rasterio.open(data_dir() / "features" / "access_osm_region_m03.tif") as src:
        x, y = Transformer.from_crs("EPSG:4326", src.crs, always_xy=True).transform(
            df["lon"].to_numpy(), df["lat"].to_numpy()
        )
        vals = np.array(list(src.sample(zip(x, y, strict=True))), dtype=float)
    out = df.copy()
    out[ACCESS] = vals
    return out


def in_pilot(df: pd.DataFrame) -> np.ndarray:
    """True for samples inside the pilot AOI."""
    return np.asarray(contains_xy(load_pilot_aoi(), df["lon"].to_numpy(), df["lat"].to_numpy()))


def build() -> pd.DataFrame:
    """All v3 samples with features; cached CSV."""
    cfg = load_config()
    mcfg = cfg["m03_risk"]
    seed = int(cfg["validation"]["random_seed"])
    out_path = reference_dir() / "m03" / f"{SAMPLES_NAME}_seed{seed}.csv"
    if out_path.exists():
        return pd.read_csv(out_path)
    region = region_geometry()
    t0, t1 = (int(v) for v in mcfg["train_years"])
    s0, s1 = (int(v) for v in mcfg["test_years"])
    parts = [train_year(y, region, seed) for y in range(t0, t1 + 1)]
    det = pd.read_csv(reference_dir() / "firms" / "firms_region_m03.csv", dtype={"acq_time": str})
    det["year"] = det["acq_date"].str[:4].astype(int)
    parts += [test_year(y, det, region, seed) for y in range(s0, s1 + 1)]
    df = pd.concat([p for p in parts if len(p)], ignore_index=True)
    df["sid"] = np.arange(len(df))
    crs = str(cfg["crs"]["storage_utm_khentii"])
    block_m = float(cfg["validation"]["block_size_km"]) * 1000
    df["block_id"] = block_ids(df["lon"].to_numpy(), df["lat"].to_numpy(), crs, block_m)
    df["in_pilot"] = in_pilot(df)
    df = add_access(df)
    df = add_gee_features(df, region, seed)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_path, index=False)
    return df


def main() -> None:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    initialize()
    df = build()
    print(df.groupby(["year", "label"]).size().unstack(fill_value=0).to_string())
    print("pilot share:", round(float(df["in_pilot"].mean()), 3))


if __name__ == "__main__":
    main()
