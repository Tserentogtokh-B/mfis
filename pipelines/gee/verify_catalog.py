"""Verify every GEE asset id in ``datasets.yaml`` against the live catalogue (CLAUDE.md §4).

For each dataset with ``gee_id`` the asset metadata is read with ``ee.data.getAsset``; when all
ids of a dataset resolve, ``verified: true`` and ``verified_on`` are written back to the YAML
(comments and order are preserved by editing only those two lines).

Usage::

    python -m pipelines.gee.verify_catalog [--write]
"""

from __future__ import annotations

import argparse
import re
from datetime import UTC, datetime
from typing import Any

import ee

from pipelines.common.config import CONFIG_DIR, load_datasets
from pipelines.gee.session import initialize


def asset_info(asset_id: str) -> dict[str, Any]:
    """Type and time span of one asset (raises ``ee.EEException`` if missing)."""
    meta = ee.data.getAsset(asset_id)
    props = meta.get("properties", {})
    return {
        "type": meta.get("type"),
        "start": meta.get("startTime", "")[:10],
        "end": meta.get("endTime", "")[:10],
        "title": props.get("title", "")[:60],
    }


def verify() -> dict[str, tuple[bool, list[str]]]:
    """Return ``slug -> (all_ok, messages)`` for datasets that declare ``gee_id``."""
    initialize()
    results: dict[str, tuple[bool, list[str]]] = {}
    for slug, ds in load_datasets().items():
        ids = ds.get("gee_id")
        if not ids:
            continue
        ids = ids if isinstance(ids, list) else [ids]
        msgs: list[str] = []
        ok = True
        for asset_id in ids:
            try:
                info = asset_info(asset_id)
                msgs.append(f"{asset_id}: {info['type']} {info['start']}..{info['end']}")
            except ee.EEException as exc:
                ok = False
                msgs.append(f"{asset_id}: NOT FOUND ({str(exc)[:80]})")
        results[slug] = (ok, msgs)
    return results


def write_back(verified_slugs: set[str], day: str) -> None:
    """Set ``verified: true`` + ``verified_on`` for the given slugs in datasets.yaml."""
    path = CONFIG_DIR / "datasets.yaml"
    lines = path.read_text(encoding="utf-8").splitlines()
    out: list[str] = []
    current: str | None = None
    for line in lines:
        m = re.match(r"^  ([a-z0-9_]+):\s*$", line)
        if m:
            current = m.group(1)
        if current in verified_slugs and re.match(r"^    verified_on:", line):
            continue  # rewritten below
        if current in verified_slugs and re.match(r"^    verified:", line):
            out.append("    verified: true")
            out.append(f'    verified_on: "{day}"')
            continue
        out.append(line)
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--write", action="store_true", help="update datasets.yaml")
    args = parser.parse_args(argv)
    results = verify()
    for slug, (ok, msgs) in results.items():
        print(f"[{'OK  ' if ok else 'MISS'}] {slug}")
        for m in msgs:
            print(f"         {m}")
    if args.write:
        day = datetime.now(UTC).date().isoformat()
        write_back({s for s, (ok, _) in results.items() if ok}, day)
        print(f"datasets.yaml updated ({day})")


if __name__ == "__main__":
    main()
