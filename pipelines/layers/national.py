"""National layers and per-admin-unit statistics without Earth Engine (CLAUDE.md §4.1, §3).

User decision 2026-11-28: every aimag and sum gets forest numbers from global products; the
project's own Sentinel-2 models stay in the pilot. The module 01 reference sample decided the
product (docs/methods.md 1b.7, Stehman 2014): ESA WorldCover 2021 "tree cover" finds 74 % of
the pilot's forest (OA 85.7 %), Hansen treecover2000 >= 10 % only 39 %. Hence:

* ``national/tree_cover_2021.tif`` — WorldCover v200 (10 m) share of tree cover (class 10) in
  each 30 m cell, 0-100 (average of the 10 m indicator), 255 outside Mongolia.
* ``national/hansen_lossyear.tif`` — Hansen GFC v1.13 ``lossyear`` (1-25 = 2001-2025, 0 = no
  loss), nearest neighbour, 255 outside Mongolia.

Both on one 30 m grid in the equal-area projection EPSG:6933 (§3), so every cell is exactly
900 m^2 and areas are cell counts x 0.09 ha. ``national/admin_stats.json`` holds, for every
aimag and sum (geoBoundaries via ``data/aoi/admin_units.geojson``) and the country: area,
tree-cover area (sum of cell shares x 0.09 ha) and Hansen loss area by year, all from one
windowed pass at full resolution.

Tiles are downloaded once (HTTP, cached): WorldCover from the ESA open-data bucket, Hansen from
the GFC v1.13 bucket. Windows are processed in parallel; outputs are written window by window
and converted to COGs from disk, so memory stays bounded.

Usage::

    python -m pipelines.layers.national
"""

from __future__ import annotations

import json
import logging
import math
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.merge import merge
from rasterio.transform import Affine, from_origin
from rasterio.warp import reproject, transform_bounds
from rasterio.windows import Window
from rio_cogeo.cogeo import cog_translate, cog_validate
from rio_cogeo.profiles import cog_profiles
from shapely.geometry import box, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform as shp_transform

from pipelines.common.config import data_dir, load_config, load_datasets, reference_dir
from pipelines.common.http import download
from pipelines.ingest.hansen import fetch_tiles
from pipelines.layers.cog import LayerRecord, cog_dir, sha256_file, update_manifest

log = logging.getLogger("national")

CRS = "EPSG:6933"
SCALE_M = 30.0
CELL_HA = SCALE_M * SCALE_M / 10_000
WINDOW = 2048
NODATA = 255
TREE_CLASS = 10  # WorldCover v200 "Tree cover"
WC_NODATA = 0
WC_TILE_DEG = 3
LOSS_YEARS = 25  # Hansen v1.13: 1-25 = 2001-2025


@dataclass(frozen=True, slots=True)
class Zones:
    """Admin units in the national CRS, with their codes and zone ids (1-based)."""

    codes: list[str]
    levels: list[str]
    geoms: list[BaseGeometry]


def worldcover_tile_names(bounds: tuple[float, float, float, float]) -> list[str]:
    """3-degree WorldCover tile ids (south-west corner, e.g. ``N48E108``) covering ``bounds``."""
    minx, miny, maxx, maxy = bounds
    names = []
    lat = math.floor(miny / WC_TILE_DEG) * WC_TILE_DEG
    while lat < maxy:
        lon = math.floor(minx / WC_TILE_DEG) * WC_TILE_DEG
        while lon < maxx:
            ns = f"{'N' if lat >= 0 else 'S'}{abs(lat):02d}"
            ew = f"{'E' if lon >= 0 else 'W'}{abs(lon):03d}"
            names.append(f"{ns}{ew}")
            lon += WC_TILE_DEG
        lat += WC_TILE_DEG
    return names


def tile_box(name: str) -> BaseGeometry:
    """Lon/lat box of a WorldCover tile id."""
    lat = int(name[1:3]) * (1 if name[0] == "N" else -1)
    lon = int(name[4:7]) * (1 if name[3] == "E" else -1)
    return box(lon, lat, lon + WC_TILE_DEG, lat + WC_TILE_DEG)


