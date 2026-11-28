"""Module 06 helpers: regression metrics."""

from __future__ import annotations

import numpy as np
import pytest

from pipelines.models.m06_agb import regression_metrics


def test_regression_metrics() -> None:
    y = np.array([10.0, 20.0, 30.0, 40.0])
    perfect = regression_metrics(y, y)
    assert perfect["r2"] == pytest.approx(1.0)
    assert perfect["rmse"] == 0.0
    shifted = regression_metrics(y, y + 5.0)
    assert shifted["bias"] == pytest.approx(5.0)
    assert shifted["rmse"] == pytest.approx(5.0)
    assert shifted["rrmse"] == pytest.approx(5.0 / 25.0)
    assert shifted["r2"] == pytest.approx(1.0 - 4 * 25.0 / 500.0)


def test_conformal_quantile_rank() -> None:
    from pipelines.models.m06_agb import conformal_quantile

    scores = np.arange(1.0, 20.0)  # n = 19, alpha = 0.1 -> ceil(0.9 * 20) = 18th smallest
    assert conformal_quantile(scores, 0.1) == 18.0
    assert conformal_quantile(np.array([1.0, 2.0]), 0.1) == float("inf")


def test_cqr_restores_coverage() -> None:
    from pipelines.models.m06_agb import cqr_scores, cross_conformal_coverage

    rng = np.random.default_rng(0)
    y = rng.normal(0, 2.0, 5000)
    band = np.tile([-1.645, 1.645], (y.size, 1))  # 90 % band for sd 1, data has sd 2
    scores = cqr_scores(y, band)
    folds = rng.integers(0, 5, y.size)
    raw = float(np.mean((y >= band[:, 0]) & (y <= band[:, 1])))
    assert raw < 0.65
    assert cross_conformal_coverage(scores, folds, 0.1) >= 0.89
