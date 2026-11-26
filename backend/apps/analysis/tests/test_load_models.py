"""``manage.py load_models`` registers model cards; ``/models/{module}/card`` serves them."""

from __future__ import annotations

import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APIClient

from apps.analysis.models import ModelRegistry

pytestmark = pytest.mark.django_db


def _entry(module: str, name: str, trained_at: str) -> dict[str, object]:
    return {
        "module": module,
        "name": name,
        "version": "v1",
        "trained_at": trained_at,
        "metrics_json": {"metrics_vs_silver_labels": {"oa": 0.9}},
        "artifact_path": f"data/models/{name}_v1.joblib",
        "card_md": "# Загварын карт",
    }


def _write(tmp_path: Path, entries: list[dict[str, object]]) -> None:
    (tmp_path / "models").mkdir(exist_ok=True)
    (tmp_path / "models" / "registry.json").write_text(
        json.dumps({"models": entries}), encoding="utf-8"
    )


def test_load_models_upserts_and_drops_stale(tmp_path: Path) -> None:
    _write(
        tmp_path,
        [
            _entry("m01", "m01_rf_forest", "2026-11-26T10:00:00+00:00"),
            _entry("m99", "bogus", "2026-11-26T10:00:00+00:00"),
        ],
    )
    ModelRegistry.objects.create(
        module="m03",
        name="old",
        version="v0",
        trained_at="2026-01-01T00:00:00Z",
        artifact_path="x",
        card_md="x",
    )
    out = StringIO()
    with override_settings(MFIS_DATA_DIR=tmp_path):
        call_command("load_models", stdout=out, stderr=StringIO())
        call_command("load_models", stdout=StringIO(), stderr=StringIO())
    assert list(ModelRegistry.objects.values_list("name", flat=True)) == ["m01_rf_forest"]
    assert "registered 1 models, removed 1 stale" in out.getvalue()


def test_model_card_endpoint(tmp_path: Path) -> None:
    _write(tmp_path, [_entry("m01", "m01_rf_forest", "2026-11-26T10:00:00+00:00")])
    with override_settings(MFIS_DATA_DIR=tmp_path):
        call_command("load_models", stdout=StringIO(), stderr=StringIO())
    client = APIClient()
    resp = client.get("/api/v1/models/m01/card")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "m01_rf_forest"
    assert body["metrics"]["metrics_vs_silver_labels"]["oa"] == 0.9
    missing = client.get("/api/v1/models/m02/card")
    assert missing.status_code == 404
    assert missing.json()["code"] == "model_not_registered"
