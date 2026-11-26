"""Sentinel-2 display encodings and season windows (no Earth Engine needed)."""

from __future__ import annotations

import numpy as np

from pipelines.gee.s2 import Season, seasons
from pipelines.layers.s2_layers import INT16_NODATA, encode_ndvi, encode_truecolor

NODATA = -9999.0


def test_season_windows_from_config() -> None:
    s = seasons()
    assert set(s) == {"spring", "summer", "autumn"}
    assert s["summer"].dates(2025) == ("2025-06-16", "2025-09-01")  # end is exclusive
    assert Season("x", "12-20", "12-31").dates(2024) == ("2024-12-20", "2025-01-01")


def test_encode_ndvi_scales_and_masks() -> None:
    ndvi = np.array([[0.75, -0.2], [NODATA, 1.4]], dtype=np.float32)
    n_obs = np.array([[12, 0], [5, 300]], dtype=np.float32)
    out = encode_ndvi(ndvi, n_obs, NODATA)
    assert out.dtype == np.int16
    assert out[0, 0, 0] == 7500
    assert out[0, 0, 1] == INT16_NODATA  # zero clear observations
    assert out[0, 1, 0] == INT16_NODATA  # fetch nodata
    assert out[0, 1, 1] == 10000  # clipped to 1.0
    assert out[1].tolist() == [[12, 0], [5, 255]]


def test_encode_truecolor_stretch() -> None:
    rgb = np.array([[[0.0, 0.3, 0.6]], [[0.15, 0.3, NODATA]], [[0.0, 0.0, 0.0]]], dtype=np.float32)
    out = encode_truecolor(rgb, 0.3, NODATA)
    assert out.dtype == np.uint8
    assert out[:, 0, 0].tolist() == [1, 128, 1]
    assert out[:, 0, 1].tolist() == [255, 255, 1]
    assert out[:, 0, 2].tolist() == [0, 0, 0]  # any band nodata -> transparent


def test_obs_stats_low_confidence_share() -> None:
    from pipelines.layers.s2_layers import obs_stats

    n_obs = np.array([[0, 1, 2, 3], [4, 5, 6, 7]], dtype=np.int16)
    inside = np.array([[True, True, True, True], [False, False, True, True]])
    stats = obs_stats(n_obs, inside, 3)
    assert stats["low_obs_share"] == 0.5  # 0, 1, 2 of {0,1,2,3,6,7}
    assert stats["n_obs_median"] == 2.5
