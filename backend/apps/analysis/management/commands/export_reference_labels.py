"""Write the web answers to the interpreter sheets read by the accuracy scripts (overwrites).

Usage::

    python manage.py export_reference_labels                   # pilot set m01
    python manage.py export_reference_labels --set m03-fires
    python manage.py export_reference_labels --all
"""

from __future__ import annotations

import csv
from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from apps.analysis.management.commands.load_reference_sample import sample_dir
from apps.analysis.models import ReferenceLabel, ReferenceSample
from apps.analysis.sample_sets import SampleSet, get_set, sample_sets

COLUMNS = ["sample_id", "lon", "lat", "label", "tree_cover_pct", "imagery", "notes"]


class Command(BaseCommand):
    """One CSV per interpreter with every sample of a set (empty label where not answered)."""

    help = "Export reference labels to the set's interpreter_*.csv sheets"

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument("--set", dest="sample_set", default="m01")
        parser.add_argument("--all", action="store_true")
        parser.add_argument("--year", type=int, default=None, help="pilot year (set m01)")

    def handle(self, *args: Any, **options: Any) -> None:
        """Run the export."""
        targets = (
            list(sample_sets().values()) if options["all"] else [get_set(options["sample_set"])]
        )
        for s in targets:
            self._export(s, options["year"])

    def _export(self, s: SampleSet, year_option: int | None) -> None:
        root = sample_dir("m01", year_option) if s.id == "m01" and year_option else s.root()
        samples = list(ReferenceSample.objects.filter(sample_set=s.id).order_by("sample_id"))
        if not samples:
            self.stdout.write(f"{s.id}: no samples loaded; nothing exported")
            return
        root.mkdir(parents=True, exist_ok=True)
        for who in ("a", "b"):
            answers = {
                lab.sample_id: lab
                for lab in ReferenceLabel.objects.filter(sample__in=samples, interpreter=who)
            }
            path = root / f"interpreter_{who}.csv"
            with path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=COLUMNS)
                writer.writeheader()
                for smp in samples:
                    lab = answers.get(smp.pk)
                    writer.writerow(
                        {
                            "sample_id": smp.sample_id,
                            "lon": round(smp.geom.x, 7),
                            "lat": round(smp.geom.y, 7),
                            "label": lab.label if lab else "",
                            "tree_cover_pct": ""
                            if lab is None or lab.tree_cover_pct is None
                            else lab.tree_cover_pct,
                            "imagery": lab.imagery if lab else "",
                            "notes": lab.notes if lab else "",
                        }
                    )
            self.stdout.write(f"{path}: {len(answers)} answers")