def fetch_worldcover(country: BaseGeometry) -> list[Path]:
    """Download (cached) the WorldCover v200 tiles that intersect the country."""
    ds = load_datasets()["esa_worldcover"]
    template = str(ds["http_tiles"])
    out = reference_dir() / "worldcover" / "v200"
    paths = []
    for name in worldcover_tile_names(country.bounds):
        if not tile_box(name).intersects(country):
            continue
        paths.append(download(template.format(tile=name), out / f"{name}.tif"))
    return paths


def load_zones() -> tuple[BaseGeometry, Zones]:
    """Country geometry and all aimag/sum geometries, reprojected to the national CRS."""
    from pyproj import Transformer

    fc = json.loads((data_dir() / "aoi" / "admin_units.geojson").read_text(encoding="utf-8"))
    project = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform
    country = None
    codes, levels, geoms = [], [], []
    for f in fc["features"]:
        props = f["properties"]
        geom = shp_transform(project, shape(f["geometry"]).buffer(0))
        if props["level"] == "country":
            country = geom
        elif props["level"] in {"aimag", "sum"}:
            codes.append(str(props["code"]))
            levels.append(str(props["level"]))
            geoms.append(geom)
    if country is None:
        msg = "admin_units.geojson has no country feature"
        raise ValueError(msg)
    return country, Zones(codes, levels, geoms)


def national_grid(country: BaseGeometry) -> tuple[Affine, int, int]:
    """30 m grid snapped to multiples of the cell size, covering the country."""
    minx, miny, maxx, maxy = country.bounds
    x0 = math.floor(minx / SCALE_M) * SCALE_M
    y1 = math.ceil(maxy / SCALE_M) * SCALE_M
    width = math.ceil((maxx - x0) / SCALE_M)
    height = math.ceil((y1 - miny) / SCALE_M)
    return from_origin(x0, y1, SCALE_M, SCALE_M), width, height


def tree_share(wc: np.ndarray) -> np.ndarray:
    """10 m indicator in percent: 100 tree cover, 0 other class, ``NODATA`` where no data."""
    out = np.where(wc == TREE_CLASS, 100, 0).astype(np.uint8)
    out[wc == WC_NODATA] = NODATA
    return out


