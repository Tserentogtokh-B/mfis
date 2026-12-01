"""Static heat-source mask for forest-only fire alerts (plan 2026-12-01 #2; CLAUDE.md §11).

India's forest fire alert system (FSI FAST 3.0) masks mining and industrial areas, and NASA
FIRMS' Static Thermal Anomalies layer (2025) flags ~400 m cells with repeated detections. The
near-real-time VIIRS feed carries no ``type`` field, so without such a mask power plants,
mines and plants in Mongolia reach the dashboard as "fires" (37 % of NRT detections, 2026-12).

Cells (``static_sources.cell_deg`` ~ 400 m) are static when, in the VIIRS standard-processing
archive 2012 onwards (``data/reference/firms/national/*_SP``):

* ``type2`` — at least ``min_detections_type2`` detections typed 2 ("other static land
  source") by the FIRMS processing, or
* ``recurrent`` — detections in at least ``recurrence_min_years`` different years with at least
  ``recurrence_min_per_year`` per year (forest does not re-burn in the same cell year after
  year; industry does).

Masking also covers the ``ring_cells`` neighbours (375 m footprint, geolocation error).

Check (leave one year out): each year's type-2 detections against a mask built from the other
years (share caught), and that year's in-forest vegetation detections (share wrongly masked).

Outputs: ``data/reference/firms/static_cells.csv``, ``static_cells.geojson`` (cell squares for
the map) and ``static_check.json``.

Usage::

    python -m pipelines.ingest.static_sources
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipelines.common.config import load_config, reference_dir

log = logging.getLogger("static_sources")

Cell = tuple[int, int]


def _cfg() -> dict[str, Any]:
    return dict(load_config()["static_sources"])


def cell_of(lat: np.ndarray, lon: np.ndarray, cell_deg: float) -> tuple[np.ndarray, np.ndarray]:
    """Integer grid indices (row from latitude, column from longitude)."""
    return (
        np.floor(np.asarray(lat, dtype=float) / cell_deg).astype(np.int64),
        np.floor(np.asarray(lon, dtype=float) / cell_deg).astype(np.int64),
    )


def archive(root: Path | None = None) -> pd.DataFrame:
    """Every standard-processing VIIRS detection over Mongolia with its year and type."""
    base = (root or reference_dir() / "firms" / "national").glob("*_SP/*.csv")
    frames = []
    for path in sorted(base):
        df = pd.read_csv(path, usecols=["latitude", "longitude", "acq_date", "type"])
        if len(df):
            frames.append(df)
    out = pd.concat(frames, ignore_index=True)
    out["year"] = out["acq_date"].str.slice(0, 4).astype(int)
    return out


def static_cells(det: pd.DataFrame, cfg: dict[str, Any]) -> dict[Cell, str]:
    """Static cells and the rule that flagged them (``type2`` wins over ``recurrent``)."""
    cell_deg = float(cfg["cell_deg"])
    rows, cols = cell_of(det["latitude"].to_numpy(), det["longitude"].to_numpy(), cell_deg)
    frame = pd.DataFrame(
        {"r": rows, "c": cols, "year": det["year"].to_numpy(), "type": det["type"].to_numpy()}
    )
    out: dict[Cell, str] = {}
    veg = frame[frame["type"] == 0]
    per_year = veg.groupby(["r", "c", "year"]).size()
    busy = per_year[per_year >= int(cfg["recurrence_min_per_year"])].reset_index()
    years = busy.groupby(["r", "c"])["year"].nunique()
    for (r, c), n in years.items():
        if n >= int(cfg["recurrence_min_years"]):
            out[(int(r), int(c))] = "recurrent"
    t2 = frame[frame["type"] == 2].groupby(["r", "c"]).size()
    for (r, c), n in t2.items():
        if n >= int(cfg["min_detections_type2"]):
            out[(int(r), int(c))] = "type2"
    return out


def with_ring(cells: Iterable[Cell], ring: int) -> set[Cell]:
    """Cells plus their neighbours within ``ring`` cells (Chebyshev distance)."""
    out: set[Cell] = set()
    for r, c in cells:
        for dr in range(-ring, ring + 1):
            for dc in range(-ring, ring + 1):
                out.add((r + dr, c + dc))
    return out


def masked(lat: np.ndarray, lon: np.ndarray, mask: set[Cell], cell_deg: float) -> np.ndarray:
    """True where a point falls in a masked cell."""
    rows, cols = cell_of(lat, lon, cell_deg)
    return np.array([(int(r), int(c)) in mask for r, c in zip(rows, cols, strict=True)], dtype=bool)


def leave_one_year_out(
    det: pd.DataFrame, forest_veg: pd.DataFrame, cfg: dict[str, Any]
) -> dict[str, Any]:
    """Per held-out year: share of its type-2 detections caught, share of forest fires masked."""
    cell_deg, ring = float(cfg["cell_deg"]), int(cfg["ring_cells"])
    rows = []
    for year in sorted(det["year"].unique()):
        mask = with_ring(static_cells(det[det["year"] != year], cfg), ring)
        t2 = det[(det["year"] == year) & (det["type"] == 2)]
        fv = forest_veg[forest_veg["year"] == year]
        caught = masked(t2["latitude"].to_numpy(), t2["longitude"].to_numpy(), mask, cell_deg)
        lost = masked(fv["latitude"].to_numpy(), fv["longitude"].to_numpy(), mask, cell_deg)
        rows.append(
            {
                "year": int(year),
                "type2": len(t2),
                "type2_caught": int(caught.sum()),
                "forest_fires": len(fv),
                "forest_fires_masked": int(lost.sum()),
            }
        )
    t2_total = sum(r["type2"] for r in rows)
    ff_total = sum(r["forest_fires"] for r in rows)
    return {
        "by_year": rows,
        "type2_recall": round(sum(r["type2_caught"] for r in rows) / t2_total, 4)
        if t2_total
        else None,
        "forest_fires_masked_share": round(
            sum(r["forest_fires_masked"] for r in rows) / ff_total, 5
        )
        if ff_total
        else None,
        "forest_fires": ff_total,
        "type2_detections": t2_total,
    }


def forest_vegetation_fires() -> pd.DataFrame:
    """In-forest vegetation (type 0) SP detections from the national table (year, lat, lon)."""
    table = pd.read_csv(
        reference_dir() / "firms" / "firms_national.csv",
        usecols=["source", "acq_date", "latitude", "longitude", "in_forest"],
    )
    sp = table[table["source"].str.endswith("_SP") & (table["in_forest"] == 1)].copy()
    sp["year"] = sp["acq_date"].str.slice(0, 4).astype(int)
    return sp


def cell_square(r: int, c: int, cell_deg: float) -> list[list[float]]:
    """Closed lon/lat ring of a grid cell."""
    s, w = r * cell_deg, c * cell_deg
    n, e = s + cell_deg, w + cell_deg
    return [
        [round(w, 6), round(s, 6)],
        [round(e, 6), round(s, 6)],
        [round(e, 6), round(n, 6)],
        [round(w, 6), round(n, 6)],
        [round(w, 6), round(s, 6)],
    ]


def build() -> dict[str, Any]:
    """Build the mask from the whole archive, check it and write the outputs."""
    cfg = _cfg()
    cell_deg = float(cfg["cell_deg"])
    det = archive()
    cells = static_cells(det, cfg)
    check = leave_one_year_out(det, forest_vegetation_fires(), cfg)
    root = reference_dir() / "firms"
    rows: list[dict[str, Any]] = [
        {
            "row": r,
            "col": c,
            "lat": round((r + 0.5) * cell_deg, 5),
            "lon": round((c + 0.5) * cell_deg, 5),
            "reason": reason,
        }
        for (r, c), reason in sorted(cells.items())
    ]
    pd.DataFrame(rows).to_csv(root / "static_cells.csv", index=False)
    fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"reason": row["reason"]},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [cell_square(int(row["row"]), int(row["col"]), cell_deg)],
                },
            }
            for row in rows
        ],
    }
    (root / "static_cells.geojson").write_text(json.dumps(fc) + "\n", encoding="utf-8")
    report = {
        "cells": len(cells),
        "cells_type2": sum(1 for v in cells.values() if v == "type2"),
        "cells_recurrent": sum(1 for v in cells.values() if v == "recurrent"),
        "ring_cells": int(cfg["ring_cells"]),
        "archive_detections": len(det),
        "leave_one_year_out": check,
    }
    (root / "static_check.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    """CLI entry point."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    report = build()
    summary = {k: v for k, v in report.items() if k != "leave_one_year_out"}
    loyo = report["leave_one_year_out"]
    summary |= {
        k: loyo[k]
        for k in ("type2_recall", "forest_fires_masked_share", "forest_fires", "type2_detections")
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
