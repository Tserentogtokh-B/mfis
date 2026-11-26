"""Load the pipelines reference-sample design into ``reference_sample`` (idempotent).

Reads ``<data>/reference/<module>/reference_<year>/``: ``key.csv`` (ids, centres, blocks; the
map class column is ignored — interpreters label blind), ``footprints.geojson`` (30 m squares)
and any answers already typed into ``interpreter_a.csv`` / ``interpreter_b.csv`` (imported only
where the database has no answer yet, so the web page stays the source of truth).
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib.gis.geos import Point, Polygon
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction

from apps.analysis.models import ReferenceLabel, ReferenceSample

VALID = {c.value for c in ReferenceLabel.Value}


def sample_dir(module: str, year: int) -> Path:
    """Folder of one reference design."""
    return settings.MFIS_DATA_DIR / "reference" / module / f"reference_{year}"


class Command(BaseCommand):
    """Upsert samples by ``sample_id``; import CSV answers missing from the database."""

    help = "Load a reference-sample design (and CSV answers) for the labelling page."

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument("--module", default="m01")
        parser.add_argument("--year", type=int, default=None)

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import."""
        module: str = options["module"]
        year: int = options["year"] or int(settings.MFIS_CONFIG["m01_mapping"]["feature_year"])
        root = sample_dir(module, year)
        key_path = root / "key.csv"
        if not key_path.exists():
            self.stdout.write(f"{key_path} not found; no reference sample loaded")
            return
        footprints: dict[str, list[list[float]]] = {}
        fp_path = root / "footprints.geojson"
        if fp_path.exists():
            fc = json.loads(fp_path.read_text(encoding="utf-8"))
            footprints = {
                f["properties"]["sample_id"]: f["geometry"]["coordinates"][0]
                for f in fc["features"]
            }
        n = 0
        with key_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                ring = footprints.get(row["sample_id"])
                ReferenceSample.objects.update_or_create(
                    sample_id=row["sample_id"],
                    defaults={
                        "module": module,
                        "year": year,
                        "split": ReferenceSample.Split.TEST,
                        "block_id": row["block_id"],
                        "geom": Point(float(row["lon"]), float(row["lat"]), srid=4326),
                        "footprint": Polygon(ring, srid=4326) if ring else None,
                    },
                )
                n += 1
        imported = sum(self._import_sheet(root, who) for who in ("a", "b"))
        self.stdout.write(
            self.style.SUCCESS(f"loaded {n} reference samples, imported {imported} CSV answers")
        )

    def _import_sheet(self, root: Path, who: str) -> int:
        path = root / f"interpreter_{who}.csv"
        if not path.exists():
            return 0
        done = 0
        with path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                value = (row.get("label") or "").strip().lower()
                if value not in VALID:
                    continue
                sample = ReferenceSample.objects.filter(sample_id=row["sample_id"]).first()
                if sample is None or sample.labels.filter(interpreter=who).exists():
                    continue
                cover = (row.get("tree_cover_pct") or "").strip()
                ReferenceLabel.objects.create(
                    sample=sample,
                    interpreter=who,
                    label=value,
                    tree_cover_pct=int(float(cover)) if cover else None,
                    imagery=(row.get("imagery") or "").strip(),
                    notes=(row.get("notes") or "").strip(),
                )
                done += 1
        return done