def zone_sums(
    ids: np.ndarray, share: np.ndarray, loss: np.ndarray, n_zones: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Per-zone cell count, tree-share sum (cells) and loss cells by year for one window.

    ``ids`` 0 = outside every zone; ``share`` 0-100 or ``NODATA``; ``loss`` 0-25 or ``NODATA``.
    """
    inside = ids > 0
    z = ids[inside].astype(np.int64)
    count = np.bincount(z, minlength=n_zones + 1)
    s = share[inside]
    valid = s != NODATA
    tree = np.bincount(z[valid], weights=s[valid] / 100.0, minlength=n_zones + 1)
    lo = loss[inside].astype(np.int64)
    has = (lo >= 1) & (lo <= LOSS_YEARS)
    by_year = np.bincount(
        z[has] * (LOSS_YEARS + 1) + lo[has], minlength=(n_zones + 1) * (LOSS_YEARS + 1)
    ).reshape(n_zones + 1, LOSS_YEARS + 1)
    return count, tree, by_year


_STATE: dict[str, Any] = {}


def _init_worker(
    wc_paths: list[str], loss_paths: list[str], country_wkb: bytes, zones: Zones
) -> None:
    from shapely import wkb

    _STATE["wc"] = wc_paths
    _STATE["loss"] = loss_paths
    _STATE["country"] = wkb.loads(country_wkb)
    _STATE["zones"] = zones


def _mosaic(
    paths: list[str], bbox4326: tuple[float, float, float, float], nodata: int
) -> tuple[np.ndarray, Affine] | None:
    """Mosaic of the tiles overlapping ``bbox4326`` (lon/lat), or None when none overlaps."""
    srcs = []
    for p in paths:
        src = rasterio.open(p)
        b = src.bounds
        if b.right <= bbox4326[0] or b.left >= bbox4326[2]:
            src.close()
            continue
        if b.top <= bbox4326[1] or b.bottom >= bbox4326[3]:
            src.close()
            continue
        srcs.append(src)
    if not srcs:
        return None
    try:
        arr, transform = merge(srcs, bounds=bbox4326, nodata=nodata)
    finally:
        for src in srcs:
            src.close()
    return arr[0], transform


def process_window(
    task: tuple[int, int, int, int, Affine],
) -> tuple[int, int, np.ndarray, np.ndarray, list[tuple[np.ndarray, np.ndarray, np.ndarray]]]:
    """Tree share and loss year for one output window, plus its zone sums per admin level."""
    row, col, height, width, transform = task
    zones: Zones = _STATE["zones"]
    bounds = rasterio.transform.array_bounds(height, width, transform)
    wbox = box(bounds[0], bounds[1], bounds[2], bounds[3])
    share = np.full((height, width), NODATA, dtype=np.uint8)
    loss = np.full((height, width), NODATA, dtype=np.uint8)
    empty: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    if not wbox.intersects(_STATE["country"]):
        return row, col, share, loss, empty
    inside = rasterize(
        [(mapping(_STATE["country"]), 1)], out_shape=(height, width), transform=transform
    ).astype(bool)
    west, south, east, north = transform_bounds(CRS, "EPSG:4326", *bounds, densify_pts=21)
    bbox = (west - 0.01, south - 0.01, east + 0.01, north + 0.01)
    wc = _mosaic(_STATE["wc"], bbox, WC_NODATA)
    if wc is not None:
        reproject(
            tree_share(wc[0]),
            share,
            src_transform=wc[1],
            src_crs="EPSG:4326",
            src_nodata=NODATA,
            dst_transform=transform,
            dst_crs=CRS,
            dst_nodata=NODATA,
            resampling=Resampling.average,
        )
    lo = _mosaic(_STATE["loss"], bbox, NODATA)
    if lo is not None:
        reproject(
            lo[0],
            loss,
            src_transform=lo[1],
            src_crs="EPSG:4326",
            src_nodata=NODATA,
            dst_transform=transform,
            dst_crs=CRS,
            dst_nodata=NODATA,
            resampling=Resampling.nearest,
        )
    share[~inside] = NODATA
    loss[~inside] = NODATA
    sums = [zone_sums(inside.astype(np.int32), share, loss, 1)]
    for level in ("aimag", "sum"):
        idx = [i for i, lv in enumerate(zones.levels) if lv == level]
        shapes = [
            (mapping(zones.geoms[i]), k + 1)
            for k, i in enumerate(idx)
            if zones.geoms[i].intersects(wbox)
        ]
        ids = (
            rasterize(shapes, out_shape=(height, width), transform=transform, dtype="int32")
            if shapes
            else np.zeros((height, width), dtype=np.int32)
        )
        sums.append(zone_sums(ids, share, loss, len(idx)))
    return row, col, share, loss, sums


def _open_out(path: Path, width: int, height: int, transform: Affine, name: str) -> Any:
    path.parent.mkdir(parents=True, exist_ok=True)
    dst = rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=width,
        height=height,
        count=1,
        dtype="uint8",
        crs=CRS,
        transform=transform,
        nodata=NODATA,
        tiled=True,
        blockxsize=512,
        blockysize=512,
        compress="deflate",
        BIGTIFF="YES",
    )
    dst.set_band_description(1, name)
    return dst


def to_cog(src: Path, dest: Path, resampling: Literal["nearest", "average", "max"]) -> Path:
    """Convert a tiled GeoTIFF on disk to a validated COG (temp files, not RAM)."""
    profile = dict(cog_profiles.get("deflate"))  # type: ignore[no-untyped-call]
    profile.update({"blockxsize": 512, "blockysize": 512, "BIGTIFF": "IF_SAFER"})
    cog_translate(
        str(src),
        str(dest),
        profile,
        overview_resampling=resampling,
        in_memory=False,
        quiet=True,
        config={"GDAL_TIFF_INTERNAL_MASK": True, "GDAL_NUM_THREADS": "ALL_CPUS"},
    )
    ok, errors, _ = cog_validate(str(dest))
    if not ok:
        msg = f"invalid COG {dest}: {errors}"
        raise RuntimeError(msg)
    return dest


def build(workers: int) -> dict[str, Any]:
    """Run the national pass; returns the statistics written to ``admin_stats.json``."""
    from pyproj import Transformer
    from shapely import wkb

    country, zones = load_zones()
    country4326 = shp_transform(
        Transformer.from_crs(CRS, "EPSG:4326", always_xy=True).transform, country
    )
    wc_paths = [str(p) for p in fetch_worldcover(country4326)]
    loss_paths = [str(p) for p in fetch_tiles("lossyear", country4326.bounds)]
    log.info("tiles: WorldCover %d, Hansen lossyear %d", len(wc_paths), len(loss_paths))
    transform, width, height = national_grid(country)
    log.info("national grid %s %dx%d @ %.0f m", CRS, width, height, SCALE_M)
    tasks = []
    for r in range(0, height, WINDOW):
        for c in range(0, width, WINDOW):
            h, w = min(WINDOW, height - r), min(WINDOW, width - c)
            tasks.append((r, c, h, w, rasterio.windows.transform(Window(c, r, w, h), transform)))
    tmp = cog_dir() / "national" / "_tmp"
    share_tmp = _open_out(tmp / "tree_cover.tif", width, height, transform, "tree_cover_pct")
    loss_tmp = _open_out(tmp / "lossyear.tif", width, height, transform, "hansen_lossyear")
    levels = ("aimag", "sum")
    idx = {lv: [i for i, z in enumerate(zones.levels) if z == lv] for lv in levels}
    totals = {
        lv: [
            np.zeros(len(idx[lv]) + 1, dtype=np.int64),
            np.zeros(len(idx[lv]) + 1),
            np.zeros((len(idx[lv]) + 1, LOSS_YEARS + 1), dtype=np.int64),
        ]
        for lv in levels
    }
    country_tot = [
        np.zeros(2, dtype=np.int64),
        np.zeros(2),
        np.zeros((2, LOSS_YEARS + 1), np.int64),
    ]
    done = 0
    with ProcessPoolExecutor(
        max_workers=workers,
        initializer=_init_worker,
        initargs=(wc_paths, loss_paths, wkb.dumps(country), zones),
    ) as pool:
        for row, col, share, loss, sums in pool.map(process_window, tasks, chunksize=1):
            win = Window(col, row, share.shape[1], share.shape[0])
            share_tmp.write(share, 1, window=win)
            loss_tmp.write(loss, 1, window=win)
            if not sums:
                done += 1
                continue
            for k in range(3):
                country_tot[k] += sums[0][k]
            for lv, part in zip(levels, sums[1:], strict=True):
                for k in range(3):
                    totals[lv][k] += part[k]
            done += 1
            if done % 25 == 0:
                log.info("windows %d/%d", done, len(tasks))
    share_tmp.close()
    loss_tmp.close()
    stats: dict[str, Any] = {}
    for lv in levels:
        count, tree, by_year = totals[lv]
        for k, i in enumerate(idx[lv], start=1):
            stats[zones.codes[i]] = _unit_stats(int(count[k]), float(tree[k]), by_year[k])
    country_code = _country_code()
    stats[country_code] = _unit_stats(
        int(country_tot[0][1]), float(country_tot[1][1]), country_tot[2][1]
    )
    out_dir = cog_dir() / "national"
    to_cog(tmp / "tree_cover.tif", out_dir / "tree_cover_2021.tif", "average")
    to_cog(tmp / "lossyear.tif", out_dir / "hansen_lossyear.tif", "nearest")
    for f in tmp.glob("*.tif"):
        f.unlink()
    tmp.rmdir()
    return stats


def _unit_stats(cells: int, tree_cells: float, by_year: np.ndarray) -> dict[str, Any]:
    return {
        "area_ha": round(cells * CELL_HA, 1),
        "tree_cover_ha": round(tree_cells * CELL_HA, 1),
        "loss_ha_by_year": {
            str(2000 + y): round(int(by_year[y]) * CELL_HA, 2)
            for y in range(1, LOSS_YEARS + 1)
            if by_year[y]
        },
    }


def _country_code() -> str:
    fc = json.loads((data_dir() / "aoi" / "admin_units.geojson").read_text(encoding="utf-8"))
    return next(
        str(f["properties"]["code"])
        for f in fc["features"]
        if f["properties"]["level"] == "country"
    )


def records() -> list[LayerRecord]:
    """Manifest entries of the two national layers (extent ``national``)."""
    ds = load_datasets()
    wc, hansen = ds["esa_worldcover"], ds["hansen_gfc"]
    out = cog_dir() / "national"
    return [
        LayerRecord(
            module="m01",
            slug="national-tree-cover",
            title_mn="Модны бүрхэвч, 2021 (ESA WorldCover, улсын хэмжээ)",
            title_en="Tree cover, 2021 (ESA WorldCover, national)",
            unit="%",
            cog_path="/data/cog/national/tree_cover_2021.tif",
            dataset_version="ESA WorldCover v200 (2021), 10 m -> 30 m share, EPSG:6933",
            source_attribution=str(wc["attribution"]),
            license=str(wc["license"]),
            palette="tree_share",
            legend_json={
                "type": "ranges",
                "bidx": 1,
                # Display classes of the 0-100 share: sparse (10-49 %) and dense (>= 50 %).
                "ranges": [[10, 49], [50, 100]],
                "temporal": "static",
                "pilot_accuracy": "methods 1b.7 (Stehman 2014): OA 85.7 %, PA forest 74.4 %",
            },
            year=2021,
            date_start="2021-01-01",
            date_end="2021-12-31",
            sha256=sha256_file(out / "tree_cover_2021.tif"),
            extent="national",
        ),
        LayerRecord(
            module="m02",
            slug="national-loss-year",
            title_mn="Модны бүрхэвчийн хорогдлын он (Hansen, улсын хэмжээ)",
            title_en="Tree cover loss year (Hansen, national)",
            unit="year",
            cog_path="/data/cog/national/hansen_lossyear.tif",
            dataset_version=f"Hansen GFC {hansen['version']} lossyear, 30 m EPSG:6933",
            source_attribution=str(hansen["attribution"]),
            license=str(hansen["license"]),
            palette="magma",
            legend_json={
                "type": "ramp",
                "colormap": "magma",
                "bidx": 1,
                "rescale": [1, LOSS_YEARS],
                "value_offset": 2000,
                "labels": {"1": "2001", str(LOSS_YEARS): str(2000 + LOSS_YEARS)},
                "temporal": "cumulative",
            },
            date_start="2001-01-01",
            date_end=f"{2000 + LOSS_YEARS}-12-31",
            sha256=sha256_file(out / "hansen_lossyear.tif"),
            extent="national",
        ),
    ]


def main() -> None:
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="National WorldCover / Hansen layers")
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--records-only", action="store_true", help="rewrite the manifest only")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if not args.records_only:
        stats = build(args.workers)
        dest = data_dir() / "national" / "admin_stats.json"
        dest.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "crs": CRS,
            "cell_ha": CELL_HA,
            "tree_cover": "ESA WorldCover v200 2021 class 10 share",
            "loss": "Hansen GFC v1.13 lossyear",
            "units": stats,
        }
        dest.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
        log.info("wrote %s (%d units)", dest, len(stats))
    update_manifest(records())
    _ = load_config()  # config must parse before the manifest is used by the backend


if __name__ == "__main__":
    main()
