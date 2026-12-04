"""National forest reference sample (plan 2026-12-01 #1; CLAUDE.md §7.8, §8).

Mongolia's forest reference level (FREL 2018) measured forest area from a stratified sample of
points interpreted visually in Collect Earth. This module draws the same kind of sample for the
whole country so that any national forest map (WorldCover today, the embedding model v3
tomorrow) can be scored with Stehman (2014) and forest area estimated with a 95 % CI.

Strata from ESA WorldCover 2021 tree share on the national 30 m EPSG:6933 grid
(``national/tree_cover_2021.tif``, ``pipelines/layers/national.py``):

1. ``forest`` — tree share >= ``forest_share_pct`` (the alert rule's majority);
2. ``mixed``  — 0 < share < ``forest_share_pct`` (edges, sparse larch WorldCover splits);
3. ``near``   — share 0 within ``near_forest_km`` of a forest cell (where WorldCover misses
   sparse larch: pilot PA 76 %);
4. ``far``    — share 0 farther away (most of the country, almost no forest).

Sample sizes per stratum are fixed in config; cells are drawn by simple random sampling inside
each stratum (fixed seed) in two windowed passes, so memory stays bounded on the ~3 billion
cell grid. Sample ids are shuffled so the order does not reveal the stratum (blind design).

Outputs (``data/reference/m01/national_<year>/``): ``key.csv`` (stratum, kept by ML3),
``interpreter_a.csv`` / ``interpreter_b.csv`` (blind), ``footprints.geojson``/``.kml``,
``design.json`` (cells and area per stratum), ``public.json`` (chips per sample) and
``chips/*.png``.

``--train`` draws a separate **training-only** sample (``national_<year>_train/``, ids ``T…``)
in the strata where the national model errs (mixed, near), at least ``train.min_distance_km``
from every reference point; it feeds ``m01_national.py`` and is never used to score a map.

Usage::

    python -m pipelines.validation.national_sample                    # draw the sample
    python -m pipelines.validation.national_sample --chips            # S2 chips (GEE)
    python -m pipelines.validation.national_sample --train            # training-only sample
    python -m pipelines.validation.national_sample --train --chips    # its chips (GEE)
"""

from __future__ import annotations

import argparse
import json
import logging
import math
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from rasterio.windows import Window
from scipy.ndimage import distance_transform_edt

from pipelines.common.config import load_config, reference_dir
from pipelines.layers.cog import cog_dir, sha256_file
from pipelines.layers.national import CELL_HA, CRS, NODATA, SCALE_M
from pipelines.validation.reference_sample import (
    footprint_lonlat,
    write_blind_sheet,
    write_kml,
)

log = logging.getLogger("national_sample")

STRATA = ("forest", "mixed", "near", "far")  # codes 1-4; 0 = outside the country
LAYER = "national/tree_cover_2021.tif"


def _cfg() -> dict[str, Any]:
    return dict(load_config()["national_reference"])


def out_dir(year: int | None = None) -> Path:
    """Folder of the national design."""
    year = int(_cfg()["year"]) if year is None else year
    return reference_dir() / "m01" / f"national_{year}"


def strata_codes(share: np.ndarray, forest_pct: float, near_cells: float) -> np.ndarray:
    """Stratum code (0-4) of every cell of a tree-share window (0-100, ``NODATA`` outside)."""
    valid = share != NODATA
    forest = valid & (share >= forest_pct)
    out = np.zeros(share.shape, dtype=np.uint8)
    out[forest] = 1
    out[valid & ~forest & (share > 0)] = 2
    zero = valid & (share == 0)
    if forest.any():
        dist = distance_transform_edt(~forest)
        out[zero & (dist <= near_cells)] = 3
        out[zero & (dist > near_cells)] = 4
    else:
        out[zero] = 4
    return out


