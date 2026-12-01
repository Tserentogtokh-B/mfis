"""Forest-only fire alerts: alert classes and fire events (plan 2026-12-01 #2).

Follows India's forest fire alert system (FSI FAST 3.0): a satellite hotspot is a forest fire
alert only inside the forest map, after masking mining and industrial areas; neighbouring
pixels form one event, and more than three of them make a "large forest fire".

Every VIIRS detection gets an ``alert_class``:

* ``static``      — in a static heat-source cell (``static_sources``; power plant, mine...);
* ``forest``      — tree cover >= half of its 375 m footprint (``firms.forest_at``);
* ``near_forest`` — not forest, but forest within ``fire_alerts.near_forest_m``;
* ``non_forest``  — everything else (steppe, cropland).

``in_forest`` (used by every count, card and PDF rule) is ``alert_class == "forest"``.
Non-static detections are clustered into events: two detections belong to the same event when
they are at most ``cluster_distance_m`` apart and ``cluster_hours`` apart in time (single
linkage). ``event_key`` names the event by its first detection; ``event_pixels`` counts its
detections.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from pyproj import Transformer

from pipelines.common.config import load_config, reference_dir

ALERT_FIELDS = ["alert_class", "static_reason", "event_key", "event_pixels"]
CLASSES = ("forest", "near_forest", "non_forest", "static")


@lru_cache(maxsize=1)
def static_mask() -> tuple[dict[tuple[int, int], str], float]:
    """Static cells (with their ring) and the cell size, from ``static_cells.csv``."""
    cfg = load_config()["static_sources"]
    cell_deg = float(cfg["cell_deg"])
    ring = int(cfg["ring_cells"])
    path = reference_dir() / "firms" / "static_cells.csv"
    out: dict[tuple[int, int], str] = {}
    if not path.exists():
        return out, cell_deg
    with path.open(encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            r, c, reason = int(row["row"]), int(row["col"]), row["reason"]
            for dr in range(-ring, ring + 1):
                for dc in range(-ring, ring + 1):
                    key = (r + dr, c + dc)
                    if (dr, dc) == (0, 0) or key not in out:
                        out[key] = reason
    return out, cell_deg


def static_reason_at(lons: np.ndarray, lats: np.ndarray) -> np.ndarray:
    """Reason of the static cell under each point (empty string when none)."""
    mask, cell_deg = static_mask()
    rows = np.floor(np.asarray(lats, dtype=float) / cell_deg).astype(np.int64)
    cols = np.floor(np.asarray(lons, dtype=float) / cell_deg).astype(np.int64)
    return np.array(
        [mask.get((int(r), int(c)), "") for r, c in zip(rows, cols, strict=True)], dtype=object
    )


def near_forest_at(
    lons: np.ndarray, lats: np.ndarray, radius_m: float, majority: float = 50.0
) -> np.ndarray:
    """True where some 30 m cell within ``radius_m`` has tree share >= ``majority``."""
    from pipelines.layers.cog import cog_dir
    from pipelines.layers.national import CRS, NODATA, SCALE_M

    out = np.zeros(np.asarray(lons).shape, dtype=bool)
    if out.size == 0:
        return out
    xs, ys = Transformer.from_crs("EPSG:4326", CRS, always_xy=True).transform(lons, lats)
    half = math.ceil(radius_m / SCALE_M)
    with rasterio.open(cog_dir() / "national" / "tree_cover_2021.tif") as src:
        rows, cols = rasterio.transform.rowcol(src.transform, xs, ys)
        for i, (r, c) in enumerate(zip(rows, cols, strict=True)):
            if not (0 <= r < src.height and 0 <= c < src.width):
                continue
            win = rasterio.windows.Window(c - half, r - half, 2 * half + 1, 2 * half + 1)
            cells = src.read(1, window=win, boundless=True, fill_value=NODATA)
            out[i] = bool(np.any((cells != NODATA) & (cells >= majority)))
    return out


def classify(lons: np.ndarray, lats: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``alert_class`` and ``static_reason`` per detection (see module docstring)."""
    from pipelines.ingest.firms import forest_at

    lons = np.asarray(lons, dtype=float)
    lats = np.asarray(lats, dtype=float)
    reason = static_reason_at(lons, lats)
    forest = forest_at(lons, lats)
    classes = np.where(forest, "forest", "non_forest").astype(object)
    rest = np.flatnonzero(~forest & (reason == ""))
    if rest.size:
        radius = float(load_config()["fire_alerts"]["near_forest_m"])
        near = near_forest_at(lons[rest], lats[rest], radius)
        classes[rest[near]] = "near_forest"
    classes[reason != ""] = "static"
    return classes, reason


