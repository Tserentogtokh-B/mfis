"""AOI summary and model-card endpoints."""

from __future__ import annotations

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.analysis.models import ModelRegistry
from apps.analysis.national_stats import national_stats
from apps.analysis.summary import build_summary
from apps.aoi.models import Aoi
from apps.common.exceptions import DomainError, DomainNotFoundError
from apps.common.modules import Module


class AoiSummaryView(APIView):
    """``GET /aoi/{id}/summary`` — data for every module card."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request, pk: int) -> Response:
        """Return the module summary for one AOI."""
        aoi = get_object_or_404(Aoi, pk=pk)
        return Response(build_summary(aoi))


class ModelCardView(APIView):
    """``GET /models/{module}/card`` — latest registered model card."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request, module: str) -> Response:
        """Return the newest model card for ``module``."""
        if module not in {m.value for m in Module}:
            raise DomainError("unknown_module", f"Unknown module {module!r}.", module=module)
        model = ModelRegistry.objects.filter(module=module).order_by("-trained_at").first()
        if model is None:
            raise DomainNotFoundError(
                "model_not_registered", f"No model registered for {module} yet.", module=module
            )
        return Response(
            {
                "module": model.module,
                "name": model.name,
                "version": model.version,
                "trained_at": model.trained_at,
                "metrics": model.metrics_json,
                "card_md": model.card_md,
            }
        )


class NationalStatsView(APIView):
    """``GET /stats/national`` — country facts for the landing page."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        """Tree cover, loss series, top aimags and reference-sample accuracy."""
        return Response(national_stats())
