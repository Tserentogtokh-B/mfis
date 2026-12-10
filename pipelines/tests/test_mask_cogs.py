"""Display COGs are clipped to their extent polygon, not their download rectangle (2026-12-11)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box, mapping

from pipelines.layers.cog import LayerRecord, sha256_file, update_manifest, write_cog
from pipelines.layers.mask_cogs import (
    clip_to_extent,
    matching_cogs,
    refresh_checksums,
    target_for,
)

PILOT = box(110.1, 48.1, 110.3, 48.3)


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Temporary data folder with a pilot AOI (a 0.2° square)."""
    monkeypatch.setenv("MFIS_DATA_DIR", str(tmp_path))
    (tmp_path / "aoi").mkdir()
    fc = {
        "type": "FeatureCollection",
        "features": [{"type": "Feature", "properties": {}, "geometry": mapping(PILOT)}],
    }
    (tmp_path / "aoi" / "pilot.geojson").write_text(json.dumps(fc), encoding="utf-8")
    return tmp_path


def _rect_cog(dest: Path, bands: int = 1) -> Path:
    """A 0.4° EPSG:4326 rectangle around the pilot, every cell valid (value 7)."""
    res = 0.004
    arr = np.full((bands, 100, 100), 7, dtype=np.int16)
    return write_cog(
        arr,
        from_origin(110.0, 48.4, res, res),
        "EPSG:4326",
        dest,
        nodata=-32768,
        overview_resampling="average",
    )


def test_targets_cover_the_rectangular_pilot_layers() -> None:
    assert target_for("m01/s2_ndvi_summer_2025.tif") == ("pilot", "average", None)
    assert target_for("m01/ndvi_summer_2017_landsat8.tif") == ("pilot", "average", None)
    assert target_for("m01/hillshade_glo30.tif") == ("pilot", "nearest", None)
    assert target_for("national/canopy_height_eth_2020.tif") == ("country", "average", 0)
    # Model outputs are already masked by their writers; the 3D terrain DEM must stay whole.
    assert target_for("m01/forest_2025.tif") is None
    assert target_for("national/dem_glo30_90m.tif") is None


def test_clip_to_extent_masks_outside_the_pilot(data: Path) -> None:
    dest = _rect_cog(data / "cog" / "m01" / "s2_ndvi_summer_2025.tif", bands=2)
    clip_to_extent(dest)
    with rasterio.open(dest) as src:
        arr = src.read()
        assert src.nodata == -32768
        inside_px = src.index(110.2, 48.2)
        outside_px = src.index(110.05, 48.35)
    assert (arr[:, inside_px[0], inside_px[1]] == 7).all()
    assert (arr[:, outside_px[0], outside_px[1]] == -32768).all()
    # 0.2° of 0.4° per side: a quarter of the rectangle stays valid.
    assert (arr[0] == 7).mean() == pytest.approx(0.25, abs=0.03)


def test_paths_outside_targets_are_left_alone(data: Path) -> None:
    dest = _rect_cog(data / "cog" / "m01" / "forest_2025.tif")
    before = sha256_file(dest)
    assert clip_to_extent(dest) == dest
    assert sha256_file(dest) == before


def test_rerun_refreshes_manifest_checksums(data: Path) -> None:
    dest = _rect_cog(data / "cog" / "m01" / "hillshade_glo30.tif")
    record = LayerRecord(
        module="m01",
        slug="hillshade",
        title_mn="",
        title_en="",
        unit="",
        cog_path="/data/cog/m01/hillshade_glo30.tif",
        dataset_version="",
        source_attribution="",
        license="",
        palette="none",
        sha256=sha256_file(dest),
    )
    update_manifest([record])
    assert matching_cogs([]) == [dest]
    clip_to_extent(dest)
    assert refresh_checksums([dest]) == 1
    manifest = json.loads((data / "cog" / "layers.json").read_text(encoding="utf-8"))
    assert manifest["layers"][0]["sha256"] == sha256_file(dest)
    assert refresh_checksums([dest]) == 0
