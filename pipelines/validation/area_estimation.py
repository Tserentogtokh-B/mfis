"""Area-adjusted accuracy and area estimation (Olofsson et al., 2014; CLAUDE.md §7.8).

Notation (docs/methods.md 4): map classes ``i`` (strata), reference classes ``j``,
``W_i`` = mapped area share of class ``i``, ``n_ij`` = reference sample counts.

    p_ij = W_i * n_ij / n_i.                         (7.8a)
    A_j  = A_total * sum_i p_ij                      (7.8b)
    OA   = sum_j p_jj ; UA_i = p_ii / p_i. ; PA_j = p_jj / p_.j
    V(OA) = sum_i W_i^2 * U_i (1 - U_i) / (n_i. - 1),  U_i = n_ii / n_i.
    S(p_.j) = sqrt( sum_i W_i^2 * (n_ij/n_i.)(1 - n_ij/n_i.) / (n_i. - 1) )
    95 % CI of A_j = A_j ± 1.96 * A_total * S(p_.j)

Sample size for a target standard error of OA (eq. 7.8c):
    n ≈ ( sum_i W_i * S_i / S(O) )^2,  S_i = sqrt(U_i (1 - U_i))
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

Z95 = 1.96


@dataclass(frozen=True, slots=True)
class AreaEstimate:
    """Olofsson estimates for all classes."""

    oa: float
    se_oa: float
    users: list[float]
    producers: list[float]
    area: list[float]
    area_ci95: list[tuple[float, float]]
    se_area_share: list[float]


def estimate(counts: np.ndarray, weights: np.ndarray, total_area: float) -> AreaEstimate:
    """Area-adjusted estimates from a ``k x k`` reference count matrix (rows = map class).

    Args:
        counts: ``n_ij`` with rows = map class (stratum), columns = reference class.
        weights: ``W_i`` mapped area proportions (sum to 1).
        total_area: total mapped area (any unit; returned areas use the same unit).
    """
    n = np.asarray(counts, dtype=float)
    w = np.asarray(weights, dtype=float)
    if n.ndim != 2 or n.shape[0] != n.shape[1] or n.shape[0] != w.size:
        msg = "counts must be k x k and weights length k"
        raise ValueError(msg)
    if not np.isclose(w.sum(), 1.0):
        msg = "weights must sum to 1"
        raise ValueError(msg)
    row = n.sum(axis=1)
    if np.any(row < 2):
        msg = "each map class needs at least 2 reference samples"
        raise ValueError(msg)
    frac = n / row[:, None]  # n_ij / n_i.
    p = w[:, None] * frac  # (7.8a)
    p_col = p.sum(axis=0)
    p_row = p.sum(axis=1)
    diag = np.diag(p)
    var = (w[:, None] ** 2 * frac * (1 - frac) / (row[:, None] - 1)).sum(axis=0)
    se = np.sqrt(var)
    area = total_area * p_col  # (7.8b)
    ci = [
        (float(a - Z95 * total_area * s), float(a + Z95 * total_area * s))
        for a, s in zip(area, se, strict=True)
    ]
    u_sample = np.diag(frac)
    se_oa = float(np.sqrt(np.sum(w**2 * u_sample * (1 - u_sample) / (row - 1))))
    return AreaEstimate(
        oa=float(diag.sum()),
        se_oa=se_oa,
        users=[float(d / r) if r else float("nan") for d, r in zip(diag, p_row, strict=True)],
        producers=[float(d / c) if c else float("nan") for d, c in zip(diag, p_col, strict=True)],
        area=[float(a) for a in area],
        area_ci95=ci,
        se_area_share=[float(s) for s in se],
    )


def sample_size(weights: np.ndarray, expected_users: np.ndarray, target_se_oa: float) -> int:
    """Total reference sample size for a target SE of overall accuracy (eq. 7.8c)."""
    w = np.asarray(weights, dtype=float)
    u = np.asarray(expected_users, dtype=float)
    s = np.sqrt(u * (1 - u))
    return int(np.ceil((float((w * s).sum()) / target_se_oa) ** 2))


def allocate(total: int, weights: np.ndarray, min_per_class: int) -> list[int]:
    """Proportional allocation with a minimum per stratum (Olofsson et al. recommendation)."""
    w = np.asarray(weights, dtype=float)
    alloc = np.maximum(np.round(w * total).astype(int), min_per_class)
    return [int(a) for a in alloc]
