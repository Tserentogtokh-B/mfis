"""Near-real-time updates for the dashboard (compose service ``scheduler``; CLAUDE.md §11).

* Every ``live.firms_interval_min`` minutes: NASA FIRMS VIIRS NRT detections of NOAA-20 and
  NOAA-21 (``firms_viirs.sources_nrt``; Suomi NPP stopped on 2026-11-02) for the last
  ``live.firms_days`` days over Mongolia, clipped to the country, classified by
  ``pipelines.ingest.fire_alerts`` (forest / near forest / non-forest / static heat source;
  ``in_forest`` = forest alert) and clustered into fire events. Written atomically to
  ``data/live/fires_nrt.csv``;
  the backend worker upserts it into ``fire_event`` (``apps.fires.live``). FIRMS publishes NRT
  detections about 3 hours after the satellite overpass; two NRT requests per run stay far
  below 5,000 transactions per 10 minutes.
* Once a day after ``live.fwi_hour_utc``: the national daily FWI is extended to the newest
  ERA5-Land day (``pipelines.features.fwi_national``; ERA5-Land lags about 5 days).

The state of each job (time, rows, newest detection, error) goes to ``data/live/status.json``,
which ``/api/v1/fires/status`` serves. Missing keys (``FIRMS_MAP_KEY``, Earth Engine
credentials) are reported there and retried at the next interval; the loop never exits.

Usage::

    python -m pipelines.live.run           # loop forever
    python -m pipelines.live.run --once    # one FIRMS update (and FWI if due), then exit
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import os
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from pipelines.common.config import data_dir, load_config, load_datasets
from pipelines.ingest.fire_alerts import annotate
from pipelines.ingest.firms import (
    OUT_FIELDS,
    fetch_window,
    in_country,
    national_bbox,
)

log = logging.getLogger("live")

POLL_S = 30


def live_dir() -> Path:
    """Folder shared with the backend (``/data/live``)."""
    path = data_dir() / "live"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def read_status() -> dict[str, Any]:
    """Current status document (empty when missing or unreadable)."""
    path = live_dir() / "status.json"
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


def write_status(job: str, state: dict[str, Any]) -> None:
    """Merge one job's state into ``status.json``."""
    status = read_status()
    status[job] = state
    _write_atomic(live_dir() / "status.json", json.dumps(status, ensure_ascii=False, indent=1))


def nrt_rows(key: str, today: date, days: int) -> list[dict[str, str]]:
    """Unique NRT detections of all NRT sources for the last ``days`` days (not cached)."""
    bbox = ",".join(f"{v:.4f}" for v in national_bbox())
    start = today - timedelta(days=days - 1)
    rows: list[dict[str, str]] = []
    cache = live_dir() / "firms_cache"
    for source in load_datasets()["firms_viirs"]["sources_nrt"]:
        text = fetch_window(key, str(source), bbox, start, days, cache, immutable=False)
        rows.extend({**r, "source": str(source)} for r in csv.DictReader(io.StringIO(text)))
    seen: set[tuple[str, ...]] = set()
    uniq = []
    for r in rows:
        k = (r["source"], r["acq_date"], r["acq_time"], r["latitude"], r["longitude"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return in_country(uniq)


def table(rows: list[dict[str, str]], alerts: dict[str, np.ndarray]) -> str:
    """CSV text in the ``firms_*.csv`` layout read by the backend loaders."""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=OUT_FIELDS)
    writer.writeheader()
    for i, r in enumerate(rows):
        writer.writerow(
            {
                "source": r["source"],
                "acq_date": r["acq_date"],
                "acq_time": r["acq_time"].zfill(4),
                "latitude": r["latitude"],
                "longitude": r["longitude"],
                "confidence": r["confidence"],
                "frp": r["frp"],
                "daynight": r["daynight"],
                "in_forest": int(alerts["in_forest"][i]),
                "alert_class": alerts["alert_class"][i],
                "static_reason": alerts["static_reason"][i],
                "event_key": alerts["event_key"][i],
                "event_pixels": int(alerts["event_pixels"][i]),
            }
        )
    return buf.getvalue()


def newest(rows: list[dict[str, str]]) -> dict[str, str]:
    """Newest acquisition time (UTC, ISO) per source."""
    out: dict[str, str] = {}
    for r in rows:
        t = datetime.strptime(f"{r['acq_date']} {r['acq_time'].zfill(4)}", "%Y-%m-%d %H%M").replace(
            tzinfo=UTC
        )
        if r["source"] not in out or t.isoformat() > out[r["source"]]:
            out[r["source"]] = t.isoformat()
    return out


def update_firms() -> dict[str, Any]:
    """One NRT refresh; returns the status written for the ``firms`` job."""
    cfg = load_config()["live"]
    state: dict[str, Any] = {
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "interval_min": int(cfg["firms_interval_min"]),
        "ok": False,
    }
    key = os.environ.get("FIRMS_MAP_KEY", "").strip()
    if not key:
        state["error"] = "FIRMS_MAP_KEY is not set"
        write_status("firms", state)
        return state
    try:
        rows = nrt_rows(key, datetime.now(UTC).date(), int(cfg["firms_days"]))
        alerts = annotate(rows)
        _write_atomic(live_dir() / "fires_nrt.csv", table(rows, alerts))
        classes = alerts["alert_class"]
        state.update(
            {
                "ok": True,
                "rows": len(rows),
                "in_forest": int(np.sum(alerts["in_forest"])),
                "static": int(np.sum(classes == "static")),
                "newest_acquisition": newest(rows),
                "error": None,
            }
        )
    except Exception as exc:
        log.exception("FIRMS NRT update failed")
        state["error"] = f"{exc.__class__.__name__}: {exc}"[:300]
    write_status("firms", state)
    log.info("firms: %s", {k: v for k, v in state.items() if k != "newest_acquisition"})
    return state


def update_fwi() -> dict[str, Any]:
    """Extend the national FWI; returns the status written for the ``fwi`` job."""
    state: dict[str, Any] = {"fetched_at": datetime.now(UTC).isoformat(timespec="seconds")}
    try:
        from pipelines.features import fwi_national

        state.update({"ok": True, **fwi_national.update(), "error": None})
    except Exception as exc:
        log.exception("FWI update failed")
        state.update({"ok": False, "error": f"{exc.__class__.__name__}: {exc}"[:300]})
    write_status("fwi", state)
    return state


def fwi_due(now: datetime, last: str | None, hour_utc: int) -> bool:
    """True once per UTC day, at or after ``hour_utc``."""
    if now.hour < hour_utc:
        return False
    if not last:
        return True
    return datetime.fromisoformat(last).date() < now.date()


def main() -> None:
    """CLI entry point (loop or one pass)."""
    parser = argparse.ArgumentParser(description="MFIS near-real-time scheduler")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    cfg = load_config()["live"]
    interval = timedelta(minutes=int(cfg["firms_interval_min"]))
    next_firms = datetime.now(UTC)
    while True:
        now = datetime.now(UTC)
        if now >= next_firms:
            update_firms()
            next_firms = now + interval
        last_fwi = read_status().get("fwi", {}).get("fetched_at")
        if fwi_due(now, last_fwi, int(cfg["fwi_hour_utc"])):
            update_fwi()
        if args.once:
            return
        time.sleep(POLL_S)


if __name__ == "__main__":
    main()
