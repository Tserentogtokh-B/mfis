"""FIRMS window planning (no network)."""

from __future__ import annotations

from datetime import date

import pytest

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


def test_quota_guard_pauses_until_budget_frees(monkeypatch: pytest.MonkeyPatch) -> None:
    from pipelines.ingest import firms

    readings = iter([(4000, 5000), (3600, 5000), (1200, 5000)])
    sleeps: list[float] = []
    guard = firms.QuotaGuard("k", fraction=0.7, check_every=1)
    monkeypatch.setattr(guard, "usage", lambda: next(readings))
    monkeypatch.setattr("pipelines.ingest.firms.time.sleep", sleeps.append)
    guard.wait_for_budget()
    assert sleeps == [60, 60]  # two pauses above 70 %, then proceed


def test_quota_guard_checks_only_every_n_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    from pipelines.ingest import firms

    calls: list[int] = []

    def usage() -> tuple[int, int]:
        calls.append(1)
        return 0, 5000

    guard = firms.QuotaGuard("k", fraction=0.7, check_every=3)
    monkeypatch.setattr(guard, "usage", usage)
    for _ in range(6):
        guard.wait_for_budget()
    assert len(calls) == 2
