"""FWI feature helpers (no Earth Engine): chunking, CSV stacking, xclim computation."""

from __future__ import annotations

import csv
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np

from pipelines.features.fwi import FWI_NAMES, compute_fwi, half_years, to_dataset


def test_half_years_cover_range_contiguously() -> None:
    chunks = half_years(date(2011, 10, 1), date(2012, 12, 31))
    assert chunks[0] == (date(2011, 10, 1), 92)
    assert chunks[1] == (date(2012, 1, 1), 182)
    total = sum(n for _, n in chunks)
    assert total == (date(2012, 12, 31) - date(2011, 10, 1)).days + 1


def _write_chunk(path: Path, days: int) -> None:
    header: list[object] = [
        "id",
        "longitude",
        "latitude",
        "time",
        "tas_c",
        "tdps_c",
        "wind_ms",
        "snd_m",
        "pr_mm",
    ]
    rows: list[list[object]] = [header]
    start = datetime(2020, 3, 1, tzinfo=UTC)
    for d in range(days):
        t = int((start + timedelta(days=d)).timestamp() * 1000)
        for lat in (48.5, 48.6):
            for lon in (110.0, 110.1):
                warm = d >= 20  # snow melts and it warms up after 20 days
                rows.append(
                    [
                        f"{d}",
                        lon,
                        lat,
                        t,
                        18.0 if warm else -5.0,
                        -2.0 if warm else -12.0,
                        5.0,
                        0.0 if warm else 0.2,
                        0.0,
                    ]
                )
    with path.open("w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows(rows)


def test_to_dataset_and_fwi_on_synthetic_spring(tmp_path: Path) -> None:
    p = tmp_path / "chunk.csv"
    _write_chunk(p, 60)
    ds = to_dataset([p])
    assert dict(ds.sizes) == {"time": 60, "lat": 2, "lon": 2}
    out = compute_fwi(ds)
    for name in FWI_NAMES:
        assert name in out
    fwi = out["FWI"].values
    early, late = fwi[:15], fwi[-10:]
    # Under snow the fire season has not started (no FWI); warm, dry, snow-free days rise.
    assert np.all(np.isnan(early) | (early == 0))
    assert np.nanmin(late) > 0
    assert float(out["hurs"].max()) <= 100.0
