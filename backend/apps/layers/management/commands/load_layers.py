"""Load ``data/cog/layers.json`` (written by pipelines/layers/*) into the ``layer`` table."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction

from apps.layers.coverage import extent_geometry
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
WEATHER_LAYERS = {"fwi-daily", "fwi-latest", "fire-danger-daily"}


def _differs(stored: Any, incoming: Any) -> bool:
    """Field change test tolerant of jsonb key order and date/str round trips."""
    return stored != incoming and str(stored) != str(incoming)


class Command(BaseCommand):
    """Upsert layers by (slug, year); remove layers whose COG no longer exists."""

    help = "Register COG layers from the pipelines manifest."

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument(
            "--path", type=Path, default=settings.MFIS_DATA_DIR / "cog" / "layers.json"
        )
        parser.add_argument(
            "--weather-only", action="store_true", help="Refresh daily FWI products."
        )

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import."""
        path: Path = options["path"]
        if not path.exists():
            self.stdout.write(f"{path} not found; no layers registered")
            return
        records: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["layers"]
        weather_only = options["weather_only"]
        if weather_only:
            records = [rec for rec in records if rec["slug"] in WEATHER_LAYERS]
        kept: set[int] = set()
        for rec in records:
            cog = settings.MFIS_DATA_DIR / rec["cog_path"].removeprefix("/data/")
            if not cog.exists():
                self.stderr.write(f"skip {rec['slug']}: {cog} missing")
                continue
            defaults = {k: rec.get(k) for k in FIELDS if k in rec}
            # The COG checksum rides in legend_json so a rebuilt raster counts as a change.
            defaults["legend_json"] = {
                **(rec.get("legend_json") or {}),
                "_sha256": rec.get("sha256", ""),
            }
            defaults["extent_name"] = rec.get("extent", "pilot")
            old = Layer.objects.filter(slug=rec["slug"], year=rec.get("year")).first()
            changed = old is not None and any(
                _differs(getattr(old, k), v) for k, v in defaults.items()
            )
            if weather_only and old is not None and not changed:
                continue
            defaults["extent"] = extent_geometry(str(defaults["extent_name"]))
            layer, _ = Layer.objects.update_or_create(
                slug=rec["slug"], year=rec.get("year"), defaults=defaults
            )
            if changed:
                layer.zonal_stats.all().delete()  # cached AOI statistics are stale
            kept.add(layer.pk)
        if weather_only:
            self.stdout.write(f"refreshed {len(kept)} weather layers")
            return
        removed, _ = Layer.objects.exclude(pk__in=kept).delete()
        self.stdout.write(
            self.style.SUCCESS(f"registered {len(kept)} layers, removed {removed} stale")
        )
