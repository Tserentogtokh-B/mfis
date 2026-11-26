"""``manage.py load_layers`` registers COG layers from the pipelines manifest."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.test import override_settings

from apps.layers.models import Layer

pytestmark = pytest.mark.django_db


def _record(slug: str, path: str) -> dict[str, object]:
    return {
        "module": "m02",
        "slug": slug,
        "title_mn": "Ой хорогдсон он",
        "title_en": "Year of forest loss",
        "unit": "year",
        "cog_path": path,
        "dataset_version": "Hansen GFC v1.13",
        "source_attribution": "Hansen et al. (2013)",
        "license": "CC BY 4.0",
        "palette": "magma",
        "legend_json": {"rescale": [1, 25]},
        "year": None,
    }


def test_registers_existing_cogs_and_drops_stale(tmp_path: Path) -> None:
    (tmp_path / "cog" / "m02").mkdir(parents=True)
    (tmp_path / "cog" / "m02" / "loss.tif").write_bytes(b"x")
    manifest = tmp_path / "cog" / "layers.json"
    manifest.write_text(
        json.dumps(
            {
                "layers": [
                    _record("loss-year", "/data/cog/m02/loss.tif"),
                    _record("missing", "/data/cog/m02/nope.tif"),
                ]
            }
        ),
        encoding="utf-8",
    )
    Layer.objects.create(
        module="m01",
        slug="stale",
        title_mn="x",
        cog_path="/data/cog/old.tif",
        dataset_version="v0",
        source_attribution="x",
        license="x",
        palette="viridis",
    )
    out = StringIO()
    with override_settings(MFIS_DATA_DIR=tmp_path):
        call_command("load_layers", stdout=out, stderr=StringIO())
    assert list(Layer.objects.values_list("slug", flat=True)) == ["loss-year"]
    assert "registered 1 layers, removed 1 stale" in out.getvalue()
    # Idempotent: a second run keeps one row.
    with override_settings(MFIS_DATA_DIR=tmp_path):
        call_command("load_layers", stdout=StringIO(), stderr=StringIO())
    assert Layer.objects.count() == 1
