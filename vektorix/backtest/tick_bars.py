"""Engine-neutral reference for building time bars from ticks (Gate 2 bar-construction parity).

The rule is the one MT5 documents for its own bars and the one the strategy specifications assume:

* a bar is identified by its OPEN time; it covers ``[open, open + frame)`` (a tick exactly on a boundary opens
  the new bar);
* an interval without ticks produces NO bar (nothing is synthesised);
* the last, still incomplete interval is returned too (callers that need closed bars only drop it).

Prices are integers in points, as in ``cross_engine_fixtures``. Ticks must already be in delivery order.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

M1_MS = 60_000
H1_MS = 3_600_000
H4_MS = 14_400_000
D1_MS = 86_400_000
_NEW_YORK = ZoneInfo("America/New_York")
_EPOCH = datetime(1970, 1, 1)


def ny_close_server_ms(ts_ms: int) -> int:
    """UTC milliseconds -> "NY-close server time" milliseconds (New York wall clock + 7 hours, as a naive clock).

    On this clock a day starts at 17:00 New York all year round, so plain ``time_bars`` on the converted stamps gives
    D1 bars that close at 17:00 New York and H4 bars at 17, 21, 01, 05, 09, 13 New York (SS-02). It is the clock of
    brokers whose server time is UTC+2 in winter and UTC+3 in summer on the US DST dates. The clock jumps by one
    hour on the two US DST Sundays, while FX is closed; a tick inside the repeated autumn hour would make time go
    backwards and ``time_bars`` rejects that instead of guessing.
    """
    wall = datetime.fromtimestamp(ts_ms // 1000, UTC).astimezone(_NEW_YORK).replace(tzinfo=None) + timedelta(hours=7)
    return int((wall - _EPOCH).total_seconds()) * 1000 + ts_ms % 1000


@dataclass(frozen=True)
class Bar:
    open_ms: int
    open: int
    high: int
    low: int
    close: int
    ticks: int
    spread_first: int
    spread_min: int
    spread_max: int

    def ohlc(self) -> tuple[int, int, int, int, int]:
        return (self.open_ms, self.open, self.high, self.low, self.close)


def time_bars(ticks: Iterable[tuple[int, int, int]], frame_ms: int, side: str = "bid", origin_ms: int = 0) -> list[Bar]:
    """Aggregate ``(ts_ms, bid, ask)`` rows into bars of ``frame_ms`` on the grid ``origin_ms + k * frame_ms``."""
    if side not in ("bid", "ask"):
        raise ValueError(f"side must be 'bid' or 'ask', got {side!r}")
    if frame_ms <= 0:
        raise ValueError("frame_ms must be positive")
    out: list[Bar] = []
    cur: list[int] | None = None  # open_ms, o, h, l, c, n, spread_first, spread_min, spread_max
    last_ts: int | None = None
    for ts, bid, ask in ticks:
        if last_ts is not None and ts < last_ts:
            raise ValueError(f"ticks are not in non-decreasing time order: {ts} after {last_ts}")
        last_ts = ts
        price = bid if side == "bid" else ask
        spread = ask - bid
        open_ms = (ts - origin_ms) // frame_ms * frame_ms + origin_ms
        if cur is None or cur[0] != open_ms:
            if cur is not None:
                out.append(Bar(*cur))
            cur = [open_ms, price, price, price, price, 1, spread, spread, spread]
            continue
        cur[2] = max(cur[2], price)
        cur[3] = min(cur[3], price)
        cur[4] = price
        cur[5] += 1
        cur[7] = min(cur[7], spread)
        cur[8] = max(cur[8], spread)
    if cur is not None:
        out.append(Bar(*cur))
    return out


class TickBarBuilder:
    """Streaming form of ``time_bars``: feed ticks one by one, get a bar back when it has just CLOSED.

    A bar closes on the first tick of a later interval (the MT5 "new bar" event), never on a timer, so an interval
    without ticks neither produces a bar nor closes one early. ``current`` is the still-open bar.
    """

    def __init__(self, frame_ms: int, side: str = "bid", origin_ms: int = 0) -> None:
        if side not in ("bid", "ask"):
            raise ValueError(f"side must be 'bid' or 'ask', got {side!r}")
        if frame_ms <= 0:
            raise ValueError("frame_ms must be positive")
        self.frame_ms, self.side, self.origin_ms = frame_ms, side, origin_ms
        self._cur: list[int] | None = None
        self._last_ts: int | None = None

    @property
    def current(self) -> Bar | None:
        return Bar(*self._cur) if self._cur is not None else None

    def update(self, ts: int, bid: int, ask: int) -> Bar | None:
        if self._last_ts is not None and ts < self._last_ts:
            raise ValueError(f"ticks are not in non-decreasing time order: {ts} after {self._last_ts}")
        self._last_ts = ts
        price = bid if self.side == "bid" else ask
        spread = ask - bid
        open_ms = (ts - self.origin_ms) // self.frame_ms * self.frame_ms + self.origin_ms
        cur = self._cur
        if cur is None or cur[0] != open_ms:
            closed = Bar(*cur) if cur is not None else None
            self._cur = [open_ms, price, price, price, price, 1, spread, spread, spread]
            return closed
        cur[2] = max(cur[2], price)
        cur[3] = min(cur[3], price)
        cur[4] = price
        cur[5] += 1
        cur[7] = min(cur[7], spread)
        cur[8] = max(cur[8], spread)
        return None


def ticks_consistent_with_bars(ticks: Sequence[tuple[int, int, int]], bars: Sequence[Bar], frame_ms: int = M1_MS) -> bool:
    """MT5 tester rule (documented): the first/last tick of a minute must equal the bar Open/Close and no tick may
    leave [Low, High]; otherwise the tester drops the real ticks of that minute and generates its own."""
    by_open = {b.open_ms: b for b in bars}
    rebuilt = time_bars(ticks, frame_ms)
    return len(rebuilt) == len(by_open) and all(b.open_ms in by_open and by_open[b.open_ms].ohlc() == b.ohlc() for b in rebuilt)
