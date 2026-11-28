"""Reference sample design (no Earth Engine): exclusion, stratified draws, label compilation."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from pyproj import Transformer
from rasterio.transform import Affine

from pipelines.validation.m01_accuracy import (
    accuracy_report,
    cap_confidence,
    compile_labels,
    confidence_level,
)
from pipelines.validation.reference_sample import draw, training_exclusion

CRS = "EPSG:32649"
TRANSFORM = Affine(30.0, 0.0, 600_000.0, 0.0, -30.0, 5_400_000.0)


def test_training_exclusion_marks_radius() -> None:
    to_geo = Transformer.from_crs(CRS, "EPSG:4326", always_xy=True)
    x, y = TRANSFORM @ (10.5, 20.5)  # centre of pixel row 20, col 10
    lon, lat = to_geo.transform(x, y)
    hit = training_exclusion(np.array([[lon, lat]]), TRANSFORM, (50, 50), CRS, radius_px=2)
    assert hit[20, 10]
    assert hit[22, 10]
    assert hit[20, 12]
    assert not hit[23, 10]
    assert hit.sum() == 13  # 4-connected dilation twice: diamond of radius 2


def test_draw_respects_strata_and_eligibility() -> None:
    classes = np.zeros((40, 40), dtype=np.uint8)
    classes[:, 20:] = 1
    eligible = np.ones_like(classes, dtype=bool)
    eligible[:5, :] = False
    picks = draw(classes, eligible, [30, 10], seed=1)
    assert len(picks) == 40
    assert sum(1 for k, _, _ in picks if k == 1) == 10
    for k, r, c in picks:
        assert classes[r, c] == k
        assert eligible[r, c]
    assert picks == draw(classes, eligible, [30, 10], seed=1)  # reproducible
    with pytest.raises(ValueError, match="eligible pixels"):
        draw(classes, eligible, [5000, 10], seed=1)


def _key(n: int) -> pd.DataFrame:
    return pd.DataFrame(
        {"sample_id": [f"s{i}" for i in range(n)], "map_class": [i % 2 for i in range(n)]}
    )


def test_compile_labels_statuses() -> None:
    key = _key(5)
    a = pd.Series(["1", "0", "1", None, "x"], index=key["sample_id"])
    b = pd.Series(["1", "1", "1", "0", "x"], index=key["sample_id"])
    out = compile_labels(key, a, b, None).set_index("sample_id")
    assert out.loc["s0", "status"] == "agreed"
    assert out.loc["s1", "status"] == "disagree"
    assert out.loc["s3", "status"] == "pending"
    assert out.loc["s4", "status"] == "unusable"
    resolved = compile_labels(key, a, b, pd.Series(["0"], index=["s1"])).set_index("sample_id")
    assert resolved.loc["s1", "status"] == "resolved"
    assert resolved.loc["s1", "label"] == "0"


def test_accuracy_report_waits_for_complete_labels() -> None:
    key = _key(8)
    design = {
        "year": 2025,
        "classes": ["nonforest", "forest"],
        "weights": [0.6, 0.4],
        "mapped_pixels": [600, 400],
        "pixel_ha": 0.09,
    }
    truth = ["0", "1", "0", "1", "0", "1", "1", "1"]  # s6 is mapped 0 but forest
    a = pd.Series(truth, index=key["sample_id"])
    partial = compile_labels(
        key, a, pd.Series([*truth[:6], None, None], index=key["sample_id"]), None
    )
    assert accuracy_report(partial, design)["complete"] is False
    full = accuracy_report(compile_labels(key, a, a, None), design)
    assert full["complete"] is True
    assert full["confusion_rows_map_cols_reference"] == [[3, 1], [0, 4]]
    assert full["forest_area_ha"] == pytest.approx(90 * (0.6 * 0.25 + 0.4))
    assert full["interpreters"]["agreement"] == 1.0


def test_confidence_levels() -> None:
    assert confidence_level(None, 0.9, 0.05) == "low"
    assert confidence_level(0.93, 0.9, 0.05) == "high"
    assert confidence_level(0.87, 0.9, 0.05) == "medium"
    assert confidence_level(0.80, 0.9, 0.05) == "low"


def test_single_interpreter_caps_confidence() -> None:
    assert cap_confidence("high", "medium") == "medium"
    assert cap_confidence("medium", "medium") == "medium"
    assert cap_confidence("low", "medium") == "low"


def test_single_interpreter_labels_are_the_reference() -> None:
    key = _key(4)
    a = pd.Series(["1", "0", "x", "1"], index=key["sample_id"])
    out = compile_labels(key, a, a, None).set_index("sample_id")
    assert out["status"].tolist() == ["agreed", "agreed", "unusable", "agreed"]
    assert out["label"].dropna().tolist() == ["1", "0", "1"]
