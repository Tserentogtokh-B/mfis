"""Check that external data access is configured (GEE, FIRMS) without printing any secret.

Usage::

    docker compose run --rm pipelines python -m pipelines.common.check_access
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass

import requests

from pipelines.common.config import load_datasets

FIRMS_STATUS_URL = "https://firms.modaps.eosdis.nasa.gov/mapserver/mapkey_status/"


@dataclass(frozen=True, slots=True)
class Check:
    """Result of one access check."""

    name: str
    ok: bool
    detail: str


def check_gee() -> Check:
    """Initialise Earth Engine and read one catalogue asset."""
    from pipelines.gee.session import GeeNotConfiguredError, initialize

    try:
        project = initialize()
        import ee

        datasets = load_datasets()
        s2_id = str(datasets["sentinel2_l2a"]["gee_id"])
        dem_id = str(datasets["copernicus_dem_glo30"]["gee_id"])
        n = ee.ImageCollection(s2_id).limit(3).size().getInfo()
        dem = ee.ImageCollection(dem_id).first().bandNames().getInfo()
    except GeeNotConfiguredError as exc:
        return Check("Google Earth Engine", ok=False, detail=str(exc))
    except Exception as exc:  # network / permission errors from the EE client
        return Check("Google Earth Engine", ok=False, detail=f"catalogue read failed: {exc}")
    return Check(
        "Google Earth Engine",
        ok=True,
        detail=f"project={project}; Sentinel-2 sample={n} images; DEM bands={dem}",
    )


def check_firms() -> Check:
    """Ask FIRMS for the MAP_KEY status (transaction quota)."""
    key = os.environ.get("FIRMS_MAP_KEY", "").strip()
    if not key:
        return Check("NASA FIRMS", ok=False, detail="FIRMS_MAP_KEY is empty in .env")
    try:
        resp = requests.get(FIRMS_STATUS_URL, params={"MAP_KEY": key}, timeout=30)
    except requests.RequestException as exc:
        return Check("NASA FIRMS", ok=False, detail=f"FIRMS unreachable: {exc.__class__.__name__}")
    try:
        data = resp.json()
    except ValueError:
        # FIRMS answers an invalid key with plain text, not JSON.
        return Check("NASA FIRMS", ok=False, detail=f"key rejected: {resp.text.strip()[:100]}")
    limit = data.get("transaction_limit")
    used = data.get("current_transactions")
    return Check(
        "NASA FIRMS", ok=True, detail=f"MAP_KEY valid; transactions {used}/{limit} per 10 min"
    )


def main() -> int:
    """Run all checks; exit code 0 only if every check passes."""
    checks = [check_gee(), check_firms()]
    for c in checks:
        mark = "OK  " if c.ok else "FAIL"
        print(f"[{mark}] {c.name}: {c.detail}")
    return 0 if all(c.ok for c in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
