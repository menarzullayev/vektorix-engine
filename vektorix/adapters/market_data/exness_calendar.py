"""Gap classification and trading-calendar rules for the Exness tick dataset.

Gaps are *catalogued, never filled*: no forward-fill, no synthetic ticks. A backtest must treat every
catalogued gap as "no data" (positions are not marked/filled through a SOURCE_GAP).

Kinds (in priority order):
    WEEKEND            Fri -> Sun/Mon, 40-72 h
    HOLIDAY_CLOSURE    <= 100 h gap that spans Dec 25, Jan 1 or Good Friday (market holiday closure)
    DAILY_BREAK        ~1 h daily break (gold), starts in the evening UTC window
    MICRO_GAP          <= 15 min pause during normal trading (liquidity/feed pause)
    HOLIDAY_CANDIDATE  3-5 h evening break on a Monday or Dec 24-Jan 2 (e.g. US holiday schedule) - INFERENCE
    SOURCE_GAP         unexplained, overlapping in time across >= 2 instruments (archive/feed-wide outage)
    INSTRUMENT_GAP     unexplained, seen in one instrument only

Rules are *derived from the data* (see research/data-sources/calendar_observed.json) and versioned.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

CALENDAR_VERSION = "3"  # v3: US-holiday short sessions by date; v2: HOLIDAY_CLOSURE (Dec 25, Jan 1, Good Friday)
MS_H = 3_600_000
MS_MIN = 60_000

WEEKEND, DAILY_BREAK, MICRO_GAP, HOLIDAY_CANDIDATE = "WEEKEND", "DAILY_BREAK", "MICRO_GAP", "HOLIDAY_CANDIDATE"
HOLIDAY_CLOSURE = "HOLIDAY_CLOSURE"
SOURCE_GAP, INSTRUMENT_GAP = "SOURCE_GAP", "INSTRUMENT_GAP"

# instruments with a scheduled daily break (observed): gold
DAILY_BREAK_SYMBOLS = frozenset({"XAUUSD"})


@dataclass(frozen=True)
class Gap:
    symbol: str
    start_ms: int
    end_ms: int
    kind: str = ""

    @property
    def minutes(self) -> float:
        return (self.end_ms - self.start_ms) / MS_MIN

    @property
    def hours(self) -> float:
        return (self.end_ms - self.start_ms) / MS_H


def easter_sunday(year: int) -> date:
    """Western (Gregorian) Easter, anonymous algorithm."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    el = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * el) // 451
    month = (h + el - 7 * m + 114) // 31
    day = (h + el - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def closure_days(year: int) -> tuple[date, ...]:
    """Market-holiday closure days: Good Friday, Dec 25, Jan 1."""
    return (easter_sunday(year) - timedelta(days=2), date(year, 12, 25), date(year, 1, 1))


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-th (1-based) weekday of a month; n=-1 -> last."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    last = nxt - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def us_holidays(year: int) -> tuple[date, ...]:
    """US market holidays that shorten the gold evening session: MLK, Presidents, Memorial, Juneteenth, Jul 4, Labor, Thanksgiving."""
    days = [
        _nth_weekday(year, 1, 0, 3),
        _nth_weekday(year, 2, 0, 3),
        _nth_weekday(year, 5, 0, -1),
        date(year, 7, 4),
        _nth_weekday(year, 9, 0, 1),
        _nth_weekday(year, 11, 3, 4),
    ]
    if year >= 2021:
        days.append(date(year, 6, 19))
    return tuple(days)


def _utc(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=UTC)


def classify_gap(symbol: str, start_ms: int, end_ms: int) -> str:
    """Calendar-based kind for one gap; unexplained gaps return "" (resolved later across instruments)."""
    s, e = _utc(start_ms), _utc(end_ms)
    hours = (end_ms - start_ms) / MS_H
    minutes = hours * 60
    if s.weekday() == 4 and e.weekday() in (6, 0) and 40 <= hours <= 72:
        return WEEKEND
    if symbol in DAILY_BREAK_SYMBOLS and 40 <= minutes <= 80 and 19 <= s.hour <= 22:
        return DAILY_BREAK
    if minutes <= 15:
        return MICRO_GAP
    if 2 <= hours <= 100:
        days = {d for y in {s.year, e.year} for d in closure_days(y)}
        if any(s.date() <= d <= e.date() for d in days):
            return HOLIDAY_CLOSURE
    if symbol in DAILY_BREAK_SYMBOLS and 3 <= hours <= 6.5 and 16 <= s.hour <= 19 and s.date() in us_holidays(s.year):
        return HOLIDAY_CANDIDATE  # gold evening session shortened on a US market holiday
    holiday_season = (s.month == 12 and s.day >= 24) or (s.month == 1 and s.day <= 2)
    if 3 <= hours <= 5 and s.hour >= 17 and (s.weekday() == 0 or holiday_season):
        return HOLIDAY_CANDIDATE
    return ""


def classify_all(gaps: list[Gap], *, min_overlap: float = 0.5) -> list[Gap]:
    """Classify every gap; unexplained ones become SOURCE_GAP when >= 2 instruments overlap them."""
    base = [Gap(g.symbol, g.start_ms, g.end_ms, classify_gap(g.symbol, g.start_ms, g.end_ms)) for g in gaps]
    unexplained = [g for g in base if not g.kind]
    out: list[Gap] = [g for g in base if g.kind]
    for g in unexplained:
        shared = False
        for o in unexplained:
            if o.symbol == g.symbol:
                continue
            overlap = min(g.end_ms, o.end_ms) - max(g.start_ms, o.start_ms)
            shorter = min(g.end_ms - g.start_ms, o.end_ms - o.start_ms)
            if overlap > 0 and overlap >= min_overlap * shorter:
                shared = True
                break
        out.append(Gap(g.symbol, g.start_ms, g.end_ms, SOURCE_GAP if shared else INSTRUMENT_GAP))
    out.sort(key=lambda g: (g.start_ms, g.symbol))
    return out
