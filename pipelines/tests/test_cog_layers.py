"""COG layer building: clip + reproject + valid COG + idempotent manifest (phase 1 criteria)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from pipelines.layers.cog import (
    LayerRecord,
    clip_reproject,
    sha256_file,
    update_manifest,
    write_cog,
)


@pytest.fixture
def tile(tmp_path: Path) -> Path:
    """0.5° x 0.5° EPSG:4326 raster: value = column band (1..20), like Hansen loss years."""
    res = 0.0025
    width = height = 200
    data = np.tile(np.repeat(np.arange(1, 21, dtype=np.uint8), 10), (height, 1))
    path = tmp_path / "tile.tif"
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=width,
        height=height,
        count=1,
        dtype="uint8",
        crs="EPSG:4326",
        transform=from_origin(110.0, 48.5, res, res),
        nodata=0,
    ) as dst:
        dst.write(data, 1)
    return path


def test_clip_reproject_masks_outside_aoi(tile: Path) -> None:
    aoi = box(110.1, 48.1, 110.3, 48.3)
    arr, transform = clip_reproject([tile], aoi, "EPSG:32649", 100.0, nodata=0, outside_value=0)
    assert transform.a == pytest.approx(100.0)
    assert arr.dtype == np.uint8
    inside = arr[arr > 0]
    assert inside.size > 0
    # AOI spans columns 40..120 of the source -> values 5..12 only.
    assert inside.min() >= 4
    assert inside.max() <= 13


def test_write_cog_is_valid_and_deterministic(tile: Path, tmp_path: Path) -> None:
    aoi = box(110.1, 48.1, 110.3, 48.3)
    arr, transform = clip_reproject([tile], aoi, "EPSG:32649", 100.0, nodata=0, outside_value=0)
    a = write_cog(arr, transform, "EPSG:32649", tmp_path / "a.tif", nodata=0)
    b = write_cog(arr, transform, "EPSG:32649", tmp_path / "b.tif", nodata=0)
    assert sha256_file(a) == sha256_file(b)
    with rasterio.open(a) as src:
        assert src.crs.to_epsg() == 32649
        assert src.nodata == 0


def test_manifest_upserts_by_slug(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MFIS_DATA_DIR", str(tmp_path))
    rec = LayerRecord(
        module="m02",
        slug="loss-year",
        title_mn="Ой хорогдсон он",
        title_en="Year of forest loss",
        unit="year",
        cog_path="/data/cog/m02/x.tif",
        dataset_version="v1",
        source_attribution="Hansen",
        license="CC BY 4.0",
        palette="magma",
    )
    update_manifest([rec])
    path = update_manifest([rec])
    layers = json.loads(path.read_text(encoding="utf-8"))["layers"]
    assert [lyr["slug"] for lyr in layers] == ["loss-year"]
