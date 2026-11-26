"""Landsat -> Sentinel-2 NDVI calibration helpers (no Earth Engine needed)."""

from __future__ import annotations

import numpy as np
import pytest

from pipelines.layers.landsat_fill import fit_linear, paired_samples, score


def test_fit_linear_recovers_known_line() -> None:
    rng = np.random.default_rng(0)
    x = rng.uniform(0.2, 0.9, 5000)
    y = 0.03 + 0.95 * x + rng.normal(0, 0.005, x.size)
    fit = fit_linear(x, y)
    assert fit.a == pytest.approx(0.03, abs=0.002)
    assert fit.b == pytest.approx(0.95, abs=0.003)
    assert fit.n == 5000


def test_score_perfect_and_biased() -> None:
    y = np.array([0.2, 0.4, 0.6, 0.8])
    perfect = score(y, y)
    assert perfect.rmse == 0
    assert perfect.r2 == 1
    shifted = score(y, y + 0.1)
    assert shifted.bias == pytest.approx(0.1)
    assert shifted.rmse == pytest.approx(0.1)


def test_paired_samples_filters_and_limits() -> None:
    s2 = np.array([[0.7, 0.6], [np.nan, 0.5]], dtype=np.float32)
    s2_obs = np.array([[5, 2], [9, 7]], dtype=np.float32)  # (0,1) has too few S2 obs
    l8 = np.array([[0.65, 0.55], [0.4, np.nan]], dtype=np.float32)  # (1,1) missing L8
    l8_obs = np.array([[2, 2], [2, 0]], dtype=np.float32)
    inside = np.array([[True, True], [True, True]])
    x, y = paired_samples(
        s2, s2_obs, l8, l8_obs, inside, min_s2_obs=3, n=10, rng=np.random.default_rng(1)
    )
    assert x.tolist() == pytest.approx([0.65])
    assert y.tolist() == pytest.approx([0.7])


def test_paired_samples_respects_sample_cap_and_aoi() -> None:
    shape = (100, 100)
    s2 = np.full(shape, 0.7, dtype=np.float32)
    l8 = np.full(shape, 0.6, dtype=np.float32)
    obs = np.full(shape, 5, dtype=np.float32)
    inside = np.zeros(shape, dtype=bool)
    inside[:50] = True
    x, _ = paired_samples(
        s2, obs, l8, obs, inside, min_s2_obs=3, n=1000, rng=np.random.default_rng(2)
    )
    assert x.size == 1000