def _window_strata(
    task: tuple[str, int, int, int, int, int, float, float],
) -> tuple[int, int, np.ndarray]:
    """Strata of one window, read with a halo wide enough for the near-forest distance."""
    path, row, col, h, w, halo, forest_pct, near_cells = task
    with rasterio.open(path) as src:
        win = Window(col - halo, row - halo, w + 2 * halo, h + 2 * halo)
        share = src.read(1, window=win, boundless=True, fill_value=NODATA)
    codes = strata_codes(share, forest_pct, near_cells)
    return row, col, codes[halo : halo + h, halo : halo + w]


def pick_ranks(
    counts: np.ndarray, allocation: list[int], rng: np.random.Generator
) -> list[np.ndarray]:
    """Sorted random ranks (0-based, within each stratum's raster order) to sample."""
    out = []
    for k, n in enumerate(allocation, start=1):
        size = min(int(n), int(counts[k]))
        out.append(
            np.sort(rng.choice(int(counts[k]), size=size, replace=False))
            if size
            else np.array([], dtype=np.int64)
        )
    return out


def select_in_window(
    codes: np.ndarray, offsets: np.ndarray, ranks: list[np.ndarray]
) -> list[tuple[int, int, int]]:
    """(stratum, row, col) of the cells of this window whose running rank was drawn.

    ``offsets[k]`` is the number of stratum-k cells seen in earlier windows; it is advanced.
    """
    picked = []
    flat = codes.ravel()
    for k in range(1, len(STRATA) + 1):
        idx = np.flatnonzero(flat == k)
        lo, hi = int(offsets[k]), int(offsets[k]) + idx.size
        r = ranks[k - 1]
        sel = r[(r >= lo) & (r < hi)] - lo
        for i in idx[sel]:
            picked.append((k, int(i // codes.shape[1]), int(i % codes.shape[1])))
        offsets[k] = hi
    return picked


def train_dir(year: int | None = None) -> Path:
    """Folder of the training-only sample (``--train``); never used to score a map."""
    return out_dir(year).with_name(out_dir(year).name + "_train")


def far_enough(
    lonlat: np.ndarray, reference_lonlat: np.ndarray, min_distance_m: float
) -> np.ndarray:
    """True where a point is at least ``min_distance_m`` from every reference point.

    Distances in the equal-area EPSG:6933 metres of the national grid; keeps training points
    out of the reference points' neighbourhood so block CV and the accuracy stay independent.
    """
    if not len(lonlat) or not len(reference_lonlat):
        return np.ones(len(lonlat), dtype=bool)
    from scipy.spatial import cKDTree

    to_m = Transformer.from_crs("EPSG:4326", CRS, always_xy=True)
    ref = np.column_stack(to_m.transform(reference_lonlat[:, 0], reference_lonlat[:, 1]))
    pts = np.column_stack(to_m.transform(lonlat[:, 0], lonlat[:, 1]))
    dist, _ = cKDTree(ref).query(pts, k=1)
    return np.asarray(dist >= min_distance_m)


def build() -> dict[str, Any]:
    """Draw the national reference sample and write the design files."""
    cfg = _cfg()
    seed = int(load_config()["validation"]["random_seed"])
    allocation = [int(cfg["allocation"][s]) for s in STRATA]
    return _draw(out_dir(), allocation, seed, prefix="N", blind_sheets=("a", "b"))


def build_train() -> dict[str, Any]:
    """Draw the training-only sample in the hard strata (mixed, near) away from the reference.

    Block CV of the national model put 69 % of its errors in the ``mixed`` stratum and most
    omitted forest in ``near``; new labels there teach sparse larch and forest edges. Cells are
    oversampled by ``oversample``, those closer than ``min_distance_km`` to a reference point
    dropped, and the first ``allocation`` kept per stratum (one interpreter is enough).
    """
    cfg = _cfg()
    train = dict(cfg["train"])
    seed = int(load_config()["validation"]["random_seed"]) + int(train["seed_offset"])
    target = [int(train["allocation"].get(s, 0)) for s in STRATA]
    over = float(train["oversample"])
    allocation = [math.ceil(n * over) for n in target]
    key = pd.read_csv(out_dir() / "key.csv")
    exclude = key[["lon", "lat"]].to_numpy(dtype=float)
    return _draw(
        train_dir(),
        allocation,
        seed,
        prefix="T",
        blind_sheets=("a",),
        exclude=(exclude, float(train["min_distance_km"]) * 1000),
        keep=target,
        purpose="training only: never used to score a map (CLAUDE.md §8)",
    )


def _draw(
    root: Path,
    allocation: list[int],
    seed: int,
    *,
    prefix: str,
    blind_sheets: tuple[str, ...],
    exclude: tuple[np.ndarray, float] | None = None,
    keep: list[int] | None = None,
    purpose: str = "reference: stratified random sample for accuracy and area (§7.8)",
) -> dict[str, Any]:
    """Draw ``allocation`` cells per stratum and write key, sheets, footprints and design."""
    cfg = _cfg()
    year = int(cfg["year"])
    rng = np.random.default_rng(seed)
    layer = cog_dir() / LAYER
    window = int(cfg["window"])
    forest_pct = float(cfg["forest_share_pct"])
    near_cells = float(cfg["near_forest_km"]) * 1000 / SCALE_M
    halo = math.ceil(near_cells) + 1
    with rasterio.open(layer) as src:
        transform, width, height = src.transform, src.width, src.height
        profile = {
            "driver": "GTiff",
            "width": width,
            "height": height,
            "count": 1,
            "dtype": "uint8",
            "crs": src.crs,
            "transform": transform,
            "nodata": 0,
            "tiled": True,
            "blockxsize": 512,
            "blockysize": 512,
            "compress": "deflate",
            "BIGTIFF": "YES",
        }
    tasks = [
        (
            str(layer),
            r,
            c,
            min(window, height - r),
            min(window, width - c),
            halo,
            forest_pct,
            near_cells,
        )
        for r in range(0, height, window)
        for c in range(0, width, window)
    ]
    root.mkdir(parents=True, exist_ok=True)
    strata_path = root / "_strata.tif"
    counts = np.zeros(len(STRATA) + 1, dtype=np.int64)
    log.info("pass 1: %d windows of %d px over %dx%d cells", len(tasks), window, width, height)
    with (
        rasterio.open(strata_path, "w", **profile) as dst,
        ProcessPoolExecutor(max_workers=int(cfg["workers"])) as pool,
    ):
        for i, (row, col, codes) in enumerate(
            pool.map(_window_strata, tasks, chunksize=2), start=1
        ):
            dst.write(codes, 1, window=Window(col, row, codes.shape[1], codes.shape[0]))
            counts += np.bincount(codes.ravel(), minlength=len(STRATA) + 1)
            if i % 100 == 0:
                log.info("windows %d/%d", i, len(tasks))
    ranks = pick_ranks(counts, allocation, rng)
    offsets = np.zeros(len(STRATA) + 1, dtype=np.int64)
    picked: list[tuple[int, int, int]] = []
    log.info("pass 2: selecting %d cells", sum(len(r) for r in ranks))
    with rasterio.open(strata_path) as src:
        for _, row, col, h, w, *_rest in tasks:
            codes = src.read(1, window=Window(col, row, w, h))
            picked += [(k, row + r, col + c) for k, r, c in select_in_window(codes, offsets, ranks)]
    strata_path.unlink()
    to_geo = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
    if exclude is not None:
        centres = np.array(
            [to_geo.transform(*(transform * (c + 0.5, r + 0.5))) for _, r, c in picked]
        ).reshape(-1, 2)
        ok = far_enough(centres, exclude[0], exclude[1])
        log.info("dropped %d cells near reference points", int((~ok).sum()))
        picked = [p for p, good in zip(picked, ok, strict=True) if good]
    if keep is not None:  # first `keep[k]` per stratum (draw order is already random)
        mixed_order = rng.permutation(len(picked))
        taken = np.zeros(len(STRATA) + 1, dtype=np.int64)
        kept: list[tuple[int, int, int]] = []
        for j in mixed_order:
            k = picked[j][0]
            if taken[k] < keep[k - 1]:
                kept.append(picked[j])
                taken[k] += 1
        picked = kept
    with rasterio.open(layer) as src:
        shares = [int(next(src.sample([transform * (c + 0.5, r + 0.5)]))[0]) for _, r, c in picked]
    order = rng.permutation(len(picked))
    rows: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []
    for n, j in enumerate(order, start=1):
        k, r, c = picked[j]
        x, y = transform * (c + 0.5, r + 0.5)
        lon, lat = to_geo.transform(x, y)
        sid = f"{prefix}{n:04d}"
        rows.append(
            {
                "sample_id": sid,
                "lon": round(lon, 7),
                "lat": round(lat, 7),
                "row": r,
                "col": c,
                "stratum": k,
                "stratum_name": STRATA[k - 1],
                "tree_share_pct": shares[j],
                "worldcover_class": int(k == 1),
                "block_id": f"{math.floor(x / 10_000)}_{math.floor(y / 10_000)}",
            }
        )
        ring = footprint_lonlat(transform, r, c, to_geo)
        features.append(
            {
                "type": "Feature",
                "properties": {"sample_id": sid},
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            }
        )
    key = pd.DataFrame(rows).sort_values("sample_id")
    key.to_csv(root / "key.csv", index=False)
    for who in blind_sheets:
        sheet = root / f"interpreter_{who}.csv"
        if not sheet.exists():  # never overwrite answers
            write_blind_sheet(sheet, key)
    fc = {
        "type": "FeatureCollection",
        "features": sorted(features, key=lambda f: str(f["properties"]["sample_id"])),
    }
    (root / "footprints.geojson").write_text(json.dumps(fc) + "\n", encoding="utf-8")
    write_kml(root / "footprints.geojson", root / "footprints.kml")
    design: dict[str, Any] = {
        "year": year,
        "seed": seed,
        "layer": LAYER,
        "layer_sha256": sha256_file(layer),
        "crs": CRS,
        "cell_ha": CELL_HA,
        "forest_share_pct": forest_pct,
        "near_forest_km": float(cfg["near_forest_km"]),
        "strata": list(STRATA),
        "stratum_cells": [int(v) for v in counts[1:]],
        "stratum_area_ha": [round(float(v) * CELL_HA, 1) for v in counts[1:]],
        "allocation": [int(sum(1 for p in picked if p[0] == k)) for k in range(1, len(STRATA) + 1)],
        "estimator": "Stehman (2014) stratified; strata = WorldCover 2021 share classes",
        "purpose": purpose,
    }
    if exclude is not None:
        design["min_distance_to_reference_m"] = exclude[1]
    (root / "design.json").write_text(json.dumps(design, indent=2) + "\n", encoding="utf-8")
    log.info("%s: %s", root.name, json.dumps(dict(zip(STRATA, design["allocation"], strict=True))))
    return design


def build_chips(root: Path | None = None) -> int:
    """Summer and autumn S2 chips for every sample, plus ``public.json`` for the loader."""
    from pipelines.gee.session import initialize
    from pipelines.validation.chips import fetch_all, season_chips

    initialize()
    cfg = _cfg()
    root = out_dir() if root is None else root
    key = pd.read_csv(root / "key.csv")
    chips = []
    public: dict[str, Any] = {}
    for s in key.itertuples():
        mine = season_chips(
            root / "chips", str(s.sample_id), float(s.lon), float(s.lat), int(cfg["year"])
        )
        chips += mine
        public[str(s.sample_id)] = {
            "chips": [{"kind": c.path.stem.split("_", 1)[1], "file": c.path.name} for c in mine]
        }
    n = fetch_all(chips)
    (root / "public.json").write_text(json.dumps(public, indent=1) + "\n", encoding="utf-8")
    return n


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="National forest reference sample")
    parser.add_argument("--chips", action="store_true", help="compute S2 chips (Earth Engine)")
    parser.add_argument(
        "--train", action="store_true", help="the training-only sample (hard strata)"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if args.chips:
        print(f"chips computed: {build_chips(train_dir() if args.train else None)}")
    else:
        print(json.dumps(build_train() if args.train else build(), indent=2))


if __name__ == "__main__":
    main()
