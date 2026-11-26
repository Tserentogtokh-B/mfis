"""OpenStreetMap access features for module 03: distance to roads and settlements (§4.1, §7.4).

Source: Geofabrik Mongolia "free" shapefile extract (dated file pinned in
``datasets.yaml: osm.http``; ODbL). Layers ``gis_osm_roads_free_1`` (vehicle roads and tracks;
footways, paths, cycleways, steps and pedestrian ways excluded) and ``gis_osm_places_free_1``
(settlement points: national capital, city, town, village, hamlet).

Output ``data/features/access_osm.tif`` on the shared 30 m AOI grid (float32, km):
``dist_road_km``, ``dist_settlement_km``. Distances are Euclidean in the storage UTM zone and
computed on a grid padded by ``PAD_M`` so features just outside the AOI count.

``--region m03`` writes ``access_osm_region_m03.tif`` over the module 03 training region at
``m03_risk.training_region.distance_scale_m`` (same CRS and method).

Usage::

    python -m pipelines.ingest.osm
    python -m pipelines.ingest.osm --region m03
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.features import rasterize
from scipy.ndimage import distance_transform_edt
from shapely.geometry.base import BaseGeometry

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.aoi.region import load_training_region
from pipelines.common.config import data_dir, load_config, load_datasets, reference_dir
from pipelines.common.grid import Grid, grid_for
from pipelines.common.http import download

log = logging.getLogger("osm")

PAD_M = 15_000.0
SCALE_M = 30.0
NON_VEHICLE = {"footway", "path", "cycleway", "steps", "pedestrian", "bridleway"}
SETTLEMENTS = {"national_capital", "city", "town", "village", "hamlet"}
BANDS = ["dist_road_km", "dist_settlement_km"]


def fetch_extract() -> Path:
    """Download (cached) the pinned Geofabrik shapefile extract."""
    url = str(load_datasets()["osm"]["http"])
    return download(url, reference_dir() / "osm" / url.rsplit("/", 1)[-1])


def read_layer(
    zip_path: Path, layer: str, bbox: tuple[float, float, float, float]
) -> gpd.GeoDataFrame:
    """One shapefile layer from the zip, filtered to ``bbox`` (EPSG:4326)."""
    return gpd.read_file(f"/vsizip/{zip_path.as_posix()}/{layer}.shp", bbox=bbox)


def distance_km(geoms: gpd.GeoSeries, grid: Grid) -> np.ndarray:
    """Euclidean distance (km) from every pixel centre to the nearest rasterized feature."""
    shape = (grid.height, grid.width)
    if geoms.empty:
        return np.full(shape, np.inf, dtype=np.float32)
    burned = rasterize(
        ((g, 1) for g in geoms),
        out_shape=shape,
        transform=grid.transform,
        fill=0,
        all_touched=True,
        dtype="uint8",
    )
    dist_px = distance_transform_edt(burned == 0)
    return (dist_px * grid.scale / 1000.0).astype(np.float32)


def crop_to(arr: np.ndarray, outer: Grid, inner: Grid) -> np.ndarray:
    """Window of ``arr`` (on ``outer``) that matches ``inner`` (same scale, snapped origins)."""
    col0 = round((inner.transform.c - outer.transform.c) / outer.scale)
    row0 = round((outer.transform.f - inner.transform.f) / outer.scale)
    return arr[row0 : row0 + inner.height, col0 : col0 + inner.width]


def build(
    geom: BaseGeometry | None = None, scale_m: float = SCALE_M, name: str = "access_osm"
) -> Path:
    """Write ``data/features/<name>.tif`` over ``geom`` (default: the pilot AOI, 30 m)."""
    crs = str(load_config()["crs"]["storage_utm_khentii"])
    area = load_pilot_aoi() if geom is None else geom
    grid = grid_for(area, crs, scale_m)
    outer = grid_for(area, crs, scale_m, pad_m=PAD_M)
    minx, miny, maxx, maxy = area.bounds
    bbox = (minx - 0.3, miny - 0.3, maxx + 0.3, maxy + 0.3)  # > PAD_M at 46-51 N
    zip_path = fetch_extract()
    roads = read_layer(zip_path, "gis_osm_roads_free_1", bbox)
    roads = roads[~roads["fclass"].isin(NON_VEHICLE)].to_crs(crs)
    places = read_layer(zip_path, "gis_osm_places_free_1", bbox)
    places = places[places["fclass"].isin(SETTLEMENTS)].to_crs(crs)
    log.info("OSM: %d road segments, %d settlements", len(roads), len(places))
    stack = np.stack(
        [
            crop_to(distance_km(roads.geometry, outer), outer, grid),
            crop_to(distance_km(places.geometry, outer), outer, grid),
        ]
    )
    dest = data_dir() / "features" / f"{name}.tif"
    dest.parent.mkdir(parents=True, exist_ok=True)
    profile = {
        "driver": "GTiff",
        "height": grid.height,
        "width": grid.width,
        "count": 2,
        "dtype": "float32",
        "crs": crs,
        "transform": grid.transform,
        "compress": "deflate",
        "tiled": True,
        "blockxsize": 512,
        "blockysize": 512,
    }
    with rasterio.open(dest, "w", **profile) as dst:
        dst.write(stack)
        dst.descriptions = tuple(BANDS)
        dst.update_tags(source=zip_path.name, license="ODbL 1.0")
    log.info("wrote %s (%dx%d)", dest, grid.width, grid.height)
    return dest


def region_path() -> Path:
    """Distance raster over the module 03 training region."""
    return data_dir() / "features" / "access_osm_region_m03.tif"


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="OSM access distances")
    parser.add_argument("--region", choices=["m03"], help="module 03 training region")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.region == "m03":
        scale = float(load_config()["m03_risk"]["training_region"]["distance_scale_m"])
        build(load_training_region(), scale, region_path().stem)
    else:
        build()


if __name__ == "__main__":
    main()
