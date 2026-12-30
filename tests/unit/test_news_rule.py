from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import pytest

from vektorix.adapters.news import rule
from vektorix.adapters.news.rule import ASSETS, HOUR_MS, Bar, LookAhead, Tick, UpTo, decide

pytestmark = pytest.mark.unit
AT = int(datetime(2026, 12, 30, 14, 2, 2, tzinfo=UTC).timestamp() * 1000)
PUBLISHED = AT - 180_000
ITEM = {"title": "Fed cuts rates, ECB and BoE follow", "published": datetime.fromtimestamp(PUBLISHED / 1000, UTC).isoformat(),
        "backlog": False, "dup_of": None, "lag_s": 60.0}
YES = {"relevant": True, "kind": "policy"}


class Market:
    """Price 100 with ATR 1 before the news, ``move`` ATR later at the decision. Everything after AT is poison."""

    def __init__(self, move: float = 0.5, spread: float = 0.0001, poison: float = 1e9, leak: bool = False) -> None:
        self.move, self.spread, self.poison, self.leak, self.asked = move, spread, poison, leak, 0

    def ticks(self, asset: str, from_ms: int, to_ms: int) -> Sequence[Tick]:
        self.asked = max(self.asked, to_ms)
        path = [(PUBLISHED - 5000, 100.0), (PUBLISHED + 60_000, 100 + self.move / 2), (AT - 1000, 100 + self.move), (AT + 1, self.poison)]
        return [Tick(ms, mid - self.spread / 2, mid + self.spread / 2) for ms, mid in path if from_ms <= ms and (self.leak or ms <= to_ms)]

    def hours(self, asset: str, to_ms: int, count: int) -> Sequence[Bar]:
        self.asked = max(self.asked, to_ms)
        last = to_ms // HOUR_MS * HOUR_MS - HOUR_MS
        bars = [Bar(last - i * HOUR_MS, 100.5, 99.5, 100.0) for i in range(count)][::-1]
        return [*bars[1:], Bar(last + HOUR_MS, self.poison, 0, self.poison)] if self.leak else bars


def analysis(direction: str = "up", strength: str = "medium", confidence: int = 70, novelty: str = "new") -> dict[str, Any]:
    return {"novelty": novelty, "reason": "", "effects": [{"asset": a, "direction": direction, "strength": strength, "confidence": confidence} for a in ASSETS]}


def side(result: dict[str, Any], name: str, asset: str = "EURUSD") -> tuple[int, str]:
    return result[asset][name]["side"], result[asset][name]["reason"]


def test_both_sides_trade_and_the_record_holds_only_what_was_known() -> None:
    m = Market()
    r = decide(ITEM, YES, analysis("down"), UpTo(m, AT), {})
    assert side(r, "agent") == (-1, "") and side(r, "rule") == (1, "")
    assert r["EURUSD"]["atr"] == pytest.approx(1.0) and r["EURUSD"]["stop_distance"] == pytest.approx(2.0)
    assert r["EURUSD"]["move_atr"] == pytest.approx(0.5) and r["EURUSD"]["quote_ms"] == AT - 1000
    assert m.asked == AT


# --- nothing after the decision
def test_a_request_past_the_decision_is_refused() -> None:
    p = UpTo(Market(), AT)
    for call in (lambda: p.ticks("EURUSD", AT - 10, AT + 1), lambda: p.hours("EURUSD", AT + 1, 15)):
        with pytest.raises(LookAhead):
            call()


def test_a_source_that_delivers_later_prices_is_refused() -> None:
    p = UpTo(Market(leak=True), AT)
    with pytest.raises(LookAhead):
        p.ticks("EURUSD", AT - 10_000, AT)
    with pytest.raises(LookAhead):
        p.hours("EURUSD", AT, 15)
    with pytest.raises(LookAhead):
        decide(ITEM, YES, analysis(), p, {})


