from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np

from vektorix.backtest import f10_signals as f10


def day_no(d: date) -> int:
    return (d - date(1970, 1, 1)).days


def test_reads_only_the_window_and_skips_blank_days(tmp_path: Path) -> None:
    (tmp_path / "real_yield_2020.csv").write_text(
        'Date,"5 YR","10 YR"\n01/03/2020,0.0,0.10\n01/02/2020,0.0,\n01/01/2020,0.0,0.30\n'
    )
    assert f10.read_real_yield(tmp_path, date(2020, 1, 2), date(2020, 1, 31)) == {
        date(2020, 1, 3): 0.10
    }


def test_weekly_change_uses_last_value_of_each_iso_week_across_new_year() -> None:
    s = {
        date(2019, 12, 26): 0.10,
        date(2019, 12, 27): 0.12,
        date(2019, 12, 30): 0.50,
        date(2020, 1, 2): 0.12,
        date(2020, 1, 10): 0.05,
    }
    assert f10.changes(s, weekly=True) == [(date(2020, 1, 2), 0.0), (date(2020, 1, 10), -0.07)]
    assert len(f10.changes(s, weekly=False)) == 4


def test_entry_is_after_the_value_day_and_skips_closed_days() -> None:
    days = np.array(
        [day_no(date(2020, 1, d)) for d in (9, 10, 14, 15)]
    )  # Monday the 13th is closed
    assert f10.entry_day(date(2020, 1, 10), True, days) == 2
    assert f10.entry_day(date(2020, 1, 9), True, days) == 2
    assert f10.entry_day(date(2020, 1, 9), False, days) == 1
    assert f10.entry_day(date(2020, 1, 15), False, days) is None


def test_flips_ignore_unchanged_weeks() -> None:
    assert f10.flips([0, 1, 1, 0, 1, -1, 0, -1, 1]) == [1, 5, 8]


def test_atr_uses_only_earlier_days() -> None:
    h, lo, c = (
        np.array([2.0, 3, 4, 5, 6]),
        np.array([1.0, 2, 3, 4, 5]),
        np.array([1.5, 2.5, 3.5, 4.5, 5.5]),
    )
    a = f10.atr(h, lo, c, 2)
    h[4] = 100.0
    assert np.isnan(a[:3]).all() and a[4] == f10.atr(h, lo, c, 2)[4] == 1.5
