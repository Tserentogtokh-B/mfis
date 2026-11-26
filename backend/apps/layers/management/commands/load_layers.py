"""Load ``data/cog/layers.json`` (written by pipelines/layers/*) into the ``layer`` table."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction

from apps.layers.models import Layer

FIELDS = (
    "module",
    "title_mn",
    "title_en",
    "unit",
    "date_start",
    "date_end",
    "cog_path",
    "dataset_version",
    "source_attribution",
    "license",
    "palette",
    "legend_json",
)


class Command(BaseCommand):
    """Upsert layers by (slug, year); remove layers whose COG no longer exists."""

    help = "Register COG layers from the pipelines manifest."

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument(
            "--path", type=Path, default=settings.MFIS_DATA_DIR / "cog" / "layers.json"
        )

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import."""
        path: Path = options["path"]
        if not path.exists():
            self.stdout.write(f"{path} not found; no layers registered")
            return
        records: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["layers"]
        kept: set[int] = set()
        for rec in records:
            cog = settings.MFIS_DATA_DIR / rec["cog_path"].removeprefix("/data/")
            if not cog.exists():
                self.stderr.write(f"skip {rec['slug']}: {cog} missing")
                continue
            layer, _ = Layer.objects.update_or_create(
                slug=rec["slug"],
                year=rec.get("year"),
                defaults={k: rec.get(k) for k in FIELDS if k in rec},
            )
            kept.add(layer.pk)
        removed, _ = Layer.objects.exclude(pk__in=kept).delete()
        self.stdout.write(
            self.style.SUCCESS(f"registered {len(kept)} layers, removed {removed} stale")
        )
