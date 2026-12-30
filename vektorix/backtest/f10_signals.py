"""F10 gold macro: entry COUNTS only (prereg-v4 stage 1). No return, P/L or win/loss is computed anywhere in this module.

The register's source (Chicago Fed Letter 464, 2021) is a set of same-period regressions, it has no trading rule. The rules counted
here are the sketch of HYPOTHESIS_CARDS_V4 F10: the sign of the change of the 10-year TIPS yield gives the direction (yield down =
long gold), optionally only when the dollar moved the same way as the yield, optionally only for changes of 10 bp or more.
"""

from __future__ import annotations

import csv
import itertools
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
from numpy.typing import NDArray


def read_real_yield(folder: Path, first: date, last: date) -> dict[date, float]:
    """10-year par real yield, percent, of the days ``first .. last`` (U.S. Treasury yearly files)."""
    out: dict[date, float] = {}
    for f in sorted(folder.glob("real_yield_*.csv")):
        with f.open(newline="") as fh:
            for row in csv.DictReader(fh):
                d = datetime.strptime(row["Date"], "%m/%d/%Y").date()
                if first <= d <= last and row["10 YR"].strip():
                    out[d] = float(row["10 YR"])
    return out


def changes(series: dict[date, float], weekly: bool) -> list[tuple[date, float]]:
    """``(day of the new value, change)``; weekly: between the last values of consecutive ISO weeks. Rounded to 0.01 bp so that an
    unchanged yield is exactly 0."""
    days = sorted(series)
    if weekly:
        days = sorted({d.isocalendar()[:2]: d for d in days}.values())
    return [(b, round(series[b] - series[a], 4)) for a, b in itertools.pairwise(days)]


def entry_day(value_day: date, weekly: bool, trading_days: NDArray[np.int64]) -> int | None:
    """Index of the server day of the entry: the first trading day of the next week (weekly) or after ``value_day`` (daily).
    ``trading_days``: sorted day numbers since 1970-01-01. The value of a day is never used on that day."""
    d = value_day + timedelta(days=7 - value_day.weekday() if weekly else 1)
    i = int(np.searchsorted(trading_days, (d - date(1970, 1, 1)).days))
    return i if i < len(trading_days) else None


def flips(sides: list[int]) -> list[int]:
    """Indexes where a held position is opened or reversed; 0 keeps the position."""
    out, held = [], 0
    for i, s in enumerate(sides):
        if s and s != held:
            out.append(i)
            held = s
    return out


def atr(
    high: NDArray[np.float64], low: NDArray[np.float64], close: NDArray[np.float64], n: int
) -> NDArray[np.float64]:
    """Mean true range of the ``n`` days BEFORE each day (nan while there are not enough days)."""
    prev = np.r_[np.nan, close[:-1]]
    tr = np.maximum(high, prev) - np.minimum(low, prev)
    out = np.full(len(tr), np.nan)
    for i in range(n + 1, len(tr)):
        out[i] = tr[i - n : i].mean()
    return out
