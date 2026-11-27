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
