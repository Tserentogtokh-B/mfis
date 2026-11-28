"""National FWI classes and the 5 x 5 danger rule."""

from __future__ import annotations

import numpy as np

from pipelines.features.fwi_national import classes, danger, national_grid


def test_effis_classes_with_top_two_merged() -> None:
    fwi = np.array([0.0, 11.19, 11.2, 21.3, 37.9, 38.0, 49.9, 50.0, 70.1, np.nan])
    assert classes(fwi).tolist() == [1, 1, 2, 3, 3, 4, 4, 5, 5, 0]


def test_danger_matrix_is_monotone_and_symmetric() -> None:
    s, f = np.meshgrid(np.arange(1, 6), np.arange(1, 6))
    d = danger(s, f)
    assert d[0, 0] == 1
    assert d[4, 4] == 5
    assert (d == d.T).all()
    assert (np.diff(d, axis=0) >= 0).all()
    assert (np.diff(d, axis=1) >= 0).all()
    assert danger(np.array([0, 3]), np.array([3, 0])).tolist() == [0, 0]


def test_national_grid_on_era5_cells() -> None:
    grid = national_grid()
    # Cell edges at -180.05 + k * 0.1 (ERA5-Land native grid).
    assert round((grid.transform.c + 180.05) / 0.1, 6) % 1 == 0
    assert 300 < grid.width < 360
    assert 100 < grid.height < 130
