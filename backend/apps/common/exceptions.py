"""API error format: ``{"code": "<stable_code>", "detail": ..., "params": {...}}``.

The frontend maps ``code`` to a localised message in ``messages/mn.json`` (§9.2: no Mongolian
copy inside code), so codes are part of the public contract.
"""

from __future__ import annotations

from typing import Any

from rest_framework import status
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import exception_handler


class DomainError(APIException):
    """Business-rule violation with a stable machine-readable ``code``."""

    status_code: int = status.HTTP_400_BAD_REQUEST

    def __init__(self, code: str, detail: str, **params: Any) -> None:
        super().__init__(detail=detail, code=code)
        self.error_code = code
        self.params = params


class DomainNotFoundError(DomainError):
    """A requested resource that does not exist yet (stable ``code``, HTTP 404)."""

    status_code = status.HTTP_404_NOT_FOUND


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Wrap DRF errors into the stable error envelope."""
    response = exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, DomainError):
        response.data = {"code": exc.error_code, "detail": str(exc.detail), "params": exc.params}
    elif isinstance(exc, APIException):
        codes = exc.get_codes()
        code = codes if isinstance(codes, str) else "invalid"
        response.data = {"code": code, "detail": response.data, "params": {}}
    return response
