"""Day table of the F2 intraday-momentum family (F2_SPEC_DRAFT section 1 and 2, F2_IMPLEMENTATION_VALIDATION_PLAN 1a).

One row per London trading day (London LOCAL date, Monday..Friday): the signal window is London 08:00-09:00 local time
(Europe/London, DST included: 07:00-08:00 UTC in summer, 08:00-09:00 UTC in winter) and the time exit is 20:45 UTC of
the same date, or 15 minutes before an earlier scheduled close (v0.5, below). The table is computed ONCE here with ``zoneinfo`` and handed to every engine (TQ-1); no engine
recomputes the DST rule.

Row layout (``Day``): ``day_key`` (``YYYY-MM-DD``, London date), ``t0_ms`` (London 08:00 as UTC ms), ``t1_ms``
(London 09:00 as UTC ms), ``exit_ms`` (20:45 UTC ms), ``dst_offset_min`` (UTC offset of London at ``t0``: 0 in winter,
60 in summer), ``rollover_ms`` (v0.4, A-1: the swap rollover of THAT date, 17:00 New York as UTC ms, i.e. 22:00 UTC in
New York winter time and 21:00 UTC in New York summer time; the New York rule, not the London one, so on the weeks where the two
countries' clocks differ it is still the instant ``costs.rollovers`` uses). An exit tick at or after ``rollover_ms`` is a
``DATA_DEFECT`` / ``SL_DATA_DEFECT`` (v0.5, D-102; v0.4 called them
``LATE_EXIT`` / ``SL_LATE``). The engines take it from this table; none of them computes DST.

Scheduled close (v0.5, D-102). With a ``symbol`` the exit is ``min(20:45 UTC, scheduled close - 15 min)``. The
scheduled close is known in advance (no tick is read): the broker schedule of ``EXNESS_BROKER_SPEC.json``
(``trading_hours_utc``, US DST rule, so both are fixed New York local times) and a rule-based US holiday calendar:

* XAUUSD: the daily break, Monday..Friday 16:58 New York (20:58 UTC in US summer time, 21:58 in winter), so in US summer
  time the exit is 20:43 UTC; on a US EARLY-CLOSE day (``us_early_close_days``) 12:00 New York, exit 11:45 New York;
* EURUSD / GBPUSD: Friday 16:59 New York (the weekly close; exit 20:44 UTC in US summer time); no daily break;
  24 and 31 December on a weekday 15:00 New York (D-105: in IS 2021 the forex feed stopped at 14:58 New York);
* full closure (D-105): XAUUSD on Good Friday (IS census: no gold trading on any Good Friday, forex trading). With a
  ``symbol`` such a day is left out of the table; ``scheduled_close_ms`` returns the start of the UTC day.

The early-close list is fixed by rule, not by the data: Martin Luther King day, Presidents' day, Memorial day,
Juneteenth (from 2022), Independence day (observed), Labor day, Thanksgiving and the Friday after it, 24 and 31
December on a weekday (the CME early-halt days; 12:00 New York is an hour before the CME metals halt, a margin because
in tier B the broker's last tick on those days came as early as 12:34 New York, INFERENCE). A day whose data stop
before the scheduled exit for any other reason is NOT moved: its exit falls on a later tick and the engines label it
``DATA_DEFECT`` when that tick is at or after the rollover. Without ``symbol`` (unit fixtures) the exit is 20:45 UTC.

Holidays (TQ-4). A day is left out when a ``HOLIDAY_CLOSURE`` record of the instrument COVERS it. A catalogue record
is the interval between two consecutive ticks, ``start_ms`` = last tick before the closure and ``end_ms`` = first tick
after it (``data_policy`` module docstring), i.e. the market is closed strictly inside ``(start_ms, end_ms)``. The
trading span of a day is ``[t0_ms, exit_ms]``. The closure covers the day iff the two intervals share a stretch of
positive length::

    start_ms < exit_ms  and  end_ms > t0_ms

so a closure that ends exactly at ``t0`` (the first tick after it IS ``t0``) or begins exactly at ``exit`` does not
remove the day, while a closure that closes the market for any part of the window or of the holding period does.
Only ``HOLIDAY_CLOSURE`` counts here; every other kind (``HOLIDAY_CANDIDATE``, ``SOURCE_GAP`` ...) is left to the
engine's gap test (TQ-5).
"""

from __future__ import annotations

