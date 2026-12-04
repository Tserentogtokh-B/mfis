"""National reference labels (A/B/joint decision), training sample distance and block CV."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pandas as pd
import pytest

from pipelines.models import m01_national
from pipelines.validation.national_accuracy import confidence
from pipelines.validation.national_labels import (
    build_resolve_set,
    combine,
    disputed_ids,
    final_labels,
    resolved_id,
    status_counts,
    write_consensus,
)
from pipelines.validation.national_sample import far_enough


def _s(values: dict[str, str]) -> pd.Series:
    return pd.Series(values, dtype="string")


def test_combine_statuses() -> None:
    a = _s({"N1": "1", "N2": "1", "N3": "0", "N4": "x", "N5": "1", "N6": "x", "N7": "0"})
    b = _s({"N1": "1", "N2": "0", "N3": "1", "N4": "0", "N5": "", "N6": "x", "N7": "1"})
    decision = _s({"N2": "0", "N7": "x"})
    out = combine(a, b, decision).set_index("sample_id")
    assert out.loc["N1", ["label", "status"]].tolist() == ["1", "agreed"]
    assert out.loc["N2", ["label", "status"]].tolist() == ["0", "resolved"]
    assert out.loc["N3", ["label", "status"]].tolist() == ["0", "disputed"]  # A until decided
    assert out.loc["N4", ["label", "status"]].tolist() == ["0", "single"]  # B's answer
    assert out.loc["N5", ["label", "status"]].tolist() == ["1", "single"]
    assert out.loc["N6", "status"] == "unusable"
    assert out.loc["N7", ["label", "status"]].tolist() == ["", "unusable"]  # pair gave up
    counts = status_counts(out.reset_index())
    assert counts == {"agreed": 1, "resolved": 1, "disputed": 1, "single": 2, "unusable": 2}


def test_disputed_ids_differ_or_half_unknown() -> None:
    a = _s({"N1": "1", "N2": "0", "N3": "x", "N4": "1", "N5": "x"})
    b = _s({"N1": "0", "N2": "0", "N3": "1", "N5": "x"})
    assert disputed_ids(a, b) == ["N1", "N3"]  # N4: B missing, N5: both unknown


def test_resolved_ids_are_unique_per_scheme() -> None:
    assert resolved_id("N0093") == "R0093"
    assert resolved_id("m01-2025-0062") == "R-m01-2025-0062"


def test_decision_on_half_unknown_sample() -> None:
    a = _s({"P1": "x", "P2": "x"})
    b = _s({"P1": "1", "P2": "0"})
    out = combine(a, b, _s({"P1": "0", "P2": "x"})).set_index("sample_id")
    assert out.loc["P1", ["label", "status"]].tolist() == ["0", "resolved"]
    assert out.loc["P2", ["label", "status"]].tolist() == ["", "unusable"]


def test_confidence_needs_two_interpreters_and_no_open_dispute() -> None:
    agree = {"n": 590, "agreement": 0.953}
    assert confidence(agree, {"disputed": 28}) == "medium"
    assert confidence(agree, {"disputed": 0}) == "high"
    assert confidence({"n": 0}, {"disputed": 0}) == "medium"
    assert confidence({"n": 590, "agreement": 0.85}, {"disputed": 0}) == "medium"


def _sheet(path: Path, labels: dict[str, str]) -> None:
    pd.DataFrame(
        {"sample_id": list(labels), "lon": 100.0, "lat": 48.0, "label": list(labels.values())}
    ).to_csv(path, index=False)


def test_resolve_set_round_trip(tmp_path: Path) -> None:
    root = tmp_path / "national_2025"
    (root / "chips").mkdir(parents=True)
    ids = ["N0001", "N0002", "N0003"]
    pd.DataFrame(
        {"sample_id": ids, "lon": [100.0, 101.0, 102.0], "lat": 48.0, "block_id": "1_1"}
    ).to_csv(root / "key.csv", index=False)
    _sheet(root / "interpreter_a.csv", {"N0001": "1", "N0002": "0", "N0003": "1"})
    _sheet(root / "interpreter_b.csv", {"N0001": "0", "N0002": "0", "N0003": "0"})
    ring = [[100, 48], [100.1, 48], [100.1, 48.1], [100, 48]]
    fc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"sample_id": i},
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            }
            for i in ids
        ],
    }
    (root / "footprints.geojson").write_text(json.dumps(fc), encoding="utf-8")
    (root / "chips" / "N0001_summer.png").write_bytes(b"png")
    public = {"N0001": {"chips": [{"kind": "summer", "file": "N0001_summer.png"}]}}
    (root / "public.json").write_text(json.dumps(public), encoding="utf-8")
    (root / "design.json").write_text(json.dumps({"year": 2025}), encoding="utf-8")

    out = build_resolve_set(root)
    dest = tmp_path / "national_2025_resolve"
    assert out["disputed"] == 2
    key = pd.read_csv(dest / "key.csv")
    assert key["sample_id"].tolist() == ["R0001", "R0003"]
    assert key["source_id"].tolist() == ["N0001", "N0003"]
    pub = json.loads((dest / "public.json").read_text(encoding="utf-8"))
    assert pub["R0001"]["info"] == {"a": "1", "b": "0"}
    assert pub["R0001"]["chips"] == [{"kind": "summer", "file": "R0001_summer.png"}]
    assert (dest / "chips" / "R0001_summer.png").exists()

    assert final_labels(root).set_index("sample_id").loc["N0001", "status"] == "disputed"
    _sheet(dest / "interpreter_a.csv", {"R0001": "0", "R0003": ""})
    labels = final_labels(root).set_index("sample_id")
    assert labels.loc["N0001", ["label", "status"]].tolist() == ["0", "resolved"]
    assert labels.loc["N0003", "status"] == "disputed"
    build_resolve_set(root)  # rebuilding keeps the decisions already typed
    assert pd.read_csv(dest / "interpreter_a.csv")["label"].iloc[0] == 0
    consensus = pd.read_csv(write_consensus(root), dtype=str)
    assert consensus[["sample_id", "label"]].values.tolist() == [["N0001", "0"]]


def test_far_enough_drops_points_near_reference() -> None:
    ref = np.array([[100.0, 48.0]])
    pts = np.array([[100.0, 48.005], [100.0, 48.02], [101.0, 48.0]])  # ~0.5 km, ~2 km, ~75 km
    assert far_enough(pts, ref, 1000).tolist() == [False, True, True]
    assert far_enough(pts, np.empty((0, 2)), 1000).all()


class _Spy:
    """RandomForestClassifier stand-in recording what each fold trained on."""

    seen: ClassVar[list[np.ndarray]] = []

    def __init__(self, **_: Any) -> None:
        pass

    def fit(self, x: np.ndarray, y: np.ndarray) -> _Spy:
        _Spy.seen.append(x[:, 0].copy())
        return self

    def predict_proba(self, x: np.ndarray) -> np.ndarray:
        return np.column_stack([np.zeros(len(x)), np.ones(len(x))])


def test_block_cv_never_trains_on_a_tested_block(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(m01_national, "RandomForestClassifier", _Spy)
    _Spy.seen = []
    groups = np.repeat(np.arange(5), 4)
    x = np.column_stack([np.arange(20.0), np.zeros(20)])
    y = np.tile([0, 1], 10)
    extra_groups = np.array([0, 1, 2, 3, 4, 9])
    extra_x = np.column_stack([100.0 + extra_groups, np.zeros(6)])  # id = 100 + block
    prob = m01_national.block_cv(x, y, groups, 1, extra=(extra_x, np.ones(6, int), extra_groups))
    assert prob.shape == (20,)
    assert len(_Spy.seen) == 5
    for trained in _Spy.seen:
        ref_blocks = set(groups[trained[trained < 100].astype(int)])
        extra_blocks = {int(v) - 100 for v in trained[trained >= 100]}
        tested = set(range(5)) - ref_blocks
        assert len(tested) == 1
        assert not extra_blocks & tested
        assert 9 in extra_blocks  # a block outside the reference sample is always used
