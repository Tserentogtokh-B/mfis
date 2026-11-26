"""Module 02 helpers without Earth Engine: change types vs Hansen, dNBR severity classes."""

from __future__ import annotations

import numpy as np

from pipelines.layers.m02_layers import change_type, severity_classes

BOUNDS = {
    "unburned": -np.inf,
    "low": 0.10,
    "moderate_low": 0.27,
    "moderate_high": 0.44,
    "high": 0.66,
}


def test_change_type_against_hansen() -> None:
    yod = np.array([0, 0, 2008, 2008, 2012, 2015], dtype=np.int16)
    loss = np.array([0, 8, 9, 0, 8, 255], dtype=np.uint8)  # 255 = outside / nodata
    # none, Hansen only, agree (+-1), LT only, years differ, LT only (Hansen nodata)
    assert change_type(yod, loss, tolerance=1).tolist() == [0, 1, 2, 4, 3, 4]


def test_severity_class_bounds_are_lower_inclusive() -> None:
    dnbr = np.array([-0.2, 0.0999, 0.10, 0.27, 0.4399, 0.44, 0.66, 1.2])
    assert severity_classes(dnbr, BOUNDS).tolist() == [0, 0, 1, 2, 2, 3, 4, 4]
