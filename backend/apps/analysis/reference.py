"""Blind reference-sample labelling API (CLAUDE.md §7.8, §8; docs/reference_protocol.md).

Path segment ``{sample_set}`` names a labelling design (``apps.analysis.sample_sets``; the
pilot set keeps its old id ``m01``):

* ``GET  /reference/sets`` — every set with its answers, size and progress.
* ``GET  /reference/{sample_set}/samples?interpreter=a`` — every sample with *this*
  interpreter's answer only, plus labelling progress of both interpreters. The map class, the
  stratum and the other interpreter's answers are never returned (blind design).
* ``PUT|DELETE /reference/{sample_set}/samples/{sample_id}/labels/{interpreter}`` — save or
  clear one answer.
* ``GET  /reference/{sample_set}/chips/{name}`` — a cached Sentinel-2 image chip (PNG).

``manage.py export_reference_labels --set <id>`` writes the answers to the interpreter CSV
sheets read by the accuracy scripts. There is no user authentication yet: the page is a team
tool on the local deployment.
"""

from __future__ import annotations

import re
from typing import Any

from django.conf import settings
from django.db.models import Count
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.analysis.models import ReferenceLabel, ReferenceSample
from apps.analysis.sample_sets import SampleSet, get_set, sample_sets
from apps.common.exceptions import DomainError, DomainNotFoundError

INTERPRETERS = {c.value for c in ReferenceLabel.Interpreter}
CHIP_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}\.png$")


class LabelInputSerializer(serializers.Serializer[dict[str, Any]]):
    """Body of ``PUT .../labels/{interpreter}`` (the set decides which answers are valid)."""

    # "label" shadows Field.label in the DRF stubs; it is the API field name (docs).
    label = serializers.ChoiceField(choices=[c.value for c in ReferenceLabel.Value])  # type: ignore[assignment]
    tree_cover_pct = serializers.IntegerField(
        min_value=0, max_value=100, allow_null=True, required=False
    )
    imagery = serializers.CharField(max_length=120, allow_blank=True, required=False)
    notes = serializers.CharField(max_length=500, allow_blank=True, required=False)


def _writable() -> None:
    if not getattr(settings, "REFERENCE_LABELLING", True):
        raise DomainError("reference_read_only", "Reference labelling is disabled here.")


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


def progress(sample_set: str) -> dict[str, int]:
    """Number of answered samples per interpreter (counts only, never the answers)."""
    rows = (
        ReferenceLabel.objects.filter(sample__sample_set=sample_set)
        .values("interpreter")
        .annotate(n=Count("id"))
    )
    out = dict.fromkeys(sorted(INTERPRETERS), 0)
    out.update({r["interpreter"]: r["n"] for r in rows})
    return out


def set_payload(s: SampleSet, total: int) -> dict[str, Any]:
    """What the page needs to know about a set (answers, inputs, size, progress)."""
    return {
        "id": s.id,
        "module": s.module,
        "answers": list(s.answers),
        "tree_cover": s.tree_cover,
        "total": total,
        "progress": progress(s.id),
    }


def public_meta(s: SampleSet, meta: dict[str, Any]) -> dict[str, Any]:
    """Sample extras with chip URLs (only what interpreters may see)."""
    chips = [
        {"kind": str(c["kind"]), "url": f"/api/v1/reference/{s.id}/chips/{c['file']}"}
        for c in meta.get("chips", [])
        if CHIP_NAME.match(str(c.get("file", "")))
    ]
    return {"chips": chips, "info": meta.get("info", {})}


class ReferenceSetListView(APIView):
    """``GET /reference/sets``."""

    @extend_schema(responses={200: dict})
    def get(self, request: Request) -> Response:
        """Every labelling set with its size and progress (empty sets included)."""
        totals = {
            r["sample_set"]: r["n"]
            for r in ReferenceSample.objects.values("sample_set").annotate(n=Count("id"))
        }
        return Response(
            {"sets": [set_payload(s, totals.get(s.id, 0)) for s in sample_sets().values()]}
        )


