"""Day table of F1, the Asian-range breakout at the London open (F1_F3_F4_SPEC_DRAFT v0.2, D-106).

One row per London trading day (Monday..Friday London date), all instants UTC ms, LONDON LOCAL clock (DST included):
``a0`` London 00:00 (range start), ``a1`` London 07:00 (range end = entry window start), ``e1`` London 12:00 (entry
window end), ``exit_ms`` and ``rollover_ms`` exactly as in the F2 table of the same date (``f2_windows.make_day``:
20:45 UTC, or 15 minutes before an earlier scheduled close; 17:00 New York). Holidays: a ``HOLIDAY_CLOSURE`` record
with a positive-length overlap of ``[a0, exit_ms]`` removes the day; with a ``symbol`` a scheduled full closure (gold
on Good Friday) removes it too. The engines take every instant from this table.
"""

from __future__ import annotations

import csv
from collections.abc import Iterable
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple

from vektorix.backtest import f2_windows as w

RANGE_START_LOCAL = (0, 0)
RANGE_END_LOCAL = (7, 0)
ENTRY_END_LOCAL = (12, 0)
CSV_HEADER = ("day_key", "a0_ms", "a1_ms", "e1_ms", "exit_ms", "dst_offset_min", "rollover_ms")


class F1Day(NamedTuple):
    day_key: str
    a0_ms: int
    a1_ms: int
    e1_ms: int
    exit_ms: int
    dst_offset_min: int
    rollover_ms: int


def _london_ms(d: date, hm: tuple[int, int]) -> int:
    return w._utc_ms(datetime(d.year, d.month, d.day, *hm, tzinfo=w.LONDON))


def make_day(d: date, symbol: str | None = None) -> F1Day:
    base = w.make_day(d, symbol)
    return F1Day(d.isoformat(), _london_ms(d, RANGE_START_LOCAL), _london_ms(d, RANGE_END_LOCAL),
                 _london_ms(d, ENTRY_END_LOCAL), base.exit_ms, base.dst_offset_min, base.rollover_ms)


def build_days(months: Iterable[str], closures: Iterable[tuple[int, int]] = (), symbol: str | None = None) -> list[F1Day]:
    closed = list(closures)
    out = []
    for m in sorted(set(months)):
        for d in w.month_dates(m):
            if d.weekday() >= 5 or (symbol is not None and w.scheduled_full_closure(d, symbol)):
                continue
            row = make_day(d, symbol)
            if not any(start < row.exit_ms and end > row.a0_ms for start, end in closed):
                out.append(row)
    return out


def write_csv(days: Iterable[F1Day], path: Path) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(CSV_HEADER)
        for row in days:
            writer.writerow(row)


def read_csv(path: Path) -> list[F1Day]:
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = tuple(next(reader))
        if header != CSV_HEADER:
            raise ValueError(f"{path}: header {header} != {CSV_HEADER}")
        return [F1Day(r[0], *(int(x) for x in r[1:])) for r in reader]
