"""National forest area and WorldCover accuracy from the national reference sample.

Stratified estimators (Stehman 2014; Olofsson et al. 2014) on the design of
``national_sample.py``: strata h with N_h cells and n_h interpreted points.

* forest area  A = cell_ha * sum_h N_h p_h,   V = cell_ha^2 * sum_h N_h^2 p_h (1 - p_h) / (n_h - 1)
* WorldCover (forest = stratum 1): OA = sum_h W_h a_h, UA = p_1, PA = N_1 p_1 / sum_h N_h p_h
  (ratio estimator, Stehman 2014 eq. 28 with the delta-method variance).

``x`` (not interpretable) answers are left out. The reference is the final label of
``national_labels.final_labels`` (A/B agreement, the pair's joint decision where they
differed, interpreter A for a dispute not decided yet); the agreement of A and B is reported.
Confidence is «Өндөр» (``high``) only with two interpreters, no open dispute and agreement
>= ``HIGH_AGREEMENT``; otherwise ``medium``.

Usage::

    python -m pipelines.validation.national_accuracy
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd

from pipelines.validation.national_labels import final_labels, status_counts
from pipelines.validation.national_sample import STRATA, out_dir

Z95 = 1.96
HIGH_AGREEMENT = 0.9  # raw A/B agreement needed for «Өндөр» (kappa reported, not used; §8)


def confidence(agree: dict[str, Any], statuses: dict[str, int]) -> str:
    """``high`` with two interpreters, no open dispute and enough agreement, else ``medium``."""
    ok = agree.get("n", 0) > 0 and float(agree.get("agreement", 0.0)) >= HIGH_AGREEMENT
    return "high" if ok and statuses.get("disputed", 0) == 0 else "medium"


def _ci(value: float, se: float) -> list[float]:
    return [round(value - Z95 * se, 4), round(value + Z95 * se, 4)]


def estimate(
    strata: np.ndarray, ref: np.ndarray, cells: np.ndarray, cell_ha: float
) -> dict[str, Any]:
    """Forest area and WorldCover accuracy (``strata`` 1-4, ``ref`` 1 forest / 0 not)."""
    k = len(cells)
    n = np.array([np.sum(strata == h) for h in range(1, k + 1)], dtype=float)
    p = np.array([ref[strata == h].mean() if n[h - 1] else 0.0 for h in range(1, k + 1)])
    var_p = np.where(n > 1, p * (1 - p) / np.maximum(n - 1, 1), 0.0)
    w = cells / cells.sum()
    area = float(np.sum(cells * p) * cell_ha)
    se_area = float(np.sqrt(np.sum(cells**2 * var_p)) * cell_ha)
    agree = np.array([p[0], *(1 - p[1:])])  # map forest only in stratum 1
    oa = float(np.sum(w * agree))
    se_oa = float(np.sqrt(np.sum(w**2 * var_p)))
    ua, se_ua = float(p[0]), float(np.sqrt(var_p[0]))
    total = float(np.sum(cells * p))
    pa = float(cells[0] * p[0] / total) if total else float("nan")
    # Delta method for the ratio PA = Y / X, Y = N_1 p_1, X = sum_h N_h p_h.
    dy = cells[0] * (1 - pa)
    var_x_other = np.sum((cells[1:] * pa) ** 2 * var_p[1:])
    se_pa = float(np.sqrt(dy**2 * var_p[0] + var_x_other) / total) if total else float("nan")
    return {
        "n_used": int(n.sum()),
        "n_per_stratum": dict(zip(STRATA, n.astype(int).tolist(), strict=True)),
        "forest_share_per_stratum": dict(zip(STRATA, np.round(p, 4).tolist(), strict=True)),
        "forest_area_ha": round(area),
        "forest_area_ci95_ha": [round(area - Z95 * se_area), round(area + Z95 * se_area)],
        "worldcover": {
            "oa": round(oa, 4),
            "oa_ci95": _ci(oa, se_oa),
            "users_forest": round(ua, 4),
            "users_forest_ci95": _ci(ua, se_ua),
            "producers_forest": round(pa, 4),
            "producers_forest_ci95": _ci(pa, se_pa),
            "forest_area_ha": round(float(cells[0]) * cell_ha),
        },
    }


def agreement(a: pd.Series, b: pd.Series) -> dict[str, Any]:
    """Raw agreement and Cohen's kappa of two interpreters on points both answered 0/1."""
    both = a.isin(["0", "1"]) & b.isin(["0", "1"])
    x, y = a[both].astype(int).to_numpy(), b[both].astype(int).to_numpy()
    if not len(x):
        return {"n": 0}
    po = float(np.mean(x == y))
    pe = float(np.mean(x) * np.mean(y) + (1 - np.mean(x)) * (1 - np.mean(y)))
    return {
        "n": len(x),
        "agreement": round(po, 4),
        "kappa": round((po - pe) / (1 - pe), 4) if pe < 1 else None,
    }


def main() -> None:
    """Compile the national estimate and write ``accuracy.json`` next to the sample."""
    root = out_dir()
    design = json.loads((root / "design.json").read_text(encoding="utf-8"))
    key = pd.read_csv(root / "key.csv", dtype={"sample_id": str})
    labels = final_labels(root)
    df = key.merge(labels, on="sample_id")
    used = df[df["label"].isin(["0", "1"])]
    report = estimate(
        used["stratum"].to_numpy(),
        used["label"].astype(int).to_numpy(),
        np.array(design["stratum_cells"], dtype=float),
        float(design["cell_ha"]),
    )
    agree = agreement(labels.set_index("sample_id")["a"], labels.set_index("sample_id")["b"])
    statuses = status_counts(labels)
    report |= {
        "not_interpretable": statuses["unusable"],
        "label_status": statuses,
        "interpreter_agreement": agree,
        "confidence": confidence(agree, statuses),
        "estimator": "Stehman (2014) stratified; strata = WorldCover 2021 share classes",
        "reference": (
            "final label: A/B agreement, joint decision on disputes, else A "
            "(visual, Esri World Imagery + Sentinel-2 2025 chips)"
        ),
    }
    (root / "accuracy.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