import csv
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
NEW_YORK = ZoneInfo("America/New_York")
ROLLOVER_LOCAL = (17, 0)  # New York local time
WINDOW_START_LOCAL = (8, 0)  # London local time
WINDOW_END_LOCAL = (9, 0)
EXIT_UTC = (20, 45)
KIND_HOLIDAY_CLOSURE = "HOLIDAY_CLOSURE"

EXIT_MARGIN_MS = 15 * 60_000  # D-102: leave the market 15 minutes before a scheduled close
DAILY_BREAK_NY = {"XAUUSD": (16, 58)}  # New York local time, Monday..Friday
WEEKLY_CLOSE_NY = {"EURUSD": (16, 59), "GBPUSD": (16, 59), "XAUUSD": (16, 58)}  # Friday
EARLY_CLOSE_NY = {"XAUUSD": (12, 0)}  # on ``us_early_close_days``
FX_YEAR_END_CLOSE_NY = (15, 0)  # D-105: EURUSD / GBPUSD on 24 and 31 December (weekdays)
FULL_CLOSURE = {"XAUUSD": "good_friday"}  # D-105: gold does not trade on Good Friday
SYMBOLS = ("EURUSD", "GBPUSD", "XAUUSD")

TIER_B = ("2016-01", "2017-03")  # the only real-data months open during implementation and parity (TQ-2)
CSV_HEADER = ("day_key", "t0_ms", "t1_ms", "exit_ms", "dst_offset_min", "rollover_ms")


class Day(NamedTuple):
    day_key: str
    t0_ms: int
    t1_ms: int
    exit_ms: int
    dst_offset_min: int
    rollover_ms: int


def assert_tier_b(months: Iterable[str]) -> list[str]:
    """Refuse (``PermissionError``) any month outside 2016-01 .. 2017-03; call this BEFORE any tick file is opened."""
    out = list(months)
    if not out:
        raise PermissionError("REFUSED: no months")
    bad = [m for m in out if not (TIER_B[0] <= m <= TIER_B[1])]
    if bad:
        raise PermissionError(f"REFUSED: months {bad} are outside tier B {TIER_B[0]}..{TIER_B[1]}")
    return out


def _utc_ms(moment: datetime) -> int:
    return int(moment.astimezone(UTC).timestamp()) * 1000


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """``n``-th (1-based; -1 = last) ``weekday`` (Monday = 0) of the month."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    last = date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def _observed(d: date) -> date:
    """US federal rule: Saturday -> the Friday before, Sunday -> the Monday after."""
    if d.weekday() == 5:
        return d - timedelta(days=1)
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


def us_early_close_days(year: int) -> frozenset[date]:
    """The rule-based US early-close calendar of one year (see the module docstring); weekdays only."""
    thanksgiving = _nth_weekday(year, 11, 3, 4)
    days = {
        _nth_weekday(year, 1, 0, 3),  # Martin Luther King day
        _nth_weekday(year, 2, 0, 3),  # Presidents' day
        _nth_weekday(year, 5, 0, -1),  # Memorial day
        _observed(date(year, 7, 4)),  # Independence day
        _nth_weekday(year, 9, 0, 1),  # Labor day
        thanksgiving,
        thanksgiving + timedelta(days=1),
        date(year, 12, 24),
        date(year, 12, 31),
    }
    if year >= 2022:
        days.add(_observed(date(year, 6, 19)))  # Juneteenth
    return frozenset(d for d in days if d.weekday() < 5)


def good_friday(year: int) -> date:
    """Good Friday (Western Easter Sunday minus two days), anonymous Gregorian computus."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month = (h + l_ - 7 * m + 114) // 31
    day = (h + l_ - 7 * m + 114) % 31 + 1
    return date(year, month, day) - timedelta(days=2)


def scheduled_full_closure(d: date, symbol: str) -> bool:
    """D-105: the instrument does not trade at all on ``d`` by schedule (gold on Good Friday)."""
    return FULL_CLOSURE.get(symbol) == "good_friday" and d == good_friday(d.year)


def _ny_ms(d: date, hm: tuple[int, int]) -> int:
    return _utc_ms(datetime(d.year, d.month, d.day, *hm, tzinfo=NEW_YORK))


