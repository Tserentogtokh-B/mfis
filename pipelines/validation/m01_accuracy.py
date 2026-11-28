"""Module 01 map accuracy and forest area from the interpreted reference sample (§7.8, §8).

Inputs in ``data/reference/m01/reference_<year>/`` (``reference_sample.py``):

* ``key.csv`` (map class per sample) and ``design.json`` (strata weights, pixel area);
* ``interpreter_a.csv`` / ``interpreter_b.csv`` — independent labels: ``1`` forest, ``0``
  non-forest, ``x`` not interpretable (e.g. no clear imagery);
* optional ``consensus.csv`` (``sample_id,label,reason``) resolving A/B disagreements.

Only when every usable sample has an agreed or resolved label are OA / UA / PA and the
area-adjusted forest area with 95 % CI computed (Olofsson et al. 2014). Otherwise the report
says how many samples are pending; no numbers are produced from partial labels.

Single-interpreter mode (``m01_mapping.reference.interpreters: 1``): interpreter A's answers
are the reference (no agreement statistic exists), the report states the deviation from §8
and the confidence badge is capped at ``single_interpreter_max_confidence``.

Usage::

    python -m pipelines.validation.m01_accuracy
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import cohen_kappa_score

from pipelines.common.config import load_config, reference_dir
from pipelines.validation.area_estimation import estimate

log = logging.getLogger("m01_accuracy")

VALID_LABELS = {"0", "1"}
UNUSABLE = "x"


def _labels(path: Path) -> pd.Series:
    df = pd.read_csv(path, dtype={"label": "string"})
    return df.set_index("sample_id")["label"].str.strip().str.lower()


def compile_labels(
    key: pd.DataFrame, a: pd.Series, b: pd.Series, consensus: pd.Series | None
) -> pd.DataFrame:
    """Final reference label per sample and its status.

    Status: ``agreed`` | ``resolved`` | ``disagree`` | ``pending`` | ``unusable``.
    """
    out = key.set_index("sample_id")[["map_class"]].copy()
    out["a"] = a.reindex(out.index)
    out["b"] = b.reindex(out.index)
    out["label"] = pd.NA
    out["status"] = "pending"
    both = out["a"].isin(VALID_LABELS) & out["b"].isin(VALID_LABELS)
    agreed = both & (out["a"] == out["b"])
    out.loc[agreed, "label"] = out.loc[agreed, "a"]
    out.loc[agreed, "status"] = "agreed"
    out.loc[both & ~agreed, "status"] = "disagree"
    unusable = (out["a"] == UNUSABLE) & (out["b"] == UNUSABLE)
    out.loc[unusable, "status"] = "unusable"
    if consensus is not None:
        resolved = consensus.reindex(out.index)
        fix = resolved.isin(VALID_LABELS | {UNUSABLE}) & out["status"].isin(["disagree", "pending"])
        out.loc[fix, "label"] = resolved[fix].where(resolved[fix] != UNUSABLE, pd.NA)
        out.loc[fix, "status"] = np.where(resolved[fix] == UNUSABLE, "unusable", "resolved")
    return out.reset_index()


def confidence_level(oa: float | None, target: float, margin: float) -> str:
    """UI confidence badge from the area-adjusted OA (§8, §9.1); no reference -> ``low``."""
    if oa is None:
        return "low"
    if oa >= target:
        return "high"
    if oa >= target - margin:
        return "medium"
    return "low"


LEVELS = ("low", "medium", "high")


def cap_confidence(level: str, cap: str) -> str:
    """The lower of ``level`` and ``cap`` on the low < medium < high scale."""
    return LEVELS[min(LEVELS.index(level), LEVELS.index(cap))]


def accuracy_report(labels: pd.DataFrame, design: dict[str, Any]) -> dict[str, Any]:
    """Olofsson estimates from compiled labels (rows = map class, columns = reference)."""
    cfg = load_config()["m01_mapping"]
    counts_by_status = labels["status"].value_counts().to_dict()
    both = labels[labels["a"].isin(VALID_LABELS) & labels["b"].isin(VALID_LABELS)]
    inter = {
        "n_double_labelled": len(both),
        "agreement": round(float(np.mean(both["a"] == both["b"])), 4) if len(both) else None,
        "kappa_reference_only": (
            round(float(cohen_kappa_score(both["a"], both["b"])), 4) if len(both) > 1 else None
        ),
    }
    report: dict[str, Any] = {
        "year": design["year"],
        "status_counts": {str(k): int(v) for k, v in counts_by_status.items()},
        "interpreters": inter,
    }
    open_n = int(counts_by_status.get("pending", 0) + counts_by_status.get("disagree", 0))
    if open_n:
        report["complete"] = False
        report["confidence"] = confidence_level(
            None, float(cfg["target_oa"]), float(cfg["medium_confidence_margin"])
        )
        return report
    final = labels[labels["status"].isin(["agreed", "resolved"])]
    k = len(design["classes"])
    n = np.zeros((k, k), dtype=int)
    for m, r in zip(final["map_class"].astype(int), final["label"].astype(int), strict=True):
        n[m, r] += 1
    weights = np.asarray(design["weights"], dtype=float)
    total_ha = float(np.sum(design["mapped_pixels"])) * float(design["pixel_ha"])
    est = estimate(n, weights / weights.sum(), total_ha)
    forest = design["classes"].index("forest")
    ua, pa = est.users[forest], est.producers[forest]
    report.update(
        {
            "complete": True,
            "n_used": int(n.sum()),
            "confusion_rows_map_cols_reference": n.tolist(),
            "oa": round(est.oa, 4),
            "oa_ci95": [round(est.oa - 1.96 * est.se_oa, 4), round(est.oa + 1.96 * est.se_oa, 4)],
            "users": [round(v, 4) for v in est.users],
            "producers": [round(v, 4) for v in est.producers],
            "f1_forest": round(2 * ua * pa / (ua + pa), 4) if ua + pa else None,
            "forest_area_ha": round(est.area[forest], 1),
            "forest_area_ci95_ha": [round(v, 1) for v in est.area_ci95[forest]],
            "total_mapped_ha": round(total_ha, 1),
            "confidence": confidence_level(
                est.oa, float(cfg["target_oa"]), float(cfg["medium_confidence_margin"])
            ),
        }
    )
    return report


def main() -> None:
    """Compile labels and write ``accuracy.json`` next to the sample."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    year = int(load_config()["m01_mapping"]["feature_year"])
    root = reference_dir() / "m01" / f"reference_{year}"
    design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    key = pd.read_csv(root / "key.csv")
    consensus_path = root / "consensus.csv"
    consensus = _labels(consensus_path) if consensus_path.exists() else None
    rcfg = load_config()["m01_mapping"]["reference"]
    single = int(rcfg.get("interpreters", 2)) == 1
    a = _labels(root / "interpreter_a.csv")
    b = a if single else _labels(root / "interpreter_b.csv")
    labels = compile_labels(key, a, b, consensus)
    labels.to_csv(root / "compiled_labels.csv", index=False)
    disagreements = labels[labels["status"] == "disagree"]
    if len(disagreements):
        disagreements.to_csv(root / "to_discuss.csv", index=False)
    report = accuracy_report(labels, design)
    if single:
        report["interpreters"] = {
            "n_interpreters": 1,
            "n_labelled": int(a.isin(VALID_LABELS | {UNUSABLE}).sum()),
            "agreement": None,
            "kappa_reference_only": None,
            "deviation": "single interpreter; §8 asks for two independent interpreters",
        }
        cap = str(rcfg.get("single_interpreter_max_confidence", "medium"))
        report["confidence"] = cap_confidence(str(report["confidence"]), cap)
    report["compiled_at"] = datetime.now(UTC).date().isoformat()
    (root / "accuracy.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
