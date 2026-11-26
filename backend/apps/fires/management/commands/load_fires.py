"""Load ``data/reference/firms/firms_aoi.csv`` (pipelines.ingest.firms) into ``fire_event``."""

from __future__ import annotations

import csv
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction

from apps.fires.models import FireEvent

BATCH = 5000


def parse_row(row: dict[str, str]) -> FireEvent:
    """One CSV row -> unsaved FireEvent (acquisition time is UTC, HHMM)."""
    hhmm = row["acq_time"].zfill(4)
    when = datetime.strptime(f"{row['acq_date']} {hhmm}", "%Y-%m-%d %H%M").replace(tzinfo=UTC)
    return FireEvent(
        source=row["source"],
        acq_datetime=when,
        confidence=row["confidence"][:1].lower(),
        frp=float(row["frp"]) if row.get("frp") else None,
        in_forest=row.get("in_forest") in {"1", "true", "True"},
        geom=Point(float(row["longitude"]), float(row["latitude"]), srid=4326),
    )


class Command(BaseCommand):
    """Replace all fire events with the contents of the CSV (idempotent)."""

    help = "Load FIRMS detections for the AOI."

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument(
            "--path",
            type=Path,
            default=settings.MFIS_DATA_DIR / "reference" / "firms" / "firms_aoi.csv",
        )
        parser.add_argument("--if-empty", action="store_true", help="Skip when rows exist.")

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import."""
        path: Path = options["path"]
        if options["if_empty"] and FireEvent.objects.exists():
            self.stdout.write("fire events already loaded; skipping")
            return
        if not path.exists():
            self.stdout.write(f"{path} not found; no fire events loaded")
            return
        FireEvent.objects.all().delete()
        batch: list[FireEvent] = []
        total = 0
        with path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                batch.append(parse_row(row))
                if len(batch) >= BATCH:
                    FireEvent.objects.bulk_create(batch, ignore_conflicts=True)
                    total += len(batch)
                    batch = []
        FireEvent.objects.bulk_create(batch, ignore_conflicts=True)
        total += len(batch)
        self.stdout.write(self.style.SUCCESS(f"loaded {total} fire events from {path}"))
