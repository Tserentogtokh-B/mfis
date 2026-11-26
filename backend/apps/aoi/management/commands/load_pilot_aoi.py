"""Load the pilot AOI from ``data/aoi/pilot.geojson`` (CLAUDE.md §2: configurable AOI)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser

from apps.aoi.models import AdminUnit, Aoi
from apps.aoi.services import clean_aoi_geometry


class Command(BaseCommand):
    """Upsert the pilot AOI keyed by its ``properties.id``."""

    help = "Load the pilot AOI GeoJSON into the aoi table."

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument(
            "--path", type=Path, default=settings.MFIS_DATA_DIR / "aoi" / "pilot.geojson"
        )

    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import."""
        path: Path = options["path"]
        if not path.exists():
            self.stderr.write(f"{path} not found")
            return
        feature = json.loads(path.read_text(encoding="utf-8"))["features"][0]
        props: dict[str, Any] = feature["properties"]
        clean = clean_aoi_geometry(feature["geometry"])
        sum_codes = [s["code"] for s in props.get("sums", [])]
        admin_unit = (
            AdminUnit.objects.filter(code=sum_codes[0]).first() if len(sum_codes) == 1 else None
        )
        aoi, created = Aoi.objects.update_or_create(
            key=props["id"],
            defaults={
                "name_mn": props["name_mn"],
                "source": Aoi.Source.ADMIN,
                "admin_unit": admin_unit,
                "is_pilot": True,
                "properties": props,
                "geom": clean.geom,
                "area_ha": clean.area_ha,
            },
        )
        verb = "created" if created else "updated"
        self.stdout.write(
            self.style.SUCCESS(f"{verb} pilot AOI {aoi.key}: {clean.area_ha / 100:.0f} km²")
        )
