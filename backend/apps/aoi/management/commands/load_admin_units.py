"""Load ``data/aoi/admin_units.geojson`` (built by ``pipelines.aoi.make_pilot_aoi``)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.contrib.gis.geos import GEOSGeometry, MultiPolygon
from django.core.management.base import BaseCommand, CommandParser
from django.db import connection, transaction

from apps.aoi.models import AdminUnit


def _as_multipolygon(geometry: dict[str, Any]) -> MultiPolygon:
    geom = GEOSGeometry(json.dumps(geometry), srid=4326)
    if geom.geom_type == "Polygon":
        geom = MultiPolygon(geom, srid=4326)
    if not isinstance(geom, MultiPolygon):
        msg = f"unexpected geometry type {geom.geom_type}"
        raise TypeError(msg)
    return geom


class Command(BaseCommand):
    """Upsert admin units by ``code`` and link parents."""

    help = "Load admin units (country / aimag / sum) from GeoJSON."

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument(
            "--path", type=Path, default=settings.MFIS_DATA_DIR / "aoi" / "admin_units.geojson"
        )
        parser.add_argument(
            "--if-empty", action="store_true", help="Skip when admin units already exist."
        )

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import."""
        path: Path = options["path"]
        if options["if_empty"] and AdminUnit.objects.exists():
            self.stdout.write("admin units already loaded; skipping")
            return
        if not path.exists():
            self.stderr.write(f"{path} not found; run pipelines.aoi.make_pilot_aoi first")
            return
        features = json.loads(path.read_text(encoding="utf-8"))["features"]
        parents: dict[str, str | None] = {}
        for feature in features:
            props = feature["properties"]
            AdminUnit.objects.update_or_create(
                code=props["code"],
                defaults={
                    "name_mn": props["name_mn"],
                    "name_en": props["name_en"],
                    "level": props["level"],
                    "iso": props.get("iso") or "",
                    "geom": _as_multipolygon(feature["geometry"]),
                },
            )
            parents[props["code"]] = props.get("parent_code")
        by_code = {u.code: u for u in AdminUnit.objects.all()}
        for code, parent_code in parents.items():
            unit = by_code[code]
            unit.parent = by_code.get(parent_code) if parent_code else None
            unit.save(update_fields=["parent"])
        with connection.cursor() as cursor:
            cursor.execute(
                "UPDATE admin_unit SET area_ha = ST_Area(ST_Transform(geom, %s)) / 10000.0",
                [settings.MFIS_EQUAL_AREA_SRID],
            )
        self.stdout.write(self.style.SUCCESS(f"loaded {len(features)} admin units from {path}"))
