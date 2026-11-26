"""Stratified random reference sample for the module 01 forest map (CLAUDE.md §7.8, §8).

Design (Olofsson et al. 2014):

* strata = map classes of ``m01/forest_<year>.tif`` band 1 (0 non-forest, 1 forest);
* total size from eq. 7.8c with conjectured user's accuracies (``m01_mapping.reference``),
  proportional allocation with a minimum per class;
* simple random selection of pixels inside each stratum (fixed seed), excluding pixels within
  ``exclude_training_radius_px`` of any training point (§8: no overlap with training labels).

Outputs (``data/reference/m01/reference_<year>/``):

* ``key.csv`` — sample id, pixel centre, 30 m footprint, **map class**, block id (kept by ML3;
  never shown to interpreters);
* ``interpreter_a.csv`` / ``interpreter_b.csv`` — blind sheets without the map class;
* ``footprints.geojson`` — 30 m pixel squares for QGIS (no map class);
* ``footprints.kml`` — the same squares for Google Earth Pro (yellow outlines, named by
  ``sample_id``; its historical imagery slider shows the 2025 situation);
* ``design.json`` — weights, sample size, allocation, seed.

Interpretation protocol: ``docs/reference_protocol.md``. Accuracy and area:
``python -m pipelines.validation.m01_accuracy``.

Usage::

    python -m pipelines.validation.reference_sample          # draw (or redraw) the sample
    python -m pipelines.validation.reference_sample --kml    # only re-export footprints.kml
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import numpy as np
import pandas as pd
import rasterio
from pyproj import Transformer
from rasterio.transform import Affine
from scipy.ndimage import binary_dilation

from pipelines.common.config import load_config, reference_dir
from pipelines.layers.cog import cog_dir
from pipelines.models.m01_train import block_ids
from pipelines.validation.area_estimation import allocate, sample_size

log = logging.getLogger("reference_sample")

CLASSES = ("nonforest", "forest")  # map value 0, 1
NODATA = 255
BLIND_COLUMNS = ["sample_id", "lon", "lat", "label", "tree_cover_pct", "imagery", "notes"]


def training_exclusion(
    points_lonlat: np.ndarray, transform: Affine, shape: tuple[int, int], crs: str, radius_px: int
) -> np.ndarray:
    """Boolean grid that is True within ``radius_px`` pixels of any training point."""
    to_utm = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    x, y = to_utm.transform(points_lonlat[:, 0], points_lonlat[:, 1])
    inv = ~transform
    cols, rows = inv @ (np.asarray(x), np.asarray(y))
    r = np.floor(rows).astype(int)
    c = np.floor(cols).astype(int)
    ok = (r >= 0) & (r < shape[0]) & (c >= 0) & (c < shape[1])
    hit = np.zeros(shape, dtype=bool)
    hit[r[ok], c[ok]] = True
    if radius_px <= 0:
        return hit
    return binary_dilation(hit, iterations=radius_px)


def draw(
    classes: np.ndarray,
    eligible: np.ndarray,
    allocation: list[int],
    seed: int,
) -> list[tuple[int, int, int]]:
    """Simple random pixels per stratum: ``(class, row, col)`` sorted by class then index."""
    rng = np.random.default_rng(seed)
    picks: list[tuple[int, int, int]] = []
    for k, n_k in enumerate(allocation):
        flat = np.flatnonzero((classes == k) & eligible)
        if flat.size < n_k:
            msg = f"stratum {CLASSES[k]} has {flat.size} eligible pixels < {n_k}"
            raise ValueError(msg)
        chosen = np.sort(rng.choice(flat, size=n_k, replace=False))
        rows, cols = np.unravel_index(chosen, classes.shape)
        picks.extend((k, int(r), int(c)) for r, c in zip(rows, cols, strict=True))
    return picks


def footprint_lonlat(
    transform: Affine, row: int, col: int, to_geo: Transformer
) -> list[list[float]]:
    """Closed ring (lon, lat) of a pixel's square footprint."""
    corners = [(col, row), (col + 1, row), (col + 1, row + 1), (col, row + 1), (col, row)]
    ring = []
    for cc, rr in corners:
        x, y = transform @ (cc, rr)
        lon, lat = to_geo.transform(x, y)
        ring.append([round(lon, 7), round(lat, 7)])
    return ring


