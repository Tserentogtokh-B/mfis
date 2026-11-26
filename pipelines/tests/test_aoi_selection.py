"""Pilot AOI selection: forest fraction and connected-combination search."""

from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin
from shapely.geometry import box

from pipelines.aoi.forest_fraction import forest_fraction
from pipelines.aoi.make_pilot_aoi import connected_combinations, select_sums
from pipelines.common.geo import area_km2


def grid_sums(forest: list[float]) -> gpd.GeoDataFrame:
    """A 1 x N row of adjacent 0.5° boxes with given forest fractions."""
    geoms = [box(110 + 0.5 * i, 48, 110.5 + 0.5 * i, 48.5) for i in range(len(forest))]
    gdf = gpd.GeoDataFrame(
        {
            "shapeID": [f"S{i}" for i in range(len(forest))],
            "name_mn": [f"Сум {i}" for i in range(len(forest))],
            "forest_fraction": forest,
        },
        geometry=geoms,
        crs="EPSG:4326",
    )
    gdf["area_km2"] = area_km2(gdf)
    gdf["forest_km2"] = gdf["area_km2"] * gdf["forest_fraction"]
    return gdf


def test_connected_combinations_on_a_path() -> None:
    neighbours = {"a": {"b"}, "b": {"a", "c"}, "c": {"b"}}
    area = {"a": 1.0, "b": 1.0, "c": 1.0}
    combos = connected_combinations(neighbours, area, max_size=3, max_area=10)
    # a, b, c, ab, bc, abc — but never the disconnected {a, c}
    assert len(combos) == 6
    assert frozenset({"a", "c"}) not in combos


def test_connected_combinations_respect_area_cap() -> None:
    neighbours = {"a": {"b"}, "b": {"a"}}
    combos = connected_combinations(neighbours, {"a": 5.0, "b": 6.0}, max_size=2, max_area=10)
    assert combos == {frozenset({"a"}), frozenset({"b"})}


def test_select_sums_maximises_forest_within_tolerance() -> None:
    sums = grid_sums([0.1, 0.9, 0.8, 0.05])
    one = float(sums["area_km2"].iloc[0])
    chosen, table = select_sums(sums, target_km2=2 * one, tolerance=(0.8, 1.3), max_sums=3)
    assert set(chosen) == {"S1", "S2"}
    assert chosen[0] == "S1"  # ordered by forest area
    assert table["forest_km2"].is_monotonic_decreasing


def test_select_sums_raises_when_no_combination_fits() -> None:
    sums = grid_sums([0.5, 0.5])
    with pytest.raises(ValueError, match="no connected combination"):
        select_sums(sums, target_km2=1.0, tolerance=(0.8, 1.3), max_sums=2)


def test_forest_fraction_on_synthetic_raster(tmp_path: Path) -> None:
    # 0.00025° pixels like Hansen; left half 60 % tree cover, right half 5 %.
    res = 0.00025
    width, height = 4000, 2000  # 1° x 0.5°
    data = np.zeros((height, width), dtype=np.uint8)
    data[:, : width // 2] = 60
    data[:, width // 2 :] = 5
    path = tmp_path / "treecover.tif"
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=height,
        width=width,
        count=1,
        dtype="uint8",
        crs="EPSG:4326",
        transform=from_origin(110.0, 48.5, res, res),
    ) as dst:
        dst.write(data, 1)
    polys = gpd.GeoDataFrame(
        geometry=[box(110.0, 48.0, 110.5, 48.5), box(110.5, 48.0, 111.0, 48.5)], crs="EPSG:4326"
    )
    result = forest_fraction(polys, [path], threshold_pct=10, decimation=4)
    assert result["forest_fraction"].tolist() == pytest.approx([1.0, 0.0], abs=0.01)
    assert (result["sampled_weight"] > 0).all()
