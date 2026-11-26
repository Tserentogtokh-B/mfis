"""Blind reference-sample labelling API (CLAUDE.md §7.8, §8; docs/reference_protocol.md).

* ``GET  /reference/{module}/samples?interpreter=a`` — every sample with *this* interpreter's
  answer only, plus labelling progress of both interpreters. The map class and the other
  interpreter's answers are never returned (blind design).
* ``PUT|DELETE /reference/{module}/samples/{sample_id}/labels/{interpreter}`` — save or clear
  one answer.

``manage.py export_reference_labels`` writes the answers to the interpreter CSV sheets read by
``pipelines/validation/m01_accuracy.py``. There is no user authentication yet: the page is a
team tool on the local deployment.
"""

from __future__ import annotations

from typing import Any

from django.db.models import Count
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.analysis.models import ReferenceLabel, ReferenceSample
from apps.common.exceptions import DomainError

INTERPRETERS = {c.value for c in ReferenceLabel.Interpreter}


class LabelInputSerializer(serializers.Serializer[dict[str, Any]]):
    """Body of ``PUT .../labels/{interpreter}``."""

    # "label" shadows Field.label in the DRF stubs; it is the API field name (docs).
    label = serializers.ChoiceField(choices=[c.value for c in ReferenceLabel.Value])  # type: ignore[assignment]
    tree_cover_pct = serializers.IntegerField(
        min_value=0, max_value=100, allow_null=True, required=False
    )
    imagery = serializers.CharField(max_length=120, allow_blank=True, required=False)
    notes = serializers.CharField(max_length=500, allow_blank=True, required=False)


def _interpreter(value: str | None) -> str:
    if value not in INTERPRETERS:
        raise DomainError(
            "bad_interpreter", "interpreter must be 'a' or 'b'", interpreter=value or ""
        )
    return value


def label_payload(label: ReferenceLabel | None) -> dict[str, Any]:
    """The interpreter-visible fields of an answer (empty when not labelled yet)."""
    if label is None:
        return {
            "label": None,
            "tree_cover_pct": None,
            "imagery": "",
            "notes": "",
            "updated_at": None,
        }
    return {
        "label": label.label,
        "tree_cover_pct": label.tree_cover_pct,
        "imagery": label.imagery,
        "notes": label.notes,
        "updated_at": label.updated_at.isoformat(),
    }


def progress(module: str) -> dict[str, int]:
    """Number of answered samples per interpreter (counts only, never the answers)."""
    rows = (
        ReferenceLabel.objects.filter(sample__module=module)
        .values("interpreter")
        .annotate(n=Count("id"))
    )
    out = dict.fromkeys(sorted(INTERPRETERS), 0)
    out.update({r["interpreter"]: r["n"] for r in rows})
    return out


class ReferenceSampleListView(APIView):
    """``GET /reference/{module}/samples?interpreter=a``."""

    @extend_schema(
        parameters=[OpenApiParameter("interpreter", str, required=True, enum=["a", "b"])],
        responses={200: dict},
    )
    def get(self, request: Request, module: str) -> Response:
        """Samples with the requesting interpreter's answers and overall progress."""
        interpreter = _interpreter(request.query_params.get("interpreter"))
        samples = list(ReferenceSample.objects.filter(module=module).order_by("sample_id"))
        if not samples:
            raise DomainError(
                "reference_not_loaded",
                f"No reference sample loaded for {module}.",
                module=module,
            )
        answers = {
            lab.sample_id: lab
            for lab in ReferenceLabel.objects.filter(sample__module=module, interpreter=interpreter)
        }
        return Response(
            {
                "module": module,
                "year": samples[0].year,
                "interpreter": interpreter,
                "total": len(samples),
                "progress": progress(module),
                "samples": [
                    {
                        "sample_id": s.sample_id,
                        "lon": round(s.geom.x, 7),
                        "lat": round(s.geom.y, 7),
                        "footprint": s.footprint.coords[0] if s.footprint else None,
                        **label_payload(answers.get(s.pk)),
                    }
                    for s in samples
                ],
            }
        )


class ReferenceLabelView(APIView):
    """``PUT|DELETE /reference/{module}/samples/{sample_id}/labels/{interpreter}``."""

    @extend_schema(request=LabelInputSerializer, responses={200: dict})
    def put(self, request: Request, module: str, sample_id: str, interpreter: str) -> Response:
        """Create or replace one interpreter's answer."""
        who = _interpreter(interpreter)
        sample = get_object_or_404(ReferenceSample, module=module, sample_id=sample_id)
        body = LabelInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        label, _ = ReferenceLabel.objects.update_or_create(
            sample=sample,
            interpreter=who,
            defaults={
                "label": data["label"],
                "tree_cover_pct": data.get("tree_cover_pct"),
                "imagery": data.get("imagery", ""),
                "notes": data.get("notes", ""),
            },
        )
        return Response(
            {"sample_id": sample_id, **label_payload(label), "progress": progress(module)}
        )

    @extend_schema(responses={204: None})
    def delete(self, request: Request, module: str, sample_id: str, interpreter: str) -> Response:
        """Clear one interpreter's answer (undo)."""
        who = _interpreter(interpreter)
        sample = get_object_or_404(ReferenceSample, module=module, sample_id=sample_id)
        ReferenceLabel.objects.filter(sample=sample, interpreter=who).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
