"""Load ``data/national/admin_stats.json`` (pipelines/layers/national.py) into ``admin_stat``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction

from apps.aoi.models import AdminStat, AdminUnit


class Command(BaseCommand):
    """Upsert per-unit national statistics by admin-unit code."""

    help = "Load national tree-cover and loss statistics per aimag and sum."

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument(
            "--path", type=Path, default=settings.MFIS_DATA_DIR / "national" / "admin_stats.json"
        )

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import."""
        path: Path = options["path"]
        if not path.exists():
            self.stdout.write(f"{path} not found; no national statistics loaded")
            return
        payload = json.loads(path.read_text(encoding="utf-8"))
        source = f"{payload.get('tree_cover', '')}; {payload.get('loss', '')}"
        units = {u.code: u for u in AdminUnit.objects.all()}
        loaded = 0
        for code, stats in payload["units"].items():
            unit = units.get(code)
            if unit is None:
                continue
            AdminStat.objects.update_or_create(
                admin_unit=unit, defaults={"stats_json": stats, "source": source}
            )
            loaded += 1
        self.stdout.write(self.style.SUCCESS(f"loaded national statistics for {loaded} units"))
