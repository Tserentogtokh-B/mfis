"""Module 03 helpers without Earth Engine: forest frame, fire window, classes, metrics."""

from __future__ import annotations

import numpy as np
import pytest

from pipelines.models.m03_features import TC_NODATA, fire_window_mask, forest_frame
from pipelines.models.m03_predict import class_capture, quantile_classes
from pipelines.models.m03_train import bootstrap_ci, scores


def test_forest_frame_counts_loss_in_the_year_itself() -> None:
    tc = np.array([[50, 50, 50, 5, TC_NODATA]], dtype=np.uint8)
    loss = np.array([[0, 18, 19, 0, 0]], dtype=np.uint8)  # 2018, 2019 loss
    # Year 2019: loss in 2018 removes the pixel; loss in 2019 (the fire year) keeps it.
    assert forest_frame(tc, loss, 2019).tolist() == [[True, False, True, False, False]]


def test_fire_window_mask_is_inclusive() -> None:
    times = np.array(
        ["2020-03-31", "2020-04-01", "2020-07-31", "2020-08-01"], dtype="datetime64[ns]"
    )
    assert fire_window_mask(times, ("04-01", "07-31")).tolist() == [False, True, True, False]


def test_quantile_classes_and_capture() -> None:
    score = np.linspace(0, 1, 101)
    breaks = np.quantile(score, [0.2, 0.4, 0.6, 0.8])
    cls = quantile_classes(score, breaks)
    assert cls.min() == 1
    assert cls.max() == 5
    shares = class_capture(cls, 5)
    assert sum(shares) == pytest.approx(1.0, abs=1e-3)
    assert all(0.15 < s < 0.25 for s in shares)
    assert class_capture(np.array([], dtype=np.uint8), 5) == [0.0] * 5


def test_scores_and_bootstrap_bounds() -> None:
    rng = np.random.default_rng(0)
    y = np.array([0] * 60 + [1] * 20)
    p = np.clip(y * 0.6 + rng.normal(0.2, 0.15, y.size), 0, 1)
    s = scores(y, p, p)
    assert 0.9 < s["roc_auc"] <= 1.0
    ci = bootstrap_ci(y, p, p, np.arange(y.size), n=200, seed=1)
    for key in ("roc_auc", "pr_auc", "brier"):
        lo, hi = ci[key]
        assert lo <= s[key] <= hi


def test_auc_uses_raw_score_brier_uses_calibrated() -> None:
    y = np.array([0, 0, 1, 1])
    raw = np.array([0.1, 0.4, 0.35, 0.8])
    cal = np.array([0.0, 0.5, 0.5, 1.0])  # isotonic-like steps tie two samples
    s = scores(y, raw, cal)
    assert s["roc_auc"] == pytest.approx(0.75)  # raw ranking: 3 of 4 pairs ordered
    assert s["brier"] == pytest.approx((0 + 0.25 + 0.25 + 0) / 4)


def test_cluster_bootstrap_is_wider_than_iid_for_duplicated_clusters() -> None:
    rng = np.random.default_rng(3)
    y0 = np.array([0] * 30 + [1] * 10)
    p0 = np.clip(y0 * 0.3 + rng.normal(0.35, 0.2, y0.size), 0, 1)
    # Every observation repeated 10 times: one cluster of 10 identical pixels per event.
    y, p = np.repeat(y0, 10), np.repeat(p0, 10)
    groups = np.repeat(np.arange(y0.size), 10)
    iid = bootstrap_ci(y, p, p, np.arange(y.size), n=300, seed=1)["roc_auc"]
    clustered = bootstrap_ci(y, p, p, groups, n=300, seed=1)["roc_auc"]
    assert clustered[1] - clustered[0] > 2 * (iid[1] - iid[0])


def test_thin_keeps_one_point_per_cell() -> None:
    import pandas as pd
    from pyproj import Transformer

    from pipelines.models.m03_region import thin

    # Three points inside one 450 m cell (x 1111, y 11938) and one 5 km away, EPSG:32649.
    xs = [500_100.0, 500_200.0, 500_300.0, 505_000.0]
    ys = [5_372_150.0, 5_372_300.0, 5_372_200.0, 5_372_200.0]
    lon, lat = Transformer.from_crs("EPSG:32649", "EPSG:4326", always_xy=True).transform(xs, ys)
    out = thin(
        pd.DataFrame({"lon": lon, "lat": lat}), 450.0, "EPSG:32649", np.random.default_rng(0)
    )
    assert len(out) == 2
    assert lon[3] in out["lon"].tolist()


def test_year_balanced_weights_equalise_years() -> None:
    import pandas as pd

    from pipelines.models.m03_train import sample_weights

    years = pd.Series([2008] * 9 + [2015] * 3)
    w = sample_weights(years, "year_balanced")
    assert w[:9].sum() == pytest.approx(w[9:].sum())
    assert w.mean() == pytest.approx(1.0)
    assert (sample_weights(years, "none") == 1).all()


def _report(pilot_ci: list[float]) -> dict[str, object]:
    return {
        "confidence": "low",
        "meets_target": False,
        "target_auc": 0.8,
        "samples": {
            "train": {"positives": 10, "negatives": 30},
            "test": {"positives": 5, "negatives": 15, "years": [2024, 2026]},
        },
        "leave_year_out_train": {"roc_auc": 0.7},
        "temporal_holdout": {
            "roc_auc": 0.68,
            "ci95": {"roc_auc": [0.62, 0.74]},
            "pilot": {
                "roc_auc": 0.16,
                "ci95": {"roc_auc": pilot_ci},
                "positives": 27,
                "negatives": 81,
            },
        },
    }


def test_brief_warns_when_pilot_auc_is_below_chance() -> None:
    from pipelines.models.registry import brief_m03

    brief = brief_m03(_report([0.088, 0.258]))
    assert brief["map_published"] is True  # region-wide CI is above 0.5
    assert brief["pilot_warning"] == {
        "roc_auc": 0.16,
        "ci95": [0.088, 0.258],
        "positives": 27,
        "years": [2024, 2026],
    }
    assert brief_m03(_report([0.3, 0.62]))["pilot_warning"] is None  # CI reaches 0.5