def _find(parent: list[int], i: int) -> int:
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


def cluster(
    lons: np.ndarray, lats: np.ndarray, times_s: np.ndarray, keep: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Event key and size of each kept detection (single linkage in space and time).

    ``times_s`` are acquisition times in seconds; detections with ``keep`` False (static
    sources) get an empty key and size 0.
    """
    cfg = load_config()["fire_alerts"]
    dist = float(cfg["cluster_distance_m"])
    window = float(cfg["cluster_hours"]) * 3600
    n = len(lons)
    keys = np.full(n, "", dtype=object)
    sizes = np.zeros(n, dtype=np.int64)
    idx = np.flatnonzero(keep)
    if idx.size == 0:
        return keys, sizes
    xs, ys = Transformer.from_crs("EPSG:4326", "EPSG:6933", always_xy=True).transform(
        np.asarray(lons, dtype=float)[idx], np.asarray(lats, dtype=float)[idx]
    )
    t = np.asarray(times_s, dtype=float)[idx]
    gx = np.floor(np.asarray(xs) / dist).astype(np.int64)
    gy = np.floor(np.asarray(ys) / dist).astype(np.int64)
    cells: dict[tuple[int, int], list[int]] = defaultdict(list)
    for k in range(idx.size):
        cells[(int(gx[k]), int(gy[k]))].append(k)
    parent = list(range(idx.size))
    for (cx, cy), members in cells.items():
        near = [
            j for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in cells.get((cx + dx, cy + dy), ())
        ]
        for a in members:
            for b in near:
                if b <= a:
                    continue
                if abs(t[a] - t[b]) > window:
                    continue
                if (xs[a] - xs[b]) ** 2 + (ys[a] - ys[b]) ** 2 > dist * dist:
                    continue
                ra, rb = _find(parent, a), _find(parent, b)
                if ra != rb:
                    parent[max(ra, rb)] = min(ra, rb)
    roots = np.array([_find(parent, k) for k in range(idx.size)])
    first: dict[int, int] = {}
    for k in np.argsort(t, kind="stable"):
        first.setdefault(int(roots[k]), int(k))
    counts = np.bincount(roots, minlength=idx.size)
    lon_k = np.asarray(lons, dtype=float)[idx]
    lat_k = np.asarray(lats, dtype=float)[idx]
    for k in range(idx.size):
        f = first[int(roots[k])]
        when = datetime.fromtimestamp(t[f], tz=UTC).strftime("%Y%m%d%H%M")
        keys[idx[k]] = f"{when}_{lat_k[f]:.3f}_{lon_k[f]:.3f}"
        sizes[idx[k]] = counts[roots[k]]
    return keys, sizes


def acq_seconds(rows: list[dict[str, str]]) -> np.ndarray:
    """UTC acquisition time of FIRMS rows in seconds."""
    return np.array(
        [
            datetime.strptime(f"{r['acq_date']} {str(r['acq_time']).zfill(4)}", "%Y-%m-%d %H%M")
            .replace(tzinfo=UTC)
            .timestamp()
            for r in rows
        ]
    )


def annotate(rows: list[dict[str, str]]) -> dict[str, np.ndarray]:
    """Alert fields for FIRMS rows: class, static reason, event key and size, in_forest."""
    lons = np.array([float(r["longitude"]) for r in rows])
    lats = np.array([float(r["latitude"]) for r in rows])
    if not rows:
        empty = np.array([], dtype=object)
        return {
            "alert_class": empty,
            "static_reason": empty,
            "event_key": empty,
            "event_pixels": empty,
            "in_forest": empty,
        }
    classes, reason = classify(lons, lats)
    keys, sizes = cluster(lons, lats, acq_seconds(rows), classes != "static")
    return {
        "alert_class": classes,
        "static_reason": reason,
        "event_key": keys,
        "event_pixels": sizes,
        "in_forest": (classes == "forest").astype(int),
    }


def reclassify(path: Path) -> dict[str, Any]:
    """Rewrite a ``firms_*.csv`` table in place with the alert fields (no download)."""
    from pipelines.ingest.firms import OUT_FIELDS

    with path.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    fields = annotate(rows)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
        writer.writeheader()
        for i, r in enumerate(rows):
            writer.writerow(
                {
                    **{k: r.get(k, "") for k in OUT_FIELDS},
                    **{k: fields[k][i] for k in (*ALERT_FIELDS, "in_forest")},
                }
            )
    tmp.replace(path)
    counts = {c: int(np.sum(fields["alert_class"] == c)) for c in CLASSES}
    return {"rows": len(rows), **counts}
