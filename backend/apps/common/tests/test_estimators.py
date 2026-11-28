"""Backend copy of the synthetic area estimator (pipelines/validation/area_estimation)."""

from __future__ import annotations

import math

import pytest

from apps.common.estimators import synthetic_area

# Olofsson et al. (2014) worked example: rows = map class, columns = reference class.
COUNTS = [[66, 0, 5, 4], [0, 55, 8, 12], [1, 0, 153, 11], [2, 1, 9, 313]]
MAPPED_HA = [200_000 * 0.09, 150_000 * 0.09, 3_200_000 * 0.09, 6_450_000 * 0.09]


def test_whole_region_matches_the_published_example() -> None:
    area, se = synthetic_area(MAPPED_HA, COUNTS, 0)
    assert area == pytest.approx(21_158, rel=0.005)  # deforestation area, ha
    assert 1.96 * se == pytest.approx(6_158, rel=0.01)  # 95 % CI half-width, ha


def test_single_stratum_variance() -> None:
    area, se = synthetic_area([100.0], [[30, 70]], 1)
    assert area == pytest.approx(70.0)
    assert se == pytest.approx(100 * math.sqrt(0.7 * 0.3 / 99))
