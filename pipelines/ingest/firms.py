"""NASA FIRMS VIIRS active fires for the pilot AOI (CLAUDE.md §4.1, §11; phase 1d).

* Area API ``/api/area/csv/{MAP_KEY}/{SOURCE}/{AREA}/{DAYS}/{DATE}`` with 5-day windows over the
  AOI bounding box (+``bbox_buffer_deg``). Standard-processing (SP) archives are preferred; NRT
  covers the days after the SP archive ends.
* Every window is cached as CSV under ``data/reference/firms/<SOURCE>/<start>.csv``; SP windows
  are immutable and never re-fetched. Requests are paced (``min_interval_s``) and retried with
  backoff, keeping well under 5,000 transactions per 10 minutes.
* Only ``type == 0`` (presumed vegetation fire) is kept where the archive provides ``type``.
* ``in_forest`` is **provisional**: Hansen v1.13 ``treecover2000 >= treecover_threshold_pct``
  at the detection point, until the module-01 forest mask exists.
* Output: ``data/reference/firms/firms_aoi.csv`` loaded by ``manage.py load_fires``.

Usage::

    python -m pipelines.ingest.firms
"""

from __future__ import annotations

import csv
import io
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import rasterio
import requests

from pipelines.aoi.pilot import load_pilot_aoi
from pipelines.common.config import load_config, load_datasets, reference_dir
from pipelines.ingest.hansen import fetch_tiles

log = logging.getLogger("firms")

BASE = "https://firms.modaps.eosdis.nasa.gov"
WINDOW_DAYS = 5  # the area API accepts 1..5 days per request (checked 2026-11-26)
OUT_FIELDS = [
    "source",
    "acq_date",
    "acq_time",
    "latitude",
    "longitude",
    "confidence",
    "frp",
    "daynight",
    "in_forest",
]


def availability(key: str) -> dict[str, tuple[date, date]]:
    """``data_id -> (min_date, max_date)`` from the FIRMS availability endpoint."""
    resp = requests.get(f"{BASE}/api/data_availability/csv/{key}/ALL", timeout=60)
    resp.raise_for_status()
    rows = csv.DictReader(io.StringIO(resp.text))
    return {
        r["data_id"]: (date.fromisoformat(r["min_date"]), date.fromisoformat(r["max_date"]))
        for r in rows
    }


def windows(start: date, end: date, days: int = WINDOW_DAYS) -> list[tuple[date, int]]:
    """Consecutive ``(start, n_days)`` windows covering [start, end] inclusive."""
    out = []
    cur = start
    while cur <= end:
        n = min(days, (end - cur).days + 1)
        out.append((cur, n))
        cur += timedelta(days=n)
    return out


def plan(
    avail: dict[str, tuple[date, date]], first: date, today: date
) -> list[tuple[str, date, date]]:
    """``(source, start, end)`` spans: SP archives first, then NRT after each SP ends."""
    spec = load_datasets()["firms_viirs"]
    spans: list[tuple[str, date, date]] = []
    sp_end: dict[str, date] = {}
    for src in spec["sources_archive"]:
        if src in avail:
            a, b = avail[src]
            spans.append((src, max(a, first), b))
            sp_end[src.removesuffix("_SP")] = b
    for src in spec["sources_nrt"]:
        if src in avail:
            a, b = avail[src]
            after = sp_end.get(src.removesuffix("_NRT"))
            start = max(a, after + timedelta(days=1)) if after else a
            if start <= min(b, today):
                spans.append((src, start, min(b, today)))
    return spans


class QuotaGuard:
    """Keep FIRMS usage below ``fraction`` of the 10-minute transaction limit (§11).

    Every ``check_every`` requests the MAP_KEY status is read; above the threshold all workers
    wait until the rolling window frees budget. One 5-day area request costs several
    transactions, so request counts alone are not a safe proxy.
    """

    def __init__(self, key: str, fraction: float, check_every: int = 20) -> None:
        self.key = key
        self.fraction = fraction
        self.check_every = check_every
        self.count = 0
        self.lock = threading.Lock()

    def usage(self) -> tuple[int, int]:
        """(current, limit) transactions in the rolling 10-minute window."""
        resp = requests.get(
            f"{BASE}/mapserver/mapkey_status/", params={"MAP_KEY": self.key}, timeout=30
        )
        data = resp.json()
        return int(data.get("current_transactions", 0)), int(data.get("transaction_limit", 5000))

    def wait_for_budget(self, force: bool = False) -> None:
        """Block until usage is below the threshold (checked every N requests or when forced)."""
        with self.lock:
            self.count += 1
            if not force and self.count % self.check_every:
                return
            while True:
                try:
                    current, limit = self.usage()
                except (requests.RequestException, ValueError):
                    time.sleep(30)
                    continue
                if current < self.fraction * limit:
                    return
                log.info("FIRMS quota %d/%d: pausing 60 s", current, limit)
                time.sleep(60)


