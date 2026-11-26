"""Module 04 helpers: z classes, exact Mann–Kendall, Theil–Sen."""

from __future__ import annotations

import numpy as np
import pytest

from pipelines.layers.m04_health import display_class, health_class, mk_pvalue, theil_sen_mk


def test_health_classes_follow_section_7_5() -> None:
    z = np.array([0.5, -1.0, -1.01, -2.0, -3.0])
    assert health_class(z).tolist() == [1, 1, 2, 3, 3]


def test_display_bins_are_symmetric() -> None:
    z = np.array([-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0])
    assert display_class(z).tolist() == [1, 2, 3, 4, 5, 6, 7]


def test_exact_mann_kendall_p_values() -> None:
    # n = 7: a strictly monotone series has S = 21; two of 5040 orderings reach |S| = 21.
    assert mk_pvalue(np.array([21]), 7)[0] == pytest.approx(2 / 5040)
    assert mk_pvalue(np.array([0]), 7)[0] == pytest.approx(1.0)
    p = mk_pvalue(np.array([-21, 21, 15]), 7)
    assert p[0] == p[1]
    assert 0 < p[2] < 0.05


def test_theil_sen_and_s_per_pixel() -> None:
    years = np.arange(2019, 2026)
    rising = 0.5 + 0.01 * (years - 2019)
    flat = np.array([0.5, 0.52, 0.49, 0.51, 0.5, 0.48, 0.51])
    series = np.stack([rising, flat], axis=1)
    slope, s = theil_sen_mk(series, years)
    assert slope[0] == pytest.approx(0.01)
    assert s[0] == 21
    assert abs(s[1]) < 10


def test_coarse_grid_nests_exactly() -> None:
    from rasterio.transform import Affine

    from pipelines.common.grid import Grid
    from pipelines.layers.m04_health import coarse_grid, upsample

    fine = Grid("EPSG:32649", Affine(30.0, 0.0, 300_000.0, 0.0, -30.0, 5_400_000.0), 5, 3)
    coarse = coarse_grid(fine, 2)
    assert (coarse.width, coarse.height, coarse.scale) == (3, 2, 60.0)
    assert coarse.transform.c == fine.transform.c
    assert coarse.transform.f == fine.transform.f
    up = upsample(np.arange(6, dtype=float).reshape(2, 3), 2, (3, 5))
    assert up.shape == (3, 5)
    assert up[0].tolist() == [0, 0, 1, 1, 2]
    assert up[2].tolist() == [3, 3, 4, 4, 5]
