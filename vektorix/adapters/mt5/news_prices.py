"""Read-only prices of the news agent from an open MT5 terminal. The MetaTrader5 module is injected; nothing here can trade.

MT5 stamps everything in server time. ``ServerClock`` holds the measured difference to this computer's clock.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from vektorix.adapters.news.rule import ASSETS, HOUR_MS, Bar, Tick

QUARTER_MS = 900_000


@dataclass(frozen=True)
class ServerClock:
    zone_ms: int  # time zone of the server, whole quarter hours
    ahead_ms: int  # the rest; too small by the network delay of the fastest tick

    @property
    def shift_ms(self) -> int:
        return self.zone_ms + self.ahead_ms


def measure_clock(mt5: Any, seconds: float = 10.0, now_ms: Callable[[], float] = lambda: time.time() * 1000, sleep: Callable[[float], None] = time.sleep) -> ServerClock | None:
    """Compares ticks with this clock at the moment they arrive. None when no new tick came (market closed, no connection)."""
    last: dict[str, int] = {}
    best: float | None = None
    end = now_ms() + seconds * 1000
    while (now := now_ms()) < end:
        for asset in ASSETS:
            tick = mt5.symbol_info_tick(asset)
            if tick is None:
                continue
            if asset in last and tick.time_msc != last[asset]:
                best = max(best, tick.time_msc - now) if best is not None else tick.time_msc - now
            last[asset] = int(tick.time_msc)
        sleep(0.02)
    if best is None:
        return None
    zone = round(best / QUARTER_MS) * QUARTER_MS
    return ServerClock(zone, round(best - zone))


class Mt5Prices:
    def __init__(self, mt5: Any, clock: ServerClock) -> None:
        self._mt5, self.clock = mt5, clock

    def ticks(self, asset: str, from_ms: int, to_ms: int) -> Sequence[Tick]:
        """MT5 takes whole seconds: the end is rounded down, so up to one second of quotes is given up and none is read ahead."""
        shift = self.clock.shift_ms
        rows = self._mt5.copy_ticks_range(asset, (from_ms + shift) // 1000, (to_ms + shift) // 1000, self._mt5.COPY_TICKS_INFO)
        if rows is None:
            return []
        return [Tick(int(r["time_msc"]) - shift, float(r["bid"]), float(r["ask"])) for r in rows]

    def hours(self, asset: str, to_ms: int, count: int) -> Sequence[Bar]:
        """Asks up to the opening of the last closed hour, so the running hour is never read. Five more days cover closed markets."""
        shift = self.clock.shift_ms
        last_open = (to_ms + shift) // HOUR_MS * HOUR_MS - HOUR_MS
        rows = self._mt5.copy_rates_range(asset, self._mt5.TIMEFRAME_H1, (last_open - (count + 120) * HOUR_MS) // 1000, last_open // 1000)
        if rows is None:
            return []
        return [Bar(int(r["time"]) * 1000 - shift, float(r["high"]), float(r["low"]), float(r["close"])) for r in rows][-count:]
