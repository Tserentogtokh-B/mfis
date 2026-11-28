"""Olofsson et al. (2014) estimator against the paper's worked example (Table 8 / Section 5)."""

from __future__ import annotations

import numpy as np
import pytest

from pipelines.validation.area_estimation import allocate, estimate, sample_size

# Olofsson et al. 2014, Remote Sensing of Environment 148: 42-57, numerical example:
# map classes: deforestation, forest gain, stable forest, stable non-forest.
COUNTS = np.array(
    [
        [66, 0, 5, 4],
        [0, 55, 8, 12],
        [1, 0, 153, 11],
        [2, 1, 9, 313],
    ]
)
MAPPED_PIXELS = np.array([200_000, 150_000, 3_200_000, 6_450_000])
PIXEL_HA = 0.09  # 30 m pixels


def test_matches_published_example() -> None:
    w = MAPPED_PIXELS / MAPPED_PIXELS.sum()
    total_ha = MAPPED_PIXELS.sum() * PIXEL_HA
    est = estimate(COUNTS, w, total_ha)
    # Published: deforestation area 21,158 ha ± 6,158 ha (95 %), OA 0.95, UA_def 0.88, PA_def 0.75
    assert est.area[0] == pytest.approx(21_158, rel=0.005)
    half_width = (est.area_ci95[0][1] - est.area_ci95[0][0]) / 2
    assert half_width == pytest.approx(6_158, rel=0.01)
    assert est.oa == pytest.approx(0.95, abs=0.005)
    assert est.users[0] == pytest.approx(0.88, abs=0.005)
    assert est.producers[0] == pytest.approx(0.75, abs=0.01)
    assert sum(est.area) == pytest.approx(total_ha)
    u = np.diag(COUNTS) / COUNTS.sum(axis=1)
    expected_se = np.sqrt(np.sum(w**2 * u * (1 - u) / (COUNTS.sum(axis=1) - 1)))
    assert est.se_oa == pytest.approx(expected_se)


def test_input_validation() -> None:
    with pytest.raises(ValueError, match="sum to 1"):
        estimate(np.eye(2) * 5, np.array([0.5, 0.6]), 100)
    with pytest.raises(ValueError, match="at least 2"):
        estimate(np.array([[1, 0], [0, 5]]), np.array([0.5, 0.5]), 100)


def test_sample_size_and_allocation() -> None:
    w = np.array([0.3, 0.7])
    n = sample_size(w, np.array([0.8, 0.95]), target_se_oa=0.01)
    assert n == int(np.ceil(((0.3 * 0.4 + 0.7 * np.sqrt(0.95 * 0.05)) / 0.01) ** 2))
    assert allocate(n, w, min_per_class=100) == [max(round(0.3 * n), 100), max(round(0.7 * n), 100)]


def test_ua_pa_standard_errors_match_published_example() -> None:
    # Olofsson et al. 2014 report UA_def 0.88 ± 0.07 and PA_def 0.75 ± 0.21 (95 % CI).
    w = MAPPED_PIXELS / MAPPED_PIXELS.sum()
    est = estimate(COUNTS, w, MAPPED_PIXELS.sum() * PIXEL_HA)
    assert 1.96 * est.se_users[0] == pytest.approx(0.07, abs=0.006)
    assert 1.96 * est.se_producers[0] == pytest.approx(0.21, abs=0.012)


def test_standard_errors_agree_with_simulation() -> None:
    """Analytical SEs vs the spread of estimates over repeated stratified samples."""
    rng = np.random.default_rng(7)
    # Population: two map strata with known reference composition.
    sizes = np.array([60_000, 40_000])
    p_forest = np.array([0.12, 0.88])  # P(reference forest | map stratum)
    pops = [rng.random(s) < p for s, p in zip(sizes, p_forest, strict=True)]
    w = sizes / sizes.sum()
    n_h = np.array([150, 120])
    areas, pas, uas, se_area, se_pa, se_ua = [], [], [], [], [], []
    for _ in range(1500):
        counts = np.zeros((2, 2), dtype=int)
        for h in range(2):
            draw = rng.choice(pops[h], n_h[h], replace=False)
            counts[h, 1] = int(draw.sum())
            counts[h, 0] = n_h[h] - counts[h, 1]
        est = estimate(counts, w, float(sizes.sum()))
        areas.append(est.area[1])
        pas.append(est.producers[1])
        uas.append(est.users[1])
        se_area.append((est.area_ci95[1][1] - est.area[1]) / 1.96)
        se_pa.append(est.se_producers[1])
        se_ua.append(est.se_users[1])
    assert np.mean(se_area) == pytest.approx(np.std(areas), rel=0.1)
    assert np.mean(se_pa) == pytest.approx(np.std(pas), rel=0.1)
    assert np.mean(se_ua) == pytest.approx(np.std(uas), rel=0.1)


def test_synthetic_area_reduces_to_olofsson_on_the_whole_region() -> None:
    from pipelines.validation.area_estimation import synthetic_area

    w = MAPPED_PIXELS / MAPPED_PIXELS.sum()
    total = MAPPED_PIXELS.sum() * PIXEL_HA
    est = estimate(COUNTS, w, total)
    area, se = synthetic_area(MAPPED_PIXELS * PIXEL_HA, COUNTS, 0)
    assert area == pytest.approx(est.area[0])
    assert se == pytest.approx(total * est.se_area_share[0])


def test_stratified_estimators_single_stratum_and_ratio() -> None:
    from pipelines.validation.area_estimation import stratified_mean, stratified_ratio

    y = np.array([1, 0, 1, 1, 0, 1, 0, 1], dtype=float)
    strata = np.zeros(y.size, dtype=int)
    m = stratified_mean(y, strata, {0: 1e9})
    assert m.mean == pytest.approx(y.mean())
    assert m.se == pytest.approx(y.std(ddof=1) / np.sqrt(y.size), rel=1e-6)
    x = np.ones(y.size)
    r = stratified_ratio(y, x, strata, {0: 1e9})
    assert r.mean == pytest.approx(y.mean())
    assert r.se == pytest.approx(m.se, rel=1e-6)
