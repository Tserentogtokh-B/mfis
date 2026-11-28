"""Area-adjusted accuracy and area estimation (Olofsson et al., 2014; CLAUDE.md §7.8).

Notation (docs/methods.md 4): map classes ``i`` (strata), reference classes ``j``,
``W_i`` = mapped area share of class ``i``, ``n_ij`` = reference sample counts.

    p_ij = W_i * n_ij / n_i.                         (7.8a)
    A_j  = A_total * sum_i p_ij                      (7.8b)
    OA   = sum_j p_jj ; UA_i = p_ii / p_i. ; PA_j = p_jj / p_.j
    V(OA) = sum_i W_i^2 * U_i (1 - U_i) / (n_i. - 1),  U_i = n_ii / n_i.
    S(p_.j) = sqrt( sum_i W_i^2 * (n_ij/n_i.)(1 - n_ij/n_i.) / (n_i. - 1) )
    95 % CI of A_j = A_j ± 1.96 * A_total * S(p_.j)

Standard errors of user's and producer's accuracy (Olofsson et al. 2014, eq. 6-7; Card 1982),
with mapped-area proportions W_i in place of pixel counts (the scale cancels):
    V(U_i) = U_i (1 - U_i) / (n_i. - 1)
    V(P_j) = 1 / p_.j^2 * [ W_j^2 (1 - P_j)^2 U_j (1 - U_j) / (n_j. - 1)
                            + P_j^2 * sum_{i != j} W_i^2 (n_ij/n_i.)(1 - n_ij/n_i.) / (n_i. - 1) ]

Sample size for a target standard error of OA (eq. 7.8c):
    n ≈ ( sum_i W_i * S_i / S(O) )^2,  S_i = sqrt(U_i (1 - U_i))

Stratified estimation when the strata are not the classes of the evaluated map (Stehman 2014,
used to assess a second map, e.g. Hansen, with the module 01 sample): for any indicator y_u,
    Y = N * sum_h W_h ybar_h,   V(Ybar) = sum_h W_h^2 (1 - n_h/N_h) s2_yh / n_h
and ratios R = Y / X (user's, producer's accuracy) with the linearized variance
    V(R) = 1 / Xbar^2 * sum_h W_h^2 (1 - n_h/N_h) (s2_yh + R^2 s2_xh - 2 R s_xyh) / n_h.

Synthetic (model-assisted) estimate for a sub-area D of the mapped region: with the mapped
class areas A_i(D) and the sample's stratum rates f_ij = n_ij / n_i.,
    A_j(D) = sum_i A_i(D) f_ij,   V = sum_i A_i(D)^2 f_ij (1 - f_ij) / (n_i. - 1),
which equals eq. 7.8b when D is the whole region; for a sub-area it assumes the stratum error
rates of the region hold in D (the variance excludes that assumption's bias).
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
    se_users: list[float]
    se_producers: list[float]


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
    users = np.array([d / r if r else np.nan for d, r in zip(diag, p_row, strict=True)])
    producers = np.array([d / c if c else np.nan for d, c in zip(diag, p_col, strict=True)])
    se_users = np.sqrt(u_sample * (1 - u_sample) / (row - 1))
    k = n.shape[0]
    se_producers = np.full(k, np.nan)
    for j in range(k):
        if not p_col[j]:
            continue
        own = w[j] ** 2 * (1 - producers[j]) ** 2 * u_sample[j] * (1 - u_sample[j]) / (row[j] - 1)
        other = sum(
            w[i] ** 2 * frac[i, j] * (1 - frac[i, j]) / (row[i] - 1) for i in range(k) if i != j
        )
        se_producers[j] = np.sqrt((own + producers[j] ** 2 * other) / p_col[j] ** 2)
    return AreaEstimate(
        oa=float(diag.sum()),
        se_oa=se_oa,
        users=[float(v) for v in users],
        producers=[float(v) for v in producers],
        area=[float(a) for a in area],
        area_ci95=ci,
        se_area_share=[float(s) for s in se],
        se_users=[float(v) for v in se_users],
        se_producers=[float(v) for v in se_producers],
    )


def synthetic_area(class_area: np.ndarray, counts: np.ndarray, target: int) -> tuple[float, float]:
    """Area of reference class ``target`` in a sub-area and its SE (module doc, synthetic).

    Args:
        class_area: mapped area of each map class inside the sub-area (any unit).
        counts: ``n_ij`` reference counts of the region's sample (rows = map class).
        target: reference class index.
    """
    a = np.asarray(class_area, dtype=float)
    n = np.asarray(counts, dtype=float)
    row = n.sum(axis=1)
    f = n[:, target] / row
    var = float(np.sum(a**2 * f * (1 - f) / (row - 1)))
    return float(np.sum(a * f)), float(np.sqrt(var))


@dataclass(frozen=True, slots=True)
class StratifiedTotal:
    """A stratified estimate of a population mean (proportion) and its standard error."""

    mean: float
    se: float


def _strata(strata: np.ndarray, sizes: dict[int, float]) -> tuple[list[int], np.ndarray]:
    keys = sorted(sizes)
    total = float(sum(sizes.values()))
    return keys, np.array([sizes[h] / total for h in keys])


def stratified_mean(y: np.ndarray, strata: np.ndarray, sizes: dict[int, float]) -> StratifiedTotal:
    """Population mean of ``y`` under stratified random sampling (Stehman 2014, eq. 2-3)."""
    keys, w = _strata(strata, sizes)
    mean = 0.0
    var = 0.0
    for wh, h in zip(w, keys, strict=True):
        yh = np.asarray(y, dtype=float)[strata == h]
        nh = yh.size
        mean += wh * yh.mean()
        fpc = 1 - nh / sizes[h]
        var += wh**2 * fpc * yh.var(ddof=1) / nh
    return StratifiedTotal(float(mean), float(np.sqrt(var)))


def stratified_ratio(
    y: np.ndarray, x: np.ndarray, strata: np.ndarray, sizes: dict[int, float]
) -> StratifiedTotal:
    """Ratio of two stratified means, e.g. user's or producer's accuracy (Stehman 2014)."""
    keys, w = _strata(strata, sizes)
    y = np.asarray(y, dtype=float)
    x = np.asarray(x, dtype=float)
    ybar = sum(wh * y[strata == h].mean() for wh, h in zip(w, keys, strict=True))
    xbar = sum(wh * x[strata == h].mean() for wh, h in zip(w, keys, strict=True))
    r = ybar / xbar
    var = 0.0
    for wh, h in zip(w, keys, strict=True):
        yh, xh = y[strata == h], x[strata == h]
        nh = yh.size
        cov = np.cov(yh, xh, ddof=1)
        s2 = cov[0, 0] + r**2 * cov[1, 1] - 2 * r * cov[0, 1]
        var += wh**2 * (1 - nh / sizes[h]) * s2 / nh
    return StratifiedTotal(float(r), float(np.sqrt(var / xbar**2)))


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