def fetch_window(
    key: str,
    source: str,
    bbox: str,
    start: date,
    days: int,
    cache: Path,
    *,
    immutable: bool,
    guard: QuotaGuard | None = None,
) -> str:
    """CSV text for one window (cached)."""
    path = cache / source / f"{start.isoformat()}_{days}.csv"
    if immutable and path.exists():
        return path.read_text(encoding="utf-8")
    url = f"{BASE}/api/area/csv/{key}/{source}/{bbox}/{days}/{start.isoformat()}"
    attempt = 0
    while attempt < 5:
        if guard is not None:
            guard.wait_for_budget()
        try:
            resp = requests.get(url, timeout=120)
            if resp.status_code == 200 and resp.text.startswith("latitude"):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(resp.text, encoding="utf-8")
                return resp.text
            if "transaction limit" in resp.text and guard is not None:
                guard.wait_for_budget(force=True)  # quota pause does not count as a failure
                continue
            log.warning("%s %s: HTTP %s %s", source, start, resp.status_code, resp.text[:80])
        except requests.RequestException as exc:
            log.warning("%s %s: %s", source, start, exc.__class__.__name__)
        time.sleep(min(120.0, 5.0 * 2**attempt))
        attempt += 1
    msg = f"FIRMS window failed: {source} {start}"
    raise RuntimeError(msg)


def treecover_at(
    lons: np.ndarray, lats: np.ndarray, bbox: tuple[float, float, float, float]
) -> np.ndarray:
    """Hansen treecover2000 (%) at points; -1 where no tile covers the point."""
    out = np.full(lons.shape, -1, dtype=np.int16)
    for tile in fetch_tiles("treecover2000", bbox):
        with rasterio.open(tile) as src:
            b = src.bounds
            sel = (lons >= b.left) & (lons < b.right) & (lats > b.bottom) & (lats <= b.top)
            if sel.any():
                vals = np.array([v[0] for v in src.sample(zip(lons[sel], lats[sel], strict=True))])
                out[sel] = vals
    return out


def main() -> None:
    """Download, merge, flag and write the AOI fire table."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    key = os.environ.get("FIRMS_MAP_KEY", "").strip()
    if not key:
        msg = "FIRMS_MAP_KEY is empty (docs/setup_access.md)"
        raise SystemExit(msg)
    cfg = load_config()["firms"]
    minx, miny, maxx, maxy = load_pilot_aoi().bounds
    pad = float(cfg["bbox_buffer_deg"])
    bbox_t = (minx - pad, miny - pad, maxx + pad, maxy + pad)
    bbox = ",".join(f"{v:.4f}" for v in bbox_t)
    cache = reference_dir() / "firms"
    today = date.today()
    spans = plan(availability(key), date.fromisoformat(str(cfg["first_date"])), today)
    rows: list[dict[str, str]] = []
    n_req = 0
    n_static = 0
    guard = QuotaGuard(key, float(cfg["quota_fraction"]))
    limiter = threading.Lock()
    last_start = [0.0]
    min_interval = float(cfg["min_interval_s"])

    def paced_fetch(job: tuple[str, date, int, bool]) -> tuple[str, str, bool]:
        source, w_start, n, immutable = job
        cached = immutable and (cache / source / f"{w_start.isoformat()}_{n}.csv").exists()
        if not cached:
            with limiter:  # space request starts by min_interval across all workers
                wait = last_start[0] + min_interval - time.monotonic()
                if wait > 0:
                    time.sleep(wait)
                last_start[0] = time.monotonic()
        text = fetch_window(key, source, bbox, w_start, n, cache, immutable=immutable, guard=guard)
        return source, text, cached

    jobs: list[tuple[str, date, int, bool]] = []
    for source, start, end in spans:
        wins = windows(start, end)
        log.info("%s %s..%s: %d windows", source, start, end, len(wins))
        jobs.extend((source, w, n, source.endswith("_SP")) for w, n in wins)
    with ThreadPoolExecutor(max_workers=int(cfg["workers"])) as pool:
        results = list(pool.map(paced_fetch, jobs))
    for source, text, cached in results:
        if not cached:
            n_req += 1
        for r in csv.DictReader(io.StringIO(text)):
            # SP archives carry ``type`` (0 = presumed vegetation fire, 1 = volcano,
            # 2 = other static land source, 3 = offshore); keep vegetation fires only.
            if r.get("type", "0") not in ("0", ""):
                n_static += 1
                continue
            rows.append({**r, "source": source})
    log.info(
        "%d vegetation-fire detections (%d non-vegetation dropped) from %d new requests",
        len(rows),
        n_static,
        n_req,
    )

    seen: set[tuple[str, str, str, str, str]] = set()
    uniq = []
    for r in rows:
        k = (r["source"], r["acq_date"], r["acq_time"], r["latitude"], r["longitude"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    lons = np.array([float(r["longitude"]) for r in uniq])
    lats = np.array([float(r["latitude"]) for r in uniq])
    tc = treecover_at(lons, lats, bbox_t) if uniq else np.array([], dtype=np.int16)
    thr = int(load_config()["aoi"]["treecover_threshold_pct"])
    out_path = cache / "firms_aoi.csv"
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=OUT_FIELDS)
        writer.writeheader()
        for r, cover in zip(uniq, tc, strict=True):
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
                    "in_forest": int(cover >= thr),
                }
            )
    forest = int((tc >= thr).sum())
    print(f"wrote {out_path}: {len(uniq)} detections, {forest} in forest (provisional)")


if __name__ == "__main__":
    main()
