from __future__ import annotations

from datetime import datetime, timezone

from scalp.core.clock import Clock
from scalp.core.events import Timeframe


class BarCloseScheduler:
    def __init__(self, clock: Clock, timeframes: list[Timeframe]) -> None:
        self._clock = clock
        self._last_seen: dict[Timeframe, datetime | None] = {tf: None for tf in timeframes}

    def newly_closed(self, now_utc: datetime | None = None) -> list[Timeframe]:
        now = now_utc or self._clock.now_utc()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        closed: list[Timeframe] = []
        for tf, last in self._last_seen.items():
            floored = self._clock.floor_to_bar(now, tf.minutes)
            if last is None:
                self._last_seen[tf] = floored
                continue
            if floored > last:
                self._last_seen[tf] = floored
                closed.append(tf)
        return closed


class PeriodicScheduler:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._tasks: dict[str, tuple[float, datetime | None]] = {}

    def add(self, name: str, interval_seconds: float) -> None:
        self._tasks[name] = (interval_seconds, None)

    def due(self, now_utc: datetime | None = None) -> list[str]:
        now = now_utc or self._clock.now_utc()
        out: list[str] = []
        for name, (interval, last) in self._tasks.items():
            if last is None:
                self._tasks[name] = (interval, now)
                continue
            if (now - last).total_seconds() >= interval:
                self._tasks[name] = (interval, now)
                out.append(name)
        return out
