"""Near-real-time fire detections from the scheduler (``pipelines/live/run.py``).

The scheduler writes ``data/live/fires_nrt.csv`` (last 2 days of VIIRS NRT over Mongolia) and
``data/live/status.json``. The worker's beat schedule calls :func:`load_live` every 2 minutes;
rows are upserted (the unique detection constraint makes repeated loads idempotent), and the
``in_forest`` flag of existing rows is refreshed from the file.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.db import transaction

from apps.fires.management.commands.load_fires import parse_row, upsert
from apps.fires.models import FireEvent


def live_dir() -> Path:
    """``/data/live`` (shared with the scheduler)."""
    return Path(settings.MFIS_DATA_DIR) / "live"


def read_status() -> dict[str, Any]:
    """The scheduler's status document, or an empty dict."""
    try:
        return dict(json.loads((live_dir() / "status.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return {}


@transaction.atomic
def load_live() -> int:
    """Upsert the scheduler's NRT table; returns the number of rows read."""
    path = live_dir() / "fires_nrt.csv"
    if not path.exists():
        return 0
    with path.open(encoding="utf-8") as fh:
        events: list[FireEvent] = [parse_row(row) for row in csv.DictReader(fh)]
    upsert(events)
    return len(events)
