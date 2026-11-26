"""FIRMS window planning (no network)."""

from __future__ import annotations

from datetime import date

from pipelines.ingest.firms import WINDOW_DAYS, plan, windows


def test_windows_cover_range_without_gaps() -> None:
    wins = windows(date(2024, 1, 1), date(2024, 1, 12))
    assert wins == [(date(2024, 1, 1), 5), (date(2024, 1, 6), 5), (date(2024, 1, 11), 2)]
    assert all(1 <= n <= WINDOW_DAYS <= 5 for _, n in wins)


def test_plan_prefers_archive_and_continues_with_nrt() -> None:
    avail = {
        "VIIRS_SNPP_SP": (date(2012, 1, 20), date(2026, 8, 31)),
        "VIIRS_NOAA20_SP": (date(2018, 4, 1), date(2026, 8, 31)),
        "VIIRS_NOAA20_NRT": (date(2026, 9, 1), date(2026, 11, 26)),
        "VIIRS_NOAA21_SP": (date(2023, 3, 1), date(2026, 8, 31)),
        "VIIRS_NOAA21_NRT": (date(2024, 1, 17), date(2026, 11, 26)),
    }
    spans = plan(avail, date(2012, 1, 20), date(2026, 11, 26))
    nrt21 = next(s for s in spans if s[0] == "VIIRS_NOAA21_NRT")
    assert nrt21[1] == date(2026, 9, 1)  # NRT starts after the SP archive ends
    assert ("VIIRS_SNPP_SP", date(2012, 1, 20), date(2026, 8, 31)) in spans
