"""Blind reference labelling: load, list (blind), save, undo, export."""

from __future__ import annotations

import csv
import json
from io import StringIO
from pathlib import Path

import pytest
from django.core.management import call_command
from django.test import override_settings
from rest_framework.test import APIClient

from apps.analysis.models import ReferenceLabel, ReferenceSample

pytestmark = pytest.mark.django_db

URL = "/api/v1/reference/m01/samples"


def _design(tmp_path: Path) -> Path:
    root = tmp_path / "reference" / "m01" / "reference_2025"
    root.mkdir(parents=True)
    with (root / "key.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["sample_id", "lon", "lat", "map_class", "block_id"])
        w.writerow(["m01-2025-0001", 110.5, 48.5, 1, "47_534"])
        w.writerow(["m01-2025-0002", 110.6, 48.6, 0, "48_535"])
    ring = [[110.5, 48.5], [110.5004, 48.5], [110.5004, 48.5003], [110.5, 48.5003], [110.5, 48.5]]
    (root / "footprints.geojson").write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {"sample_id": "m01-2025-0001"},
                        "geometry": {"type": "Polygon", "coordinates": [ring]},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    with (root / "interpreter_b.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["sample_id", "lon", "lat", "label", "tree_cover_pct", "imagery", "notes"])
        w.writerow(["m01-2025-0002", 110.6, 48.6, "0", "", "Esri 2023", ""])
    return root


def _load(tmp_path: Path) -> Path:
    root = _design(tmp_path)
    with override_settings(MFIS_DATA_DIR=tmp_path):
        call_command("load_reference_sample", "--year", "2025", stdout=StringIO())
        call_command("load_reference_sample", "--year", "2025", stdout=StringIO())  # idempotent
    return root


def test_list_is_blind_and_per_interpreter(api: APIClient, tmp_path: Path) -> None:
    _load(tmp_path)
    assert ReferenceSample.objects.count() == 2
    body = api.get(URL, {"interpreter": "a"}).json()
    assert body["total"] == 2
    assert body["progress"] == {"a": 0, "b": 1}
    first = body["samples"][0]
    assert first["sample_id"] == "m01-2025-0001"
    assert "map_class" not in first
    assert first["label"] is None  # B's CSV answer is not visible to A
    assert len(first["footprint"]) == 5
    b = api.get(URL, {"interpreter": "b"}).json()
    assert b["samples"][1]["label"] == "0"
    assert api.get(URL, {"interpreter": "z"}).status_code == 400


def test_save_undo_and_export(api: APIClient, tmp_path: Path) -> None:
    root = _load(tmp_path)
    put = f"{URL}/m01-2025-0001/labels/a"
    resp = api.put(put, {"label": "1", "tree_cover_pct": 40, "notes": "ойн зах"}, format="json")
    assert resp.status_code == 200
    assert resp.json()["progress"] == {"a": 1, "b": 1}
    resp = api.put(put, {"label": "x"}, format="json")  # replace
    assert ReferenceLabel.objects.get(interpreter="a").label == "x"
    assert api.put(put, {"label": "2"}, format="json").status_code == 400
    assert api.put(put, {"label": "1", "tree_cover_pct": 120}, format="json").status_code == 400
    assert api.put(f"{URL}/nope/labels/a", {"label": "1"}, format="json").status_code == 404
    api.put(put, {"label": "1", "tree_cover_pct": 40}, format="json")
    with override_settings(MFIS_DATA_DIR=tmp_path):
        call_command("export_reference_labels", "--year", "2025", stdout=StringIO())
    rows = list(csv.DictReader((root / "interpreter_a.csv").open(encoding="utf-8")))
    assert [(r["sample_id"], r["label"], r["tree_cover_pct"]) for r in rows] == [
        ("m01-2025-0001", "1", "40"),
        ("m01-2025-0002", "", ""),
    ]
    assert api.delete(put).status_code == 204
    assert not ReferenceLabel.objects.filter(interpreter="a").exists()


def test_not_loaded(api: APIClient) -> None:
    resp = api.get(URL, {"interpreter": "a"})
    assert resp.status_code == 400
    assert resp.json()["code"] == "reference_not_loaded"


def _fire_set(tmp_path: Path) -> Path:
    root = tmp_path / "reference" / "m03" / "fire_check"
    (root / "chips").mkdir(parents=True)
    with (root / "key.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["sample_id", "lon", "lat", "stratum", "block_id"])
        w.writerow(["F0001", 108.1, 49.2, "forest_event", "1_2"])
    (root / "public.json").write_text(
        json.dumps(
            {
                "F0001": {
                    "chips": [{"kind": "post", "file": "F0001_post.png"}],
                    "info": {"first": "2021-04-02", "last": "2021-04-03", "detections": 7},
                }
            }
        ),
        encoding="utf-8",
    )
    (root / "chips" / "F0001_post.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    return root


def test_sample_sets_have_their_own_answers_and_chips(tmp_path: Path) -> None:
    _fire_set(tmp_path)
    api = APIClient()
    with override_settings(MFIS_DATA_DIR=tmp_path):
        call_command("load_reference_sample", "--set", "m03-fires", stdout=StringIO())
        sets = {s["id"]: s for s in api.get("/api/v1/reference/sets").json()["sets"]}
        assert sets["m03-fires"]["answers"] == ["b", "n", "i", "x"]
        assert sets["m03-fires"]["total"] == 1
        body = api.get("/api/v1/reference/m03-fires/samples", {"interpreter": "a"}).json()
        sample = body["samples"][0]
        assert "stratum" not in sample  # blind: never the stratum
        assert sample["info"]["detections"] == 7
        chip = sample["chips"][0]["url"]
        assert chip == "/api/v1/reference/m03-fires/chips/F0001_post.png"
        assert api.get(chip).status_code == 200
        assert api.get("/api/v1/reference/m03-fires/chips/..%2Fkey.csv").status_code == 404
        url = "/api/v1/reference/m03-fires/samples/F0001/labels/a"
        assert api.put(url, {"label": "1"}, format="json").status_code == 400  # forest answer
        saved = api.put(url, {"label": "b", "tree_cover_pct": 40}, format="json").json()
        assert saved["label"] == "b"
        assert saved["tree_cover_pct"] is None  # the fire set asks no tree cover
