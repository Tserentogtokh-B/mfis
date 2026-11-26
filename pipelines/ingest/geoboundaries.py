"""geoBoundaries (gbOpen) administrative boundaries for Mongolia.

License is read from the geoBoundaries API at download time and stored next to the data
(CLAUDE.md §4.1: "Лицензийг татахад шалга").
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import geopandas as gpd

from pipelines.common.config import load_datasets, reference_dir
from pipelines.common.http import download, get_json

log = logging.getLogger(__name__)

LEVELS = ("ADM0", "ADM1", "ADM2")


def _target_dir() -> Path:
    return reference_dir() / "geoboundaries"


def fetch_level(level: str, iso3: str = "MNG") -> tuple[gpd.GeoDataFrame, dict[str, Any]]:
    """Download (cached) one ADM level; return the GeoDataFrame and its API metadata."""
    if level not in LEVELS:
        msg = f"unsupported level {level!r}"
        raise ValueError(msg)
    api_template = str(load_datasets()["geoboundaries_mng"]["api"])
    meta_path = _target_dir() / f"{iso3}_{level}.meta.json"
    if meta_path.exists():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    else:
        meta = get_json(api_template.format(level=level))
        meta_path.parent.mkdir(parents=True, exist_ok=True)
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    log.info(
        "geoBoundaries %s %s: license=%s source=%s build=%s",
        iso3,
        level,
        meta.get("boundaryLicense"),
        meta.get("boundarySource"),
        meta.get("buildDate"),
    )
    path = download(str(meta["gjDownloadURL"]), _target_dir() / f"{iso3}_{level}.geojson")
    gdf = gpd.read_file(path)
    gdf = gdf.set_crs("EPSG:4326") if gdf.crs is None else gdf.to_crs("EPSG:4326")
    return gdf, meta
