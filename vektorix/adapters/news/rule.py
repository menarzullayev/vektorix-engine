"""Entry decisions of the news agent and of the rule without AI (specification, sections 4 and 6). Pure: no clock, no network, no files.

Prices come through ``UpTo``, which refuses every request, and every answer, that reaches past the moment of the decision.
Nothing in this package reads the price after a decision: there is no fill, no exit and no result here.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import pairwise
from typing import Any, Protocol
from zoneinfo import ZoneInfo

ASSETS = ("XAUUSD", "EURUSD", "GBPUSD")
MAX_AGE_S = 900.0
DECISION_DELAY_S = 120.0
HOLD_MS = 4 * 3_600_000
ATR_BARS, STOP_ATR = 14, 2.0
PRICED_IN_ATR, MIN_MOVE_ATR = 1.0, 0.25
MIN_CONFIDENCE = 65
POINT = {"XAUUSD": 0.001, "EURUSD": 0.00001, "GBPUSD": 0.00001}
MAX_SPREAD_POINTS = {"XAUUSD": 400, "EURUSD": 15, "GBPUSD": 15}
REFERENCE_WINDOW_MS, MAX_QUOTE_AGE_MS = 600_000, 60_000
HOUR_MS = 3_600_000

_US = r"fed|federal reserve|fomc|cpi|pce|inflation|payrolls|nfp|jobless|gdp|tariffs?|treasury"
# Items of the economic calendar name their currency; the rule without AI needs no keyword for them.
CURRENCY_ASSETS = {"USD": frozenset(ASSETS), "EUR": frozenset({"EURUSD"}), "GBP": frozenset({"GBPUSD"})}
KEYWORDS = {
    "XAUUSD": re.compile(rf"\b({_US}|gold|war|strikes?|missiles?|sanctions?|ceasefire)\b", re.I),
    "EURUSD": re.compile(rf"\b({_US}|ecb|eurozone|euro area|germany)\b", re.I),
    "GBPUSD": re.compile(rf"\b({_US}|boe|bank of england|uk)\b", re.I),
}


@dataclass(frozen=True)
class Tick:
    ms: int
    bid: float
    ask: float


@dataclass(frozen=True)
class Bar:
    """One hour; ``open_ms`` is its first millisecond."""

    open_ms: int
    high: float
    low: float
    close: float


class Prices(Protocol):
    """Times in ms UTC on the clock of the computer that decides."""

    def ticks(self, asset: str, from_ms: int, to_ms: int) -> Sequence[Tick]: ...

    def hours(self, asset: str, to_ms: int, count: int) -> Sequence[Bar]:
        """The last ``count`` bars that had closed at ``to_ms``."""
        ...


class LookAhead(Exception):
    """A price later than the decision was asked for or delivered."""


class UpTo:
    def __init__(self, source: Prices, limit_ms: int) -> None:
        self._source, self.limit_ms = source, limit_ms

    def ticks(self, asset: str, from_ms: int, to_ms: int) -> Sequence[Tick]:
        self._check(to_ms)
        found = self._source.ticks(asset, from_ms, to_ms)
        for t in found:
            self._check(t.ms)
        return found

    def hours(self, asset: str, to_ms: int, count: int) -> Sequence[Bar]:
        self._check(to_ms)
        found = self._source.hours(asset, to_ms, count)
        for b in found:
            self._check(b.open_ms + HOUR_MS)
        return found

    def _check(self, ms: int) -> None:
        if ms > self.limit_ms:
            raise LookAhead(f"{ms - self.limit_ms} ms after the decision")


def ineligible(item: Mapping[str, Any]) -> str:
    """Why this news item can not be traded by either side; "" when it can."""
    if item["backlog"]:
        return "BACKLOG"
    if item["dup_of"] is not None:
        return "REPEAT"
    if item["lag_s"] is None:
        return "NO_TIME"
    return "" if 0 <= item["lag_s"] <= MAX_AGE_S else "OLD"


def weekend(ms: int) -> bool:
    """From Friday 12:55 New York (a 4 h position would reach the close) until Sunday 17:05."""
    t = datetime.fromtimestamp(ms / 1000, UTC).astimezone(ZoneInfo("America/New_York"))
    minute = t.hour * 60 + t.minute
    return (t.weekday() == 4 and minute >= 775) or t.weekday() == 5 or (t.weekday() == 6 and minute < 1025)


def _market(prices: UpTo, asset: str, published_ms: int) -> dict[str, Any]:
    """What both sides see: spread, ATR, and the move since the publication in ATR."""
    at = prices.limit_ms
    ticks = prices.ticks(asset, published_ms - REFERENCE_WINDOW_MS, at)
    before = [t for t in ticks if t.ms <= published_ms]
    if not before or at - ticks[-1].ms > MAX_QUOTE_AGE_MS:
        return {"reason": "NO_QUOTE"}
    bars = prices.hours(asset, at, ATR_BARS + 1)
    if len(bars) < ATR_BARS + 1:
        return {"reason": "NO_ATR"}
    ranges = [max(b.high, a.close) - min(b.low, a.close) for a, b in pairwise(bars)]
    atr = sum(ranges) / ATR_BARS
    last, ref = ticks[-1], before[-1]
    spread = round((last.ask - last.bid) / POINT[asset])
    seen = {"bid": last.bid, "ask": last.ask, "quote_ms": last.ms, "spread_points": spread, "atr": atr, "stop_distance": STOP_ATR * atr}
    if atr <= 0:
        return {"reason": "NO_ATR"}
    move = ((last.bid + last.ask) - (ref.bid + ref.ask)) / 2 / atr
    return {"reason": "SPREAD" if spread > MAX_SPREAD_POINTS[asset] else "", "move_atr": move, **seen}


def _agent(asset: str, triage: Mapping[str, Any], analysis: Mapping[str, Any] | None) -> tuple[int, str]:
    if not triage["relevant"]:
        return 0, "NOT_RELEVANT"
    if analysis is None:
        return 0, "NO_ANALYSIS"
    if analysis["novelty"] != "new":
        return 0, "NOT_NEW"
    effect = next(e for e in analysis["effects"] if e["asset"] == asset)
    if effect["direction"] == "none":
        return 0, "NO_DIRECTION"
    if effect["strength"] == "weak":
        return 0, "WEAK"
    if effect["confidence"] < MIN_CONFIDENCE:
        return 0, "UNSURE"
    return (1 if effect["direction"] == "up" else -1), ""


def _rule(asset: str, item: Mapping[str, Any], move_atr: float) -> tuple[int, str]:
    currency = item.get("currency")
    if not (asset in CURRENCY_ASSETS[currency] if currency else KEYWORDS[asset].search(item["title"])):
        return 0, "NO_KEYWORD"
    if abs(move_atr) < MIN_MOVE_ATR:
        return 0, "SMALL_MOVE"
    return (1 if move_atr > 0 else -1), ""


def decide(
    item: Mapping[str, Any],
    triage: Mapping[str, Any],
    analysis: Mapping[str, Any] | None,
    prices: UpTo,
    busy_until: Mapping[tuple[str, str], int],
) -> dict[str, Any]:
    """Both sides, every instrument, at ``prices.limit_ms``. ``side``: 1 buy, -1 sell, 0 no trade with the ``reason``."""
    at = prices.limit_ms
    closed = weekend(at)
    published_ms = round(datetime.fromisoformat(item["published"]).timestamp() * 1000)
    out: dict[str, Any] = {}
    for asset in ASSETS:
        market: dict[str, Any] = {"reason": "WEEKEND"} if closed else _market(prices, asset, published_ms)
        shared, move = market.pop("reason"), market.get("move_atr", 0.0)
        sides = {}
        for name in ("agent", "rule"):
            side, reason = _agent(asset, triage, analysis) if name == "agent" else _rule(asset, item, move)
            if shared:
                side, reason = 0, shared
            elif side and side * move >= PRICED_IN_ATR:
                side, reason = 0, "PRICED_IN"
            elif side and at < busy_until.get((name, asset), 0):
                side, reason = 0, "OPEN_POSITION"
            sides[name] = {"side": side, "reason": reason}
        out[asset] = {**market, **sides}
    return out
