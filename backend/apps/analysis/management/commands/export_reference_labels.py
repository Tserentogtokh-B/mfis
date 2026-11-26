"""Write the web answers to the interpreter sheets read by ``m01_accuracy`` (overwrites them)."""

from __future__ import annotations

import csv
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

from apps.analysis.management.commands.load_reference_sample import sample_dir
from apps.analysis.models import ReferenceLabel, ReferenceSample

COLUMNS = ["sample_id", "lon", "lat", "label", "tree_cover_pct", "imagery", "notes"]


class Command(BaseCommand):
    """One CSV per interpreter with every sample (empty label where not answered)."""

    help = "Export reference labels to data/reference/<module>/reference_<year>/interpreter_*.csv"

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument("--module", default="m01")
        parser.add_argument("--year", type=int, default=None)

    def handle(self, *args: Any, **options: Any) -> None:
        """Run the export."""
        module: str = options["module"]
        year: int = options["year"] or int(settings.MFIS_CONFIG["m01_mapping"]["feature_year"])
        root = sample_dir(module, year)
        root.mkdir(parents=True, exist_ok=True)
        samples = list(ReferenceSample.objects.filter(module=module, year=year))
        for who in ("a", "b"):
            answers = {
                lab.sample_id: lab
                for lab in ReferenceLabel.objects.filter(sample__in=samples, interpreter=who)
            }
            path = root / f"interpreter_{who}.csv"
            with path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=COLUMNS)
                writer.writeheader()
                for s in samples:
                    lab = answers.get(s.pk)
                    writer.writerow(
                        {
                            "sample_id": s.sample_id,
                            "lon": round(s.geom.x, 7),
                            "lat": round(s.geom.y, 7),
                            "label": lab.label if lab else "",
                            "tree_cover_pct": ""
                            if lab is None or lab.tree_cover_pct is None
                            else lab.tree_cover_pct,
                            "imagery": lab.imagery if lab else "",
                            "notes": lab.notes if lab else "",
                        }
                    )
            self.stdout.write(f"{path}: {len(answers)} answers")
