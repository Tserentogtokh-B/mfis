"""Celery task that renders the module 07 PDF (§3: long jobs run on the worker)."""

from __future__ import annotations

import logging

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from apps.reports.models import Report

log = logging.getLogger(__name__)


@shared_task(name="mfis.build_report")
def build_report(report_id: int) -> str:
    """Render the report and record its path; the status becomes ``done`` or ``failed``."""
    from apps.reports.builder import render_pdf

    report = Report.objects.select_related("aoi").get(pk=report_id)
    report.status = Report.Status.RUNNING
    report.save(update_fields=["status"])
    dest = settings.MFIS_DATA_DIR / "reports" / f"mfis_report_{report.pk}.pdf"
    try:
        render_pdf(report.aoi, report.locale, dest)
    except Exception as exc:
        log.exception("report %s failed", report_id)
        report.status = Report.Status.FAILED
        report.error = f"{exc.__class__.__name__}: {exc}"[:2000]
        report.finished_at = timezone.now()
        report.save(update_fields=["status", "error", "finished_at"])
        return report.status
    report.status = Report.Status.DONE
    report.pdf_path = str(dest)
    report.finished_at = timezone.now()
    report.save(update_fields=["status", "pdf_path", "finished_at"])
    return report.status
