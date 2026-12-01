"""Load a reference-sample design into ``reference_sample`` (idempotent).

Reads the set's folder (``apps.analysis.sample_sets``): ``key.csv`` (ids, centres, blocks;
the map class and stratum columns are ignored — interpreters label blind),
``footprints.geojson`` (pixel squares or event outlines), ``public.json`` (image chips and
event dates shown to interpreters, optional) and any answers already typed into
``interpreter_a.csv`` / ``interpreter_b.csv`` (imported only where the database has no answer
yet, so the web page stays the source of truth).

Usage::

    python manage.py load_reference_sample                  # pilot set m01
    python manage.py load_reference_sample --set m01-national
    python manage.py load_reference_sample --all            # every set that exists on disk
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
from apps.analysis.sample_sets import SampleSet, get_set, sample_sets


def sample_dir(module: str, year: int) -> Path:
    """Folder of the pilot design (kept for the m01 accuracy scripts)."""
    return Path(settings.MFIS_DATA_DIR) / "reference" / module / f"reference_{year}"


class Command(BaseCommand):
    """Upsert samples by ``sample_id``; import CSV answers missing from the database."""

    help = "Load a reference-sample design (and CSV answers) for the labelling page."

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument("--set", dest="sample_set", default="m01")
        parser.add_argument("--all", action="store_true", help="load every set found on disk")
        parser.add_argument("--year", type=int, default=None, help="pilot year (set m01)")

    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import."""
        targets = (
            list(sample_sets().values()) if options["all"] else [get_set(options["sample_set"])]
        )
        for s in targets:
            self._load(s, options["year"])

    @transaction.atomic
    def _load(self, s: SampleSet, year_option: int | None) -> None:
        root = s.root()
        if s.id == "m01" and year_option:
            root = sample_dir("m01", year_option)
        key_path = root / "key.csv"
        if not key_path.exists():
            self.stdout.write(f"{key_path} not found; set {s.id} not loaded")
            return
        design = root / "design.json"
        year = (
            (
                int(json.loads(design.read_text(encoding="utf-8")).get("year", 0) or 0)
                if design.exists()
                else 0
            )
            or year_option
            or int(settings.MFIS_CONFIG["m01_mapping"]["feature_year"])
        )
        footprints: dict[str, list[list[float]]] = {}
        fp_path = root / "footprints.geojson"
        if fp_path.exists():
            fc = json.loads(fp_path.read_text(encoding="utf-8"))
            footprints = {
                f["properties"]["sample_id"]: f["geometry"]["coordinates"][0]
                for f in fc["features"]
            }
        public: dict[str, Any] = {}
        pub_path = root / "public.json"
        if pub_path.exists():
            public = json.loads(pub_path.read_text(encoding="utf-8"))
        n = 0
        with key_path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                ring = footprints.get(row["sample_id"])
                ReferenceSample.objects.update_or_create(
                    sample_id=row["sample_id"],
                    defaults={
                        "module": s.module,
                        "sample_set": s.id,
                        "year": year,
                        "split": ReferenceSample.Split.TEST,
                        "block_id": row.get("block_id") or "",
                        "geom": Point(float(row["lon"]), float(row["lat"]), srid=4326),
                        "footprint": Polygon(ring, srid=4326) if ring else None,
                        "meta": public.get(row["sample_id"], {}),
                    },
                )
                n += 1
        imported = sum(self._import_sheet(s, root, who) for who in ("a", "b"))
        self.stdout.write(
            self.style.SUCCESS(
                f"{s.id}: loaded {n} reference samples, imported {imported} CSV answers"
            )
        )

    def _import_sheet(self, s: SampleSet, root: Path, who: str) -> int:
        path = root / f"interpreter_{who}.csv"
        if not path.exists():
            return 0
        valid = set(s.answers)
        done = 0
        with path.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                value = (row.get("label") or "").strip().lower()
                if value not in valid:
                    continue
                sample = ReferenceSample.objects.filter(
                    sample_set=s.id, sample_id=row["sample_id"]
                ).first()
                if sample is None or sample.labels.filter(interpreter=who).exists():
                    continue
                cover = (row.get("tree_cover_pct") or "").strip()
                ReferenceLabel.objects.create(
                    sample=sample,
                    interpreter=who,
                    label=value,
                    tree_cover_pct=int(float(cover)) if cover and s.tree_cover else None,
                    imagery=(row.get("imagery") or "").strip(),
                    notes=(row.get("notes") or "").strip(),
                )
                done += 1
        return done
