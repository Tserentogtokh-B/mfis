"""HTTP download helpers with on-disk caching and retry/backoff (CLAUDE.md §11: respect quotas)."""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any

import requests

log = logging.getLogger(__name__)

USER_AGENT = "MFIS-pipelines/0.1 (academic forest monitoring project)"
DEFAULT_TIMEOUT_S = 120
CHUNK_BYTES = 1 << 20


def _session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    return session


def _retry_sleep(attempt: int) -> None:
    time.sleep(min(60.0, 2.0**attempt))


def get_json(url: str, *, retries: int = 4, **kwargs: Any) -> Any:
    """GET a JSON document with exponential backoff."""
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            resp = _session().get(url, timeout=DEFAULT_TIMEOUT_S, **kwargs)
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            log.warning("GET %s failed (attempt %d/%d): %s", url, attempt + 1, retries, exc)
            _retry_sleep(attempt)
    msg = f"GET {url} failed after {retries} attempts"
    raise RuntimeError(msg) from last_error


def post_json(url: str, data: dict[str, str], *, retries: int = 4) -> Any:
    """POST form data and parse a JSON response, with exponential backoff."""
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            resp = _session().post(url, data=data, timeout=DEFAULT_TIMEOUT_S * 2)
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as exc:
            last_error = exc
            log.warning("POST %s failed (attempt %d/%d): %s", url, attempt + 1, retries, exc)
            _retry_sleep(attempt + 1)
    msg = f"POST {url} failed after {retries} attempts"
    raise RuntimeError(msg) from last_error


def download(url: str, dest: Path, *, retries: int = 4, overwrite: bool = False) -> Path:
    """Stream ``url`` to ``dest`` unless it already exists (cache hit).

    The file is written to ``<dest>.part`` first and renamed on success, so an interrupted
    download never leaves a truncated file that looks like a cache hit.
    """
    if dest.exists() and not overwrite:
        log.info("cache hit: %s", dest)
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            with _session().get(url, stream=True, timeout=DEFAULT_TIMEOUT_S) as resp:
                resp.raise_for_status()
                with tmp.open("wb") as fh:
                    for chunk in resp.iter_content(CHUNK_BYTES):
                        fh.write(chunk)
            tmp.replace(dest)
            log.info("downloaded %s -> %s", url, dest)
            return dest
        except requests.RequestException as exc:
            last_error = exc
            log.warning("download %s failed (attempt %d/%d): %s", url, attempt + 1, retries, exc)
            _retry_sleep(attempt)
    msg = f"download {url} failed after {retries} attempts"
    raise RuntimeError(msg) from last_error
