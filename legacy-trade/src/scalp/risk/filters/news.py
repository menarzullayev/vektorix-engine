from __future__ import annotations

from datetime import datetime, timedelta

from scalp.config.models import NewsFilterTimingConfig
from scalp.monitoring.logger import get_logger

_log = get_logger("risk")


class NewsCalendar:
    def __init__(self) -> None:
        self._events: list[tuple[datetime, str, str]] = []

    def replace_events(self, events: list[tuple[datetime, str, str]]) -> None:
        self._events = sorted(events, key=lambda e: e[0])

    def add_event(self, when_utc: datetime, currency: str, name: str) -> None:
        self._events.append((when_utc, currency, name))
        self._events.sort(key=lambda e: e[0])

    def check(
        self,
        now_utc: datetime,
        cfg: NewsFilterTimingConfig,
        blocked_currencies: list[str],
        blocked_event_names: list[str] | None = None,
    ) -> tuple[bool, str]:
        for when, currency, name in self._events:
            if currency not in blocked_currencies:
                continue
            if blocked_event_names and not any(
                blocked.lower() in name.lower() for blocked in blocked_event_names
            ):
                continue
            window_start = when - timedelta(minutes=cfg.pre_event_minutes)
            window_end = when + timedelta(minutes=cfg.post_event_minutes)
            if window_start <= now_utc <= window_end:
                return False, f"News blackout: {name} ({currency}) at {when:%H:%M UTC}"
        return True, ""