def build(year: int | None = None) -> dict[str, Any]:
    """Draw the sample and write key, blind sheets, footprints and design files."""
    cfg = load_config()
    mcfg = cfg["m01_mapping"]
    rcfg = mcfg["reference"]
    year = int(mcfg["feature_year"]) if year is None else year
    seed = int(cfg["validation"]["random_seed"])
    crs = str(cfg["crs"]["storage_utm_khentii"])
    with rasterio.open(cog_dir() / "m01" / f"forest_{year}.tif") as src:
        classes = src.read(1)
        transform = src.transform
        pixel_ha = abs(transform.a * transform.e) / 10_000
    mapped = classes != NODATA
    counts = np.array([int(np.sum(classes == k)) for k in range(len(CLASSES))])
    weights = counts / counts.sum()
    users = np.array([float(rcfg["expected_users"][c]) for c in CLASSES])
    n_total = sample_size(weights, users, float(rcfg["target_se_oa"]))
    allocation = allocate(n_total, weights, int(rcfg["min_per_class"]))
    pts = pd.read_csv(reference_dir() / "m01" / f"samples_{year}_seed{seed}" / "points.csv")
    excluded = training_exclusion(
        pts[["lon", "lat"]].to_numpy(),
        transform,
        classes.shape,
        crs,
        int(rcfg["exclude_training_radius_px"]),
    )
    picks = draw(classes, mapped & ~excluded, allocation, seed)
    to_geo = Transformer.from_crs(crs, "EPSG:4326", always_xy=True)
    out = reference_dir() / "m01" / f"reference_{year}"
    out.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []
    features: list[dict[str, Any]] = []
    # Shuffle the order interpreters see so map classes are not grouped (blind design).
    order = np.random.default_rng(seed + 1).permutation(len(picks))
    for i, idx in enumerate(order, start=1):
        k, r, c = picks[idx]
        x, y = transform @ (c + 0.5, r + 0.5)
        lon, lat = to_geo.transform(x, y)
        sid = f"m01-{year}-{i:04d}"
        rows.append({"sample_id": sid, "lon": round(lon, 7), "lat": round(lat, 7), "map_class": k})
        features.append(
            {
                "type": "Feature",
                "properties": {"sample_id": sid},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [footprint_lonlat(transform, r, c, to_geo)],
                },
            }
        )
    key = pd.DataFrame(rows)
    key["block_id"] = block_ids(
        key["lon"].to_numpy(),
        key["lat"].to_numpy(),
        crs,
        float(cfg["validation"]["block_size_km"]) * 1000,
    )
    key.to_csv(out / "key.csv", index=False)
    for who in ("a", "b"):
        write_blind_sheet(out / f"interpreter_{who}.csv", key)
    (out / "footprints.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": features}), encoding="utf-8"
    )
    design = {
        "year": year,
        "classes": list(CLASSES),
        "mapped_pixels": counts.tolist(),
        "pixel_ha": pixel_ha,
        "weights": [round(float(w), 6) for w in weights],
        "expected_users": users.tolist(),
        "target_se_oa": float(rcfg["target_se_oa"]),
        "n_eq_7_8c": n_total,
        "allocation": allocation,
        "excluded_pixels_near_training": int(np.sum(excluded & mapped)),
        "seed": seed,
    }
    (out / "design.json").write_text(json.dumps(design, indent=2) + "\n", encoding="utf-8")
    log.info("reference sample: %s -> %s", allocation, out)
    return design


def write_blind_sheet(path: Path, key: pd.DataFrame) -> None:
    """Interpreter sheet: coordinates only; label columns left empty (never the map class)."""
    if path.exists():
        log.info("keep existing %s (may already hold labels)", path)
        return
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=BLIND_COLUMNS)
        writer.writeheader()
        for rec in key.itertuples(index=False):
            writer.writerow({"sample_id": rec.sample_id, "lon": rec.lon, "lat": rec.lat})


def write_kml(geojson_path: Path, kml_path: Path) -> Path:
    """Footprints as KML for Google Earth Pro: unfilled yellow squares named by sample id."""
    fc = json.loads(geojson_path.read_text(encoding="utf-8"))
    marks = []
    for feat in fc["features"]:
        ring = " ".join(f"{lon},{lat},0" for lon, lat in feat["geometry"]["coordinates"][0])
        name = escape(str(feat["properties"]["sample_id"]))
        marks.append(
            f"<Placemark><name>{name}</name><styleUrl>#ref</styleUrl><Polygon><outerBoundaryIs>"
            f"<LinearRing><coordinates>{ring}</coordinates></LinearRing></outerBoundaryIs>"
            "</Polygon></Placemark>"
        )
    kml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
        "<name>MFIS m01 reference sample</name>"
        '<Style id="ref"><LineStyle><color>ff00ffff</color><width>2</width></LineStyle>'
        "<PolyStyle><fill>0</fill></PolyStyle></Style>" + "".join(marks) + "</Document></kml>\n"
    )
    kml_path.write_text(kml, encoding="utf-8")
    log.info("wrote %s (%d squares)", kml_path, len(marks))
    return kml_path


def main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Module 01 reference sample")
    parser.add_argument("--kml", action="store_true", help="only export footprints.kml")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    if not args.kml:
        print(json.dumps(build(), indent=2))
    year = int(load_config()["m01_mapping"]["feature_year"])
    root = reference_dir() / "m01" / f"reference_{year}"
    write_kml(root / "footprints.geojson", root / "footprints.kml")


if __name__ == "__main__":
    main()