def scheduled_close_ms(d: date, symbol: str) -> int | None:
    """UTC ms of the scheduled close of ``symbol`` on the London date ``d`` (broker schedule + US calendar), or None."""
    if symbol not in SYMBOLS:
        raise ValueError(f"no trading schedule for {symbol!r}")
    if scheduled_full_closure(d, symbol):
        return _utc_ms(datetime(d.year, d.month, d.day, tzinfo=UTC))  # closed all day: the close is the day's start
    closes: list[int] = []
    if symbol not in EARLY_CLOSE_NY and (d.month, d.day) in ((12, 24), (12, 31)) and d.weekday() < 5:
        closes.append(_ny_ms(d, FX_YEAR_END_CLOSE_NY))
    if symbol in EARLY_CLOSE_NY and d in us_early_close_days(d.year):
        closes.append(_ny_ms(d, EARLY_CLOSE_NY[symbol]))
    if symbol in DAILY_BREAK_NY and d.weekday() < 5:
        closes.append(_ny_ms(d, DAILY_BREAK_NY[symbol]))
    if d.weekday() == 4:
        closes.append(_ny_ms(d, WEEKLY_CLOSE_NY[symbol]))
    return min(closes) if closes else None


def make_day(d: date, symbol: str | None = None) -> Day:
    """The table row of one London date (no weekday or holiday filtering); ``symbol`` applies the scheduled close.

    A date on which ``symbol`` does not trade at all by schedule (``scheduled_full_closure``, gold on Good Friday) has no row:
    ``ValueError`` (D-109, audit L-14); ``build_days`` filters such dates before it calls this."""
    if symbol is not None and scheduled_full_closure(d, symbol):
        raise ValueError(f"{symbol} does not trade on {d.isoformat()} (scheduled full closure): no day-table row")
    t0 = datetime(d.year, d.month, d.day, *WINDOW_START_LOCAL, tzinfo=LONDON)
    t1 = datetime(d.year, d.month, d.day, *WINDOW_END_LOCAL, tzinfo=LONDON)
    exit_ms = _utc_ms(datetime(d.year, d.month, d.day, *EXIT_UTC, tzinfo=UTC))
    if symbol is not None:
        close = scheduled_close_ms(d, symbol)
        if close is not None:
            exit_ms = min(exit_ms, close - EXIT_MARGIN_MS)
    rollover = datetime(d.year, d.month, d.day, *ROLLOVER_LOCAL, tzinfo=NEW_YORK)
    offset = t0.utcoffset()
    assert offset is not None
    return Day(d.isoformat(), _utc_ms(t0), _utc_ms(t1), exit_ms, int(offset.total_seconds() // 60), _utc_ms(rollover))


def month_dates(month: str) -> list[date]:
    year, mon = (int(x) for x in month.split("-"))
    d = date(year, mon, 1)
    out: list[date] = []
    while d.month == mon:
        out.append(d)
        d += timedelta(days=1)
    return out


def holiday_closures(catalog: Mapping[str, Any], symbol: str) -> list[tuple[int, int]]:
    """``(start_ms, end_ms)`` of every ``HOLIDAY_CLOSURE`` record of ``symbol`` in a parsed ``gaps_catalog.json``."""
    return [(int(g["start_ms"]), int(g["end_ms"])) for g in catalog["gaps"]
            if g["symbol"] == symbol and g["kind"] == KIND_HOLIDAY_CLOSURE]


def covered_by_closure(day: Day, closures: Iterable[tuple[int, int]]) -> bool:
    """TQ-4 rule, see the module docstring: a closure with a positive-length overlap of ``[t0_ms, exit_ms]``."""
    return any(start < day.exit_ms and end > day.t0_ms for start, end in closures)


def build_days(months: Iterable[str], closures: Iterable[tuple[int, int]] = (), symbol: str | None = None) -> list[Day]:
    """Day table for ``months`` (``YYYY-MM``, in any order): Monday..Friday London dates, closures removed, sorted.
    ``symbol`` (v0.5): exits moved before the scheduled close; every engine run on real data passes it."""
    closed = list(closures)
    rows = [make_day(d, symbol) for m in sorted(set(months)) for d in month_dates(m)
            if d.weekday() < 5 and not (symbol is not None and scheduled_full_closure(d, symbol))]
    return [row for row in rows if not covered_by_closure(row, closed)]


def write_csv(days: Iterable[Day], path: Path) -> None:
    """CSV for the MT5 EA: header line, then one line per day, ``\\n`` line ends."""
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(CSV_HEADER)
        for row in days:
            writer.writerow(row)


def read_csv(path: Path) -> list[Day]:
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = tuple(next(reader))
        if header != CSV_HEADER:
            raise ValueError(f"{path}: header {header} != {CSV_HEADER}")
        return [Day(r[0], int(r[1]), int(r[2]), int(r[3]), int(r[4]), int(r[5])) for r in reader]
