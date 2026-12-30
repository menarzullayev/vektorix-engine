from __future__ import annotations

import ast
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Any

import numpy as np
import pytest

from vektorix.adapters.mt5.news_prices import Mt5Prices, ServerClock, measure_clock
from vektorix.adapters.news import decide as process
from vektorix.adapters.news.decide import Decider, report
from vektorix.adapters.news.journal import Journal, Mirror, follow, read
from vektorix.adapters.news.rule import ASSETS, HOUR_MS, UpTo
from vektorix.adapters.news.version import version

pytestmark = pytest.mark.unit
REPO = Path(__file__).resolve().parents[2]


class FakeMt5:
    """Terminal with quotes for ever. Prices after ``now`` are ``future``; the largest time ever asked for is kept."""

    COPY_TICKS_INFO, TIMEFRAME_H1 = 1, 16385

    def __init__(self, now_ms: int, future: float, zone_ms: int = 7_200_000) -> None:
        self.now_ms, self.future, self.zone, self.asked = now_ms, future, zone_ms, 0

    def _price(self, server_ms: int) -> float:
        return self.future if server_ms - self.zone > self.now_ms else 100 + 0.5 * (server_ms - self.zone > self.now_ms - 100_000)

    def copy_ticks_range(self, _asset: str, a: int, b: int, _flags: int) -> Any:
        self.asked = max(self.asked, b * 1000 - self.zone)
        rows = [(ms, self._price(ms), self._price(ms) + 0.0001) for ms in range(a * 1000, b * 1000 + 1, 1000)]
        return np.array(rows, dtype=[("time_msc", "i8"), ("bid", "f8"), ("ask", "f8")])

    def copy_rates_range(self, _asset: str, _frame: int, a: int, b: int) -> Any:
        self.asked = max(self.asked, b * 1000 - self.zone + HOUR_MS)
        rows = [(t, 100.5, 99.5, 100.0) for t in range(-(-a // 3600) * 3600, b + 1, 3600)]
        return np.array(rows, dtype=[("time", "i8"), ("high", "f8"), ("low", "f8"), ("close", "f8")])


class World:
    """News computer (its journal), this computer (``Decider``) and one clock."""

    def __init__(self, folder: Path, future: float = 1e9) -> None:
        self.folder, self.future = folder, future
        self.t = datetime.now(UTC)
        self.news = Journal(folder / "roompc")
        self.news.append("start", {"version": version(), "ai": True, "utc_minus_local_s": 0.0})
        self.start()

    def start(self) -> None:
        self.d = Decider(self.folder / "nsn", now=lambda: self.t)
        self.terminals: list[FakeMt5] = []

    def item(self, title: str = "Fed cuts rates", relevant: bool = True, answer: bool = True, novelty: str = "new") -> int:
        seq = int(self.news.append("item", {
            "source": "fed", "guid": title, "title": title, "summary": "", "link": "", "published": (self.t - timedelta(seconds=30)).isoformat(),
            "first_seen": self.t.isoformat(), "lag_s": 30.0, "backlog": False, "dup_of": None,
        })["seq"])
        if answer:
            self.news.append("triage", {"item": seq, "answer": {"relevant": relevant, "kind": "policy"}, "cost_usd": 0.01})
            if relevant:
                effects = [{"asset": a, "direction": "down", "strength": "medium", "confidence": 70} for a in ASSETS]
                self.news.append("analysis", {"item": seq, "answer": {"novelty": novelty, "effects": effects, "reason": ""}, "cost_usd": 0.02})
        return seq

    def wait(self, seconds: float, server_ahead_ms: int = 50, clocks: bool = True) -> None:
        self.t += timedelta(seconds=seconds)
        for line in (x for p in sorted((self.folder / "roompc").glob("*.jsonl")) for x in p.read_bytes().splitlines()):
            if json.loads(line)["seq"] > self.d.mirror.seq:
                self.d.receive(line)
        if clocks:
            terminal = FakeMt5(int(self.t.timestamp() * 1000), self.future, 7_200_000 + server_ahead_ms)
            self.terminals.append(terminal)
            clock = ServerClock(7_200_000, server_ahead_ms)
            self.d.local_clock, self.d.server = (self.t, 0.1), (self.t, clock, Mt5Prices(terminal, clock))
            self.d.news_clock = (self.t, 0.0)
        self.d.step()

    def decisions(self) -> list[dict[str, Any]]:
        return [r["data"] for r in read(self.folder / "nsn" / "decisions") if r["type"] == "decision"]


def test_the_decision_waits_for_its_time_and_is_written_once(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.item()
    w.wait(121)
    assert w.decisions() == []
    w.wait(1.5)
    w.wait(5)
    (d,) = w.decisions()
    assert d["skip"] == "" and d["count_only"] is True and d["version"] == version()
    assert d["assets"]["EURUSD"]["agent"]["side"] == -1 and d["assets"]["EURUSD"]["rule"]["side"] == 1
    assert d["clocks"] == {"news": 0.0, "local": 0.1, "server": 0.05}


# --- the price after a decision
def test_nothing_after_the_decision_is_asked_for_or_changes_it(tmp_path: Path) -> None:
    found = []
    for n, future in enumerate((1e9, 0.0)):
        w = World(tmp_path / str(n), future)
        w.item()
        w.wait(123)
        (d,) = w.decisions()
        assert 0 < w.terminals[-1].asked <= d["at_ms"]
        w.wait(4 * 3600, clocks=False)  # the holding time passes: no further request, no further record
        assert len(w.decisions()) == 1 and w.d.server and w.terminals[-1].asked <= d["at_ms"]
        found.append(d["assets"])
    assert found[0] == found[1]


def test_the_journal_has_no_field_for_a_result(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.item()
    w.wait(123)
    assert {r["type"] for r in read(tmp_path / "nsn" / "decisions")} == {"start", "decision"}
    assert set(w.decisions()[0]["assets"]["XAUUSD"]) == {"bid", "ask", "quote_ms", "spread_points", "atr", "stop_distance", "move_atr", "agent", "rule"}


def test_prices_are_read_in_one_place_and_only_through_the_guard() -> None:
    """The terminal's price functions appear only in news_prices.py, and decide.py hands prices on only inside ``UpTo``."""
    users = []
    for path in [*(REPO / "vektorix" / "adapters" / "news").glob("*.py"), REPO / "vektorix" / "adapters" / "mt5" / "news_prices.py"]:
        names = {n.attr for n in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(n, ast.Attribute)}
        if {x for x in names if x.startswith("copy_") or x == "symbol_info_tick"}:
            users.append(path.name)
        assert not {x for x in names if x.startswith(("order_", "positions_"))}, path.name
    assert users == ["news_prices.py"]
    source = (REPO / "vektorix" / "adapters" / "news" / "decide.py").read_text("utf-8")
    assert source.count("self.server[2]") == 1 and 'UpTo(self.server[2], data["at_ms"])' in source


def test_mt5_prices_never_reach_past_the_limit() -> None:
    for ms in range(1_798_600_000_000, 1_798_600_000_000 + 2 * HOUR_MS, 1_234_567):
        terminal = FakeMt5(ms, 1e9, 7_200_050)
        prices = UpTo(Mt5Prices(terminal, ServerClock(7_200_000, 50)), ms)
        ticks, bars = prices.ticks("EURUSD", ms - 5000, ms), prices.hours("EURUSD", ms, 15)
        assert terminal.asked <= ms and ms - 1000 <= ticks[-1].ms <= ms
        assert len(bars) == 15 and ms - 2 * HOUR_MS < bars[-1].open_ms <= ms - HOUR_MS


# --- skipped for both sides
def test_reasons_to_skip_both_sides(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.item("Fed one", answer=False)
    w.wait(123)
    w.item("Fed two")
    w.wait(123, server_ahead_ms=2500)
    w.item("Fed three")
    w.wait(200)
    w.item("Fed four")
    w.wait(123, clocks=False)
    assert [d["skip"] for d in w.decisions()] == ["NO_AI_ANSWER", "CLOCK", "MISSED", ""]
    w.item("Fed five")
    w.wait(130, clocks=False)
    w.t += timedelta(seconds=600)
    assert all("assets" not in d for d in w.decisions() if d["skip"])


def test_an_answer_written_after_the_deadline_does_not_count(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.t -= timedelta(seconds=121)  # seen 121 s ago, the answer is written now
    w.start()
    w.item()
    w.wait(123)
    assert [d["skip"] for d in w.decisions()] == ["NO_AI_ANSWER"]


def test_different_code_on_the_two_computers_stops_decisions(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.news.append("start", {"version": "other", "ai": True, "utc_minus_local_s": 0.0})
    w.item()
    w.wait(123)
    assert [d["skip"] for d in w.decisions()] == ["VERSION"]


def test_one_position_per_side_and_instrument_also_after_a_restart(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.item("Fed cuts rates")
    w.wait(123)
    w.start()
    w.item("Fed cuts rates again today")
    w.wait(123)
    assert [d["assets"]["EURUSD"]["agent"]["reason"] for d in w.decisions()] == ["", "OPEN_POSITION"]
    w.t += timedelta(hours=4)
    w.item("Fed speaks", novelty="update")
    w.wait(123)
    assert w.decisions()[-1]["assets"]["EURUSD"]["agent"]["reason"] == "NOT_NEW"


def test_items_that_came_while_this_computer_was_off_are_counted_as_missed(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.item("Fed one")
    w.wait(123)
    w.item("Fed two")
    w.t += timedelta(hours=1)
    w.start()
    w.wait(1)
    assert [d["skip"] for d in w.decisions()] == ["", "MISSED"]


def test_report_shows_counts_and_no_direction(tmp_path: Path) -> None:
    w = World(tmp_path)
    w.item()
    w.wait(123)
    text = report(tmp_path / "nsn")
    assert "agent EURUSD 1" in text and "AI: $0.03" in text and "two full weeks" in text
    assert not any(word in text.lower() for word in ("up", "down", "buy", "sell", "long", "short", "-1"))


def test_report_shows_when_the_calendar_stood_still(tmp_path: Path) -> None:
    w = World(tmp_path)
    for state in ("ok", "ok", "ok", "STOPPED"):
        w.d.journal.append("heartbeat", {"calendar": state})
    w.d.journal.append("calendar", {"guid": "a", "title": "", "sent": True, "mt5_delay_s": 10.0, "gather_s": 8.0})
    w.d.journal.append("calendar", {"guid": "b", "title": "", "sent": True, "mt5_delay_s": 30.0, "gather_s": 9.0})
    w.d.journal.append("calendar", {"guid": "c", "title": "", "sent": False, "mt5_delay_s": 20.0, "gather_s": 60.0})
    w.news.append("item", {"source": "mt5_calendar", "guid": "a", "backlog": True})
    w.wait(1)
    text = report(tmp_path / "nsn")
    assert "calendar: working 75% of the time, problems {'STOPPED': '25%'}, reports 3, not sent 1, sent but not arrived 1" in text
    assert "calendar delay: MT5 median 20 s, worst 30 s; gathering median 9 s, worst 60 s" in text


# --- clock and copy
def test_measure_clock() -> None:
    t = [1_000_000_000.0]

    def terminal(offset: float, moving: bool = True) -> NS:
        return NS(symbol_info_tick=lambda _a: NS(time_msc=int(t[0] // 500 * 500 + offset) if moving else 5))

    def sleep(s: float) -> None:
        t[0] += s * 1000

    got = measure_clock(terminal(7_200_300), 5, lambda: t[0], sleep)
    assert got is not None and got.zone_ms == 7_200_000 and 280 <= got.ahead_ms <= 300
    assert measure_clock(terminal(0, moving=False), 5, lambda: t[0], sleep) is None
    assert measure_clock(NS(symbol_info_tick=lambda _a: None), 1, lambda: t[0], sleep) is None


def test_follow_and_mirror_make_an_exact_copy(tmp_path: Path) -> None:
    j = Journal(tmp_path / "a")
    for n in range(3):
        j.append("n", {"n": n})
    done = iter([False, True])
    lines = list(follow(tmp_path / "a", 0, stop=lambda: next(done), pause_s=0))
    assert [json.loads(x)["seq"] for x in lines] == [1, 2]
    m = Mirror(tmp_path / "b")
    with pytest.raises(ValueError):
        m.add(lines[0])  # record 0 is missing
    source = next((tmp_path / "a").glob("*.jsonl")).read_bytes()
    for line in source.splitlines():
        m.add(line)
    assert next((tmp_path / "b").glob("*.jsonl")).read_bytes() == source
    assert Mirror(tmp_path / "b").head == j.head
    with pytest.raises(ValueError):
        m.add(source.splitlines()[-1].replace(b'"n":2', b'"n":3'))


def test_count_only_is_the_only_mode() -> None:
    assert "count_only" in Path(process.__file__).read_text("utf-8")
    assert not {"fill", "close", "mark", "result"} & {n for n in dir(process) if not n.startswith("_")}


