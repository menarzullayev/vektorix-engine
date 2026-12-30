from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import requests

from scalp.config.models import NewsFilterConfig
from scalp.monitoring.logger import get_logger
from scalp.risk.filters.news import NewsCalendar

_log = get_logger("risk")


class ForexFactoryFetcher:
    DEFAULT_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"

    def __init__(
        self,
        url: str = DEFAULT_URL,
        timeout_seconds: float = 10.0,
        gold_event_keywords: list[str] | None = None,
        blocked_currencies: list[str] | None = None,
    ) -> None:
        self._url = url
        self._timeout = timeout_seconds
        self._gold_keywords = [k.lower() for k in (gold_event_keywords or [])]
        self._blocked_currencies = blocked_currencies or ["USD"]

    def fetch(self) -> list[tuple[datetime, str, str]]:
        try:
            resp = requests.get(self._url, timeout=self._timeout)
            resp.raise_for_status()
            raw = resp.json()
        except (requests.RequestException, json.JSONDecodeError) as exc:
            _log.warning("ForexFactory fetch failed: {}", exc)
            return []

        events: list[tuple[datetime, str, str]] = []
        for item in raw:
            try:
                event = self._parse_item(item)
            except Exception as exc:
                _log.debug("Skipping malformed event {}: {}", item.get("title"), exc)
                continue
            if event is not None:
                events.append(event)

        _log.info("ForexFactory loaded {} relevant events", len(events))
        return events

    def _parse_item(self, item: dict[str, Any]) -> tuple[datetime, str, str] | None:
        impact = (item.get("impact") or "").lower()
        currency = (item.get("country") or "").upper()
        title = item.get("title") or ""
        date_str = item.get("date") or ""

        if currency not in self._blocked_currencies:
            return None
        if impact != "high":
            if not any(kw in title.lower() for kw in self._gold_keywords):
                return None

        when = self._parse_datetime(date_str)
        if when is None:
            return None
        return (when, currency, title)

    @staticmethod
    def _parse_datetime(s: str) -> datetime | None:
        if not s:
            return None
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except (ValueError, TypeError):
            return None


class NewsAutoSync:
    def __init__(
        self,
        calendar: NewsCalendar,
        cfg: NewsFilterConfig,
    ) -> None:
        self._calendar = calendar
        self._cfg = cfg
        ff_cfg = cfg.sources.get("forexfactory")
        if ff_cfg is None or not ff_cfg.enabled:
            self._fetcher: ForexFactoryFetcher | None = None
            return
        self._fetcher = ForexFactoryFetcher(
            url=ff_cfg.url or ForexFactoryFetcher.DEFAULT_URL,
            gold_event_keywords=cfg.gold_specific_events,
            blocked_currencies=cfg.blocked_currencies,
        )

    @property
    def enabled(self) -> bool:
        return self._fetcher is not None

    def refresh(self) -> int:
        if self._fetcher is None:
            return 0
        events = self._fetcher.fetch()
        future_events = [
            e for e in events if e[0] >= datetime.now(timezone.utc)
        ]
        self._calendar.replace_events(future_events)
        return len(future_events)
