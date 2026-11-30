"""Best-available-products plan (2026-11-30): estimators and helpers added with it."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from pipelines.gee import download as dl
from pipelines.layers.m02_layers import rbr
from pipelines.models.m01_embedding import paired_gain
from pipelines.models.m01_predict import chunk_px
from pipelines.validation.area_estimation import estimate
from pipelines.validation.m01_accuracy import stehman_classes


def _sample() -> tuple[pd.DataFrame, pd.DataFrame, dict[str, list[int]]]:
    """Eight samples in two strata (map classes 0, 1) with reference labels."""
    map_class = [0, 0, 0, 0, 1, 1, 1, 1]
    labels_ref = [0, 0, 0, 1, 1, 1, 0, 1]
    key = pd.DataFrame({"sample_id": [f"s{i}" for i in range(8)], "map_class": map_class})
    labels = key.assign(label=[str(v) for v in labels_ref], status="agreed")
    design = {"mapped_pixels": [600, 400]}
    return key, labels, design


def test_rbr_matches_parks_2014() -> None:
    dnbr = np.array([0.5, 0.0])
    pre = np.array([0.5, 0.2])
    assert rbr(dnbr, pre) == pytest.approx([0.5 / 1.501, 0.0])


def test_chunk_px_keeps_requests_small() -> None:
    assert chunk_px(44) == 384  # the v1 stack (43 features + n_obs) kept its old chunk size
    assert chunk_px(108) == 256  # v2: 107 features + n_obs
    assert chunk_px(10_000) == 64


def test_stehman_on_the_sampled_map_equals_olofsson() -> None:
    key, labels, design = _sample()
    got = stehman_classes(key, labels, design, key["map_class"].to_numpy())
    counts = np.array([[3, 1], [1, 3]])
    w = np.array(design["mapped_pixels"], dtype=float)
    ref = estimate(counts, w / w.sum(), 1000.0)
    assert got["oa"] == pytest.approx(ref.oa, abs=1e-4)
    assert got["users"][1] == pytest.approx(ref.users[1], abs=1e-4)
    assert got["producers"][1] == pytest.approx(ref.producers[1], abs=1e-4)
    assert got["map_changed_samples"] == 0
    # Weighted rows reproduce the sample counts when the map is the sampled one.
    assert got["confusion_rows_map_cols_reference"] == [[3.0, 1.0], [1.0, 3.0]]


def test_paired_gain_counts_fixed_errors() -> None:
    key, labels, design = _sample()
    current = key["map_class"].to_numpy()
    better = current.copy()
    better[3] = 1  # fixes the omission in stratum 0
    better[6] = 0  # fixes the commission in stratum 1
    gain = paired_gain(key, labels, design, current, better)
    assert gain["n_changed"] == 2
    assert gain["oa_gain"] == pytest.approx(0.6 * 0.25 + 0.4 * 0.25)
    same = paired_gain(key, labels, design, current, current)
    assert same["oa_gain"] == 0
    assert same["significant"] is False


def test_cached_chunk_is_refetched_when_unreadable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("time.sleep", lambda _s: None)
    window = (0, 0, 2, 3)
    good = tmp_path / "0_0.npy"
    dl._save_cached(good, np.ones((1, 2, 3), dtype="float32"))
    assert dl._load_cached(good, window) is not None
    assert dl._load_cached(good, (0, 0, 4, 3)) is None  # cached with another chunk size
    broken = tmp_path / "0_3.npy"
    broken.write_bytes(good.read_bytes()[:100])  # header only, data missing
    assert dl._load_cached(broken, window) is None
    assert dl._load_cached(tmp_path / "missing.npy", window) is None


def test_agreement_separates_pattern_from_scale() -> None:
    from pipelines.validation.global_checks import agreement

    obs = np.array([10.0, 12.0, 14.0, 16.0])
    same = agreement(obs.copy(), obs)
    assert same["r2"] == 1.0
    assert same["pearson_r"] == 1.0
    stretched = agreement(13.0 + 2 * (obs - 13.0), obs)  # right ranking, twice the spread
    assert stretched["pearson_r"] == 1.0
    assert stretched["r2"] < 0.5
    assert stretched["sd_predicted"] == pytest.approx(2 * stretched["sd_observed"], abs=0.01)
