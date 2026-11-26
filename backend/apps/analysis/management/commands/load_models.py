"""Load ``data/models/registry.json`` (written by pipelines/models/*) into ``model_registry``."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction
from django.utils.dateparse import parse_datetime

from apps.analysis.models import ModelRegistry
from apps.common.modules import Module


class Command(BaseCommand):
    """Upsert models by (module, name, version); the registry file is the source of truth."""

    help = "Register trained models and their model cards from the pipelines registry."

    def add_arguments(self, parser: CommandParser) -> None:
        """CLI arguments."""
        parser.add_argument(
            "--path", type=Path, default=settings.MFIS_DATA_DIR / "models" / "registry.json"
        )

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        """Run the import."""
        path: Path = options["path"]
        if not path.exists():
            self.stdout.write(f"{path} not found; no models registered")
            return
        entries: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["models"]
        valid_modules = {m.value for m in Module}
        kept: set[int] = set()
        for entry in entries:
            if entry["module"] not in valid_modules:
                self.stderr.write(f"skip {entry['name']}: unknown module {entry['module']}")
                continue
            trained_at = parse_datetime(entry["trained_at"])
            if trained_at is None:
                self.stderr.write(f"skip {entry['name']}: bad trained_at {entry['trained_at']}")
                continue
            model, _ = ModelRegistry.objects.update_or_create(
                module=entry["module"],
                name=entry["name"],
                version=entry["version"],
                defaults={
                    "trained_at": trained_at,
                    "metrics_json": entry.get("metrics_json", {}),
                    "artifact_path": entry.get("artifact_path", ""),
                    "card_md": entry.get("card_md", ""),
                },
            )
            kept.add(model.pk)
        removed, _ = ModelRegistry.objects.exclude(pk__in=kept).delete()
        self.stdout.write(
            self.style.SUCCESS(f"registered {len(kept)} models, removed {removed} stale")
        )