def test_later_prices_do_not_change_the_decision() -> None:
    results = [decide(ITEM, YES, analysis(), UpTo(Market(poison=x), AT), {}) for x in (1e9, -1e9, 0.0)]
    assert results[0] == results[1] == results[2]


# --- reasons
@pytest.mark.parametrize(("change", "reason"), [
    ({"direction": "none"}, "NO_DIRECTION"), ({"strength": "weak"}, "WEAK"), ({"confidence": 64}, "UNSURE"), ({"novelty": "update"}, "NOT_NEW"),
])
def test_agent_conditions(change: dict[str, Any], reason: str) -> None:
    assert side(decide(ITEM, YES, analysis(**change), UpTo(Market(), AT), {}), "agent") == (0, reason)


def test_an_irrelevant_item_is_still_open_to_the_rule() -> None:
    r = decide(ITEM, {"relevant": False, "kind": "other"}, None, UpTo(Market(), AT), {})
    assert side(r, "agent") == (0, "NOT_RELEVANT") and side(r, "rule") == (1, "")


@pytest.mark.parametrize(("move", "agent", "simple"), [
    (0.2, (1, ""), (0, "SMALL_MOVE")), (1.01, (0, "PRICED_IN"), (0, "PRICED_IN")), (-1.01, (1, ""), (0, "PRICED_IN")), (-0.5, (1, ""), (-1, "")),
])
def test_reaction_of_the_price(move: float, agent: tuple[int, str], simple: tuple[int, str]) -> None:
    r = decide(ITEM, YES, analysis("up"), UpTo(Market(move), AT), {})
    assert (side(r, "agent"), side(r, "rule")) == (agent, simple)


def test_spread_open_position_and_missing_quotes_stop_the_side() -> None:
    assert side(decide(ITEM, YES, analysis(), UpTo(Market(spread=0.00016), AT), {}), "agent") == (0, "SPREAD")
    assert side(decide(ITEM, YES, analysis(), UpTo(Market(spread=0.00015), AT), {}), "agent") == (1, "")
    r = decide(ITEM, YES, analysis(), UpTo(Market(), AT), {("agent", "EURUSD"): AT + 1, ("rule", "EURUSD"): AT})
    assert side(r, "agent") == (0, "OPEN_POSITION") and side(r, "rule") == (1, "")
    assert side(decide(ITEM, YES, analysis(), UpTo(Market(), AT + 120_000), {}), "rule") == (0, "NO_QUOTE")


@pytest.mark.parametrize(("title", "assets"), [
    ("US CPI rises 0.3%", set(ASSETS)), ("ECB's Lagarde speaks", {"EURUSD"}), ("UK retail sales fall", {"GBPUSD"}),
    ("Missile strike reported", {"XAUUSD"}), ("Software award ceremony", set()), ("Federal Reserve holds", set(ASSETS)),
])
def test_keywords(title: str, assets: set[str]) -> None:
    assert {a for a in ASSETS if rule.KEYWORDS[a].search(title)} == assets


@pytest.mark.parametrize(("when", "closed"), [
    ("2027-01-08T17:54", False), ("2027-01-08T17:55", True), ("2027-01-10T22:04", True), ("2027-01-10T22:05", False), ("2027-07-09T16:55", True),
])
def test_weekend_follows_new_york_time(when: str, closed: bool) -> None:
    assert rule.weekend(int(datetime.fromisoformat(when + "+00:00").timestamp() * 1000)) is closed


@pytest.mark.parametrize(("change", "reason"), [
    ({}, ""), ({"lag_s": 900.0}, ""), ({"lag_s": 900.1}, "OLD"), ({"lag_s": -1.0}, "OLD"), ({"lag_s": None}, "NO_TIME"),
    ({"backlog": True}, "BACKLOG"), ({"dup_of": 0}, "REPEAT"),
])
def test_eligibility(change: dict[str, Any], reason: str) -> None:
    assert rule.ineligible({**ITEM, **change}) == reason
