"""Scheduler helpers: FWI due rule, newest acquisition, CSV table."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime

import numpy as np

from pipelines.live.run import fwi_due, newest, table

ROW = {
    "source": "VIIRS_NOAA20_NRT",
    "acq_date": "2026-11-28",
    "acq_time": "512",
    "latitude": "48.1",
    "longitude": "110.2",
    "confidence": "n",
    "frp": "3.1",
    "daynight": "D",
}


def test_fwi_due_once_per_day_after_hour() -> None:
    now = datetime(2026, 11, 28, 7, 0, tzinfo=UTC)
    assert fwi_due(now, None, 6)
    assert not fwi_due(now.replace(hour=5), None, 6)
    assert not fwi_due(now, "2026-11-28T06:10:00+00:00", 6)
    assert fwi_due(now, "2026-11-27T06:10:00+00:00", 6)


def test_newest_and_table() -> None:
    later = {**ROW, "acq_time": "1830"}
    assert newest([ROW, later]) == {"VIIRS_NOAA20_NRT": "2026-11-28T18:30:00+00:00"}
    rows = list(
        csv.DictReader(
            io.StringIO(
                table(
                    [ROW],
                    {
                        "in_forest": np.array([1]),
                        "alert_class": np.array(["forest"]),
                        "static_reason": np.array([""]),
                        "event_key": np.array(["k"]),
                        "event_pixels": np.array([1]),
                    },
                )
            )
        )
    )
    assert rows[0]["acq_time"] == "0512"
    assert rows[0]["in_forest"] == "1"