class ReferenceSampleListView(APIView):
    """``GET /reference/{sample_set}/samples?interpreter=a``."""

    @extend_schema(
        parameters=[OpenApiParameter("interpreter", str, required=True, enum=["a", "b"])],
        responses={200: dict},
    )
    def get(self, request: Request, sample_set: str) -> Response:
        """Samples with the requesting interpreter's answers and overall progress."""
        interpreter = _interpreter(request.query_params.get("interpreter"))
        s = get_set(sample_set)
        samples = list(ReferenceSample.objects.filter(sample_set=s.id).order_by("sample_id"))
        if not samples:
            raise DomainError(
                "reference_not_loaded",
                f"No reference sample loaded for {s.id}.",
                module=s.id,
            )
        answers = {
            lab.sample_id: lab
            for lab in ReferenceLabel.objects.filter(
                sample__sample_set=s.id, interpreter=interpreter
            )
        }
        return Response(
            {
                "module": s.id,
                "set": set_payload(s, len(samples)),
                "year": samples[0].year,
                "interpreter": interpreter,
                "total": len(samples),
                "progress": progress(s.id),
                "samples": [
                    {
                        "sample_id": smp.sample_id,
                        "lon": round(smp.geom.x, 7),
                        "lat": round(smp.geom.y, 7),
                        "footprint": smp.footprint.coords[0] if smp.footprint else None,
                        **public_meta(s, smp.meta or {}),
                        **label_payload(answers.get(smp.pk)),
                    }
                    for smp in samples
                ],
            }
        )


class ReferenceLabelView(APIView):
    """``PUT|DELETE /reference/{sample_set}/samples/{sample_id}/labels/{interpreter}``."""

    @extend_schema(request=LabelInputSerializer, responses={200: dict})
    def put(self, request: Request, sample_set: str, sample_id: str, interpreter: str) -> Response:
        """Create or replace one interpreter's answer."""
        _writable()
        who = _interpreter(interpreter)
        s = get_set(sample_set)
        sample = get_object_or_404(ReferenceSample, sample_set=s.id, sample_id=sample_id)
        body = LabelInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        if data["label"] not in s.answers:
            raise DomainError(
                "bad_answer", f"{data['label']} is not an answer of {s.id}.", answer=data["label"]
            )
        label, _ = ReferenceLabel.objects.update_or_create(
            sample=sample,
            interpreter=who,
            defaults={
                "label": data["label"],
                "tree_cover_pct": data.get("tree_cover_pct") if s.tree_cover else None,
                "imagery": data.get("imagery", ""),
                "notes": data.get("notes", ""),
            },
        )
        return Response(
            {"sample_id": sample_id, **label_payload(label), "progress": progress(s.id)}
        )

    @extend_schema(responses={204: None})
    def delete(
        self, request: Request, sample_set: str, sample_id: str, interpreter: str
    ) -> Response:
        """Clear one interpreter's answer (undo)."""
        _writable()
        who = _interpreter(interpreter)
        s = get_set(sample_set)
        sample = get_object_or_404(ReferenceSample, sample_set=s.id, sample_id=sample_id)
        ReferenceLabel.objects.filter(sample=sample, interpreter=who).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ReferenceChipView(APIView):
    """``GET /reference/{sample_set}/chips/{name}`` — cached PNG chip of a sample."""

    @extend_schema(responses={(200, "image/png"): bytes})
    def get(self, request: Request, sample_set: str, name: str) -> FileResponse:
        """Serve one chip file (names are validated; no paths outside the chip folder)."""
        s = get_set(sample_set)
        if not CHIP_NAME.match(name):
            raise DomainNotFoundError("chip_not_found", "No such chip.", name=name)
        path = s.root() / "chips" / name
        if not path.is_file():
            raise DomainNotFoundError("chip_not_found", "No such chip.", name=name)
        response = FileResponse(path.open("rb"), content_type="image/png")
        response["Cache-Control"] = "public, max-age=86400"
        return response
