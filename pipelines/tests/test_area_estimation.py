"""Olofsson et al. (2014) estimator against the paper's worked example (Table 8 / Section 5)."""

from __future__ import annotations

import numpy as np
import pytest

from pipelines.validation.area_estimation import allocate, estimate, sample_size

# Olofsson et al. 2014, Remote Sensing of Environment 148: 42-57, numerical example:
# map classes: deforestation, forest gain, stable forest, stable non-forest.
COUNTS = np.array(
    [
        [66, 0, 5, 4],
        [0, 55, 8, 12],
        [1, 0, 153, 11],
        [2, 1, 9, 313],
    ]
)
MAPPED_PIXELS = np.array([200_000, 150_000, 3_200_000, 6_450_000])
PIXEL_HA = 0.09  # 30 m pixels


def test_matches_published_example() -> None:
    w = MAPPED_PIXELS / MAPPED_PIXELS.sum()
    total_ha = MAPPED_PIXELS.sum() * PIXEL_HA
    est = estimate(COUNTS, w, total_ha)
    # Published: deforestation area 21,158 ha ± 6,158 ha (95 %), OA 0.95, UA_def 0.88, PA_def 0.75
    assert est.area[0] == pytest.approx(21_158, rel=0.005)
    half_width = (est.area_ci95[0][1] - est.area_ci95[0][0]) / 2
    assert half_width == pytest.approx(6_158, rel=0.01)
    assert est.oa == pytest.approx(0.95, abs=0.005)
    assert est.users[0] == pytest.approx(0.88, abs=0.005)
    assert est.producers[0] == pytest.approx(0.75, abs=0.01)
    assert sum(est.area) == pytest.approx(total_ha)
    u = np.diag(COUNTS) / COUNTS.sum(axis=1)
    expected_se = np.sqrt(np.sum(w**2 * u * (1 - u) / (COUNTS.sum(axis=1) - 1)))
    assert est.se_oa == pytest.approx(expected_se)


def test_input_validation() -> None:
    with pytest.raises(ValueError, match="sum to 1"):
        estimate(np.eye(2) * 5, np.array([0.5, 0.6]), 100)
    with pytest.raises(ValueError, match="at least 2"):
        estimate(np.array([[1, 0], [0, 5]]), np.array([0.5, 0.5]), 100)


def test_sample_size_and_allocation() -> None:
    w = np.array([0.3, 0.7])
    n = sample_size(w, np.array([0.8, 0.95]), target_se_oa=0.01)
    assert n == int(np.ceil(((0.3 * 0.4 + 0.7 * np.sqrt(0.95 * 0.05)) / 0.01) ** 2))
    assert allocate(n, w, min_per_class=100) == [max(round(0.3 * n), 100), max(round(0.7 * n), 100)]
