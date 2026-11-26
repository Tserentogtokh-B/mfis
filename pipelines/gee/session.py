"""Earth Engine session setup (CLAUDE.md §11: credentials only via .env / mounted secrets).

Two ways to authenticate, both kept outside git:

1. User OAuth (default): ``earthengine authenticate --auth_mode=notebook`` stores a refresh
   token in ``~/.config/earthengine/credentials`` (mounted from ``.secrets/earthengine``).
2. Service account: ``GEE_SERVICE_ACCOUNT`` + ``GEE_SERVICE_ACCOUNT_KEY_FILE`` (JSON key path).

``GEE_PROJECT`` must name a Cloud project registered for Earth Engine (noncommercial).
"""

from __future__ import annotations

import os
from functools import cache

import ee


class GeeNotConfiguredError(RuntimeError):
    """Raised when Earth Engine credentials or the project id are missing."""


@cache
def initialize() -> str:
    """Initialise Earth Engine once per process; return the Cloud project id in use."""
    project = os.environ.get("GEE_PROJECT", "").strip()
    if not project:
        msg = "GEE_PROJECT is empty: set it in .env (see docs/setup_access.md)"
        raise GeeNotConfiguredError(msg)
    account = os.environ.get("GEE_SERVICE_ACCOUNT", "").strip()
    key_file = os.environ.get("GEE_SERVICE_ACCOUNT_KEY_FILE", "").strip()
    try:
        if account and key_file:
            credentials = ee.ServiceAccountCredentials(account, key_file)
            ee.Initialize(credentials=credentials, project=project)
        else:
            ee.Initialize(project=project)
    except Exception as exc:  # ee raises several types (EEException, google.auth errors)
        msg = f"Earth Engine initialisation failed for project {project!r}: {exc}"
        raise GeeNotConfiguredError(msg) from exc
    return project
