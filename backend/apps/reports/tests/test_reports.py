"""Module 07 report: rules, job API and a full PDF render."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from conftest import square
from rest_framework.test import APIClient

from apps.aoi.models import Aoi
from apps.reports.models import Report
from apps.reports.rules import recommendations

pytestmark = pytest.mark.django_db


def _summary(metrics: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    return {"modules": [{"module": k, "metrics": v} for k, v in metrics.items()]}


def test_rules_trigger_on_their_conditions() -> None:
    summary = _summary(
        {
            "m01": [{"key": "tree_cover_area", "value": 10_000.0}],
            "m02": [
                {
                    "key": "tree_cover_loss",
                    "value": 500.0,
                    "series": {"x": list(range(2001, 2026)), "y": [0.0] * 20 + [30.0] * 5},
                }
            ],
            "m03": [
                {"key": "recent_fire_detections", "value": 4.0, "forest": 2},
                {
                    "key": "fwi_latest",
                    "value": 25.0,
                    "series": {"thresholds": [11.2, 21.3, 38, 50]},
                },
            ],
            "m04": [{"key": "forest_ndvi_z", "value": -0.4, "severe_share": 0.12}],
        }
    )
    rules = [r.rule for r in recommendations(summary, "mn")]
    # loss: 150 ha in the last 5 years = 1.5 % of 10,000 ha >= 1 %.
    assert rules == ["fires", "fwi", "loss", "health"]


def test_no_rule_gives_the_routine_advice() -> None:
    summary = _summary(
        {
            "m03": [
                {"key": "fwi_latest", "value": 5.0, "series": {"thresholds": [11.2, 21.3, 38, 50]}}
            ],
        }
    )
    recs = recommendations(summary, "en")
    assert [r.rule for r in recs] == ["none"]
    assert "routine" in recs[0].advice


def test_report_job_api(api: APIClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from apps.reports import tasks

    queued: list[int] = []
    monkeypatch.setattr(tasks.build_report, "delay", lambda pk: queued.append(pk))
    aoi_id = api.post("/api/v1/aoi", {"geometry": square(110, 48, 0.2)}, format="json").json()["id"]
    resp = api.post(f"/api/v1/aoi/{aoi_id}/report?locale=en")
    assert resp.status_code == 202
    job = resp.json()
    assert job["status"] == "queued"
    assert queued == [job["job_id"]]
    assert api.get(f"/api/v1/jobs/{job['job_id']}").json()["download_url"] is None
    assert api.post("/api/v1/aoi/999999/report").status_code == 404
    assert api.post(f"/api/v1/aoi/{aoi_id}/report?locale=xx").status_code == 400


def test_render_pdf_end_to_end(api: APIClient, tmp_path: Path) -> None:
    from apps.reports.builder import render_pdf

    aoi_id = api.post("/api/v1/aoi", {"geometry": square(110, 48, 0.2)}, format="json").json()["id"]
    dest = render_pdf(Aoi.objects.get(pk=aoi_id), "mn", tmp_path / "r.pdf")
    data = dest.read_bytes()
    assert data.startswith(b"%PDF")
    assert len(data) > 5_000


def test_build_report_task_marks_done(api: APIClient, tmp_path: Path, settings: Any) -> None:
    from apps.reports.tasks import build_report

    settings.MFIS_DATA_DIR = tmp_path
    aoi_id = api.post("/api/v1/aoi", {"geometry": square(110, 48, 0.2)}, format="json").json()["id"]
    report = Report.objects.create(aoi_id=aoi_id, locale="mn")
    assert build_report(report.pk) == "done"
    report.refresh_from_db()
    assert Path(report.pdf_path).exists()
    resp = api.get(f"/api/v1/reports/{report.pk}/pdf")
    assert resp.status_code == 200
    assert resp["Content-Type"] == "application/pdf"
    assert resp["Content-Disposition"].startswith("attachment;")


def test_download_url_keeps_https_behind_the_proxy(api: APIClient, settings: Any) -> None:
    """Caddy ends TLS: the link must stay https or the browser blocks the download."""
    settings.SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    aoi_id = api.post("/api/v1/aoi", {"geometry": square(110, 48, 0.2)}, format="json").json()["id"]
    report = Report.objects.create(aoi_id=aoi_id, locale="mn", status=Report.Status.DONE)
    job = api.get(f"/api/v1/jobs/{report.pk}", HTTP_X_FORWARDED_PROTO="https").json()
    assert job["download_url"].startswith("https://")
    assert job["download_url"].endswith(f"/api/v1/reports/{report.pk}/pdf")
