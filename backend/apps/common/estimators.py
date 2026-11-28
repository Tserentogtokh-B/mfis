"""Sample-based area estimators used by the API (mirror of pipelines/validation/area_estimation).

The backend image ships neither the pipelines package nor numpy, so the one estimator the
summary needs is repeated here in plain Python; its tests use the Olofsson et al. (2014)
worked example, like the pipelines tests.
"""

from __future__ import annotations

import math
from collections.abc import Sequence


def synthetic_area(
    class_area: Sequence[float], counts: Sequence[Sequence[float]], target: int
) -> tuple[float, float]:
    """Synthetic estimate of reference class ``target`` in a sub-area, and its SE.

    A(D) = sum_i A_i(D) f_i,  V = sum_i A_i(D)^2 f_i (1 - f_i) / (n_i. - 1),
    with f_i = n_i,target / n_i. the stratum rates of the region's reference sample. Equals the
    Olofsson et al. (2014) estimate (eq. 7.8b and its variance) when D is the whole region.
    """
    value = 0.0
    var = 0.0
    for a, row in zip(class_area, counts, strict=True):
        n_i = float(sum(row))
        f = float(row[target]) / n_i
        value += float(a) * f
        var += float(a) ** 2 * f * (1 - f) / (n_i - 1)
    return value, math.sqrt(var)
