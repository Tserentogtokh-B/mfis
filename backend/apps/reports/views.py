"""Report endpoints (§10): ``POST /aoi/{id}/report`` -> job; ``GET /jobs/{id}``; PDF download."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.aoi.models import Aoi
from apps.common.exceptions import DomainError, DomainNotFoundError
from apps.reports.models import Report
from apps.reports.tasks import build_report


def job_payload(report: Report, request: Request) -> dict[str, Any]:
    """Job state as returned by both endpoints."""
    return {
        "job_id": report.pk,
        "aoi_id": report.aoi_id,
        "status": report.status,
        "error": report.error or None,
        "created_at": report.created_at.isoformat(),
        "finished_at": report.finished_at.isoformat() if report.finished_at else None,
        "download_url": (
            request.build_absolute_uri(f"/api/v1/reports/{report.pk}/pdf")
            if report.status == Report.Status.DONE
            else None
        ),
    }


class AoiReportView(APIView):
    """``POST /aoi/{id}/report?locale=mn`` — queue the module 07 PDF for an AOI."""

    @extend_schema(request=None, responses={202: dict})
    def post(self, request: Request, pk: int) -> Response:
        """Create the job and queue the Celery task."""
        aoi = Aoi.objects.filter(pk=pk).first()
        if aoi is None:
            raise DomainNotFoundError("not_found", "AOI not found")
        locale = str(request.query_params.get("locale", "mn"))
        if locale not in {"mn", "en"}:
            raise DomainError("bad_locale", "locale must be mn or en")
        report = Report.objects.create(aoi=aoi, locale=locale)
        build_report.delay(report.pk)
        return Response(job_payload(report, request), status=status.HTTP_202_ACCEPTED)


class JobView(APIView):
    """``GET /jobs/{id}`` — state of a report job."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request, pk: int) -> Response:
        """Return the job state (poll until ``done`` or ``failed``)."""
        report = Report.objects.filter(pk=pk).first()
        if report is None:
            raise DomainNotFoundError("not_found", "job not found")
        return Response(job_payload(report, request))


class ReportPdfView(APIView):
    """``GET /reports/{id}/pdf`` — the finished PDF."""

    @extend_schema(responses={(200, "application/pdf"): bytes})
    def get(self, request: Request, pk: int) -> FileResponse:
        """Stream the PDF as an attachment."""
        report = get_object_or_404(Report, pk=pk, status=Report.Status.DONE)
        path = Path(report.pdf_path)
        if not path.exists():
            raise DomainNotFoundError("not_found", "report file missing")
        name = f"MFIS_report_{report.aoi_id}_{report.created_at:%Y%m%d}.pdf"
        return FileResponse(path.open("rb"), as_attachment=True, filename=name)
