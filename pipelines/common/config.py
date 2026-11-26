"""Configuration loading for MFIS pipelines.

All method constants live in ``pipelines/config/mfis.yaml`` and all dataset identifiers in
``pipelines/config/datasets.yaml`` (CLAUDE.md §4, §7). Code reads them through this module so
that nothing is hard-coded.
"""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path
from typing import Any

import yaml

PIPELINES_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = PIPELINES_DIR.parent
CONFIG_DIR = PIPELINES_DIR / "config"


def data_dir() -> Path:
    """Root data directory (``MFIS_DATA_DIR`` env var, default ``<repo>/data``)."""
    return Path(os.environ.get("MFIS_DATA_DIR", REPO_ROOT / "data"))


def reference_dir() -> Path:
    """Directory for downloaded third-party reference data (cached, git-ignored)."""
    return data_dir() / "reference"


def aoi_dir() -> Path:
    """Directory holding AOI GeoJSON files."""
    return data_dir() / "aoi"


def _read_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh)
    if not isinstance(loaded, dict):
        msg = f"{path} must contain a YAML mapping"
        raise TypeError(msg)
    return loaded


@cache
def load_config() -> dict[str, Any]:
    """Return the parsed ``mfis.yaml`` method configuration."""
    return _read_yaml(CONFIG_DIR / "mfis.yaml")


@cache
def load_datasets() -> dict[str, dict[str, Any]]:
    """Return the dataset registry keyed by dataset slug (``datasets.yaml``)."""
    datasets = _read_yaml(CONFIG_DIR / "datasets.yaml")["datasets"]
    if not isinstance(datasets, dict):
        msg = "datasets.yaml: 'datasets' must be a mapping"
        raise TypeError(msg)
    return datasets
