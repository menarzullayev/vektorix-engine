"""Turtle 20/10 execution parity: the NautilusTrader strategy must write the reference's decision log, row for row.

Not a profitability test: nothing here computes or prints a performance figure, only whether two logs are equal.
"""

from __future__ import annotations

import itertools
import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("nautilus_trader")

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

from tests.unit.test_turtle_reference import (
    COST_CASES,
    COST_WALKS,
    H1,
    POLICY_WALKS,
    SPEC,
    attempt_ticks,
    blocked_except,
    cost_case,
    reversal_ticks,
    rising_series,
    ss49_row,
    stop_in_market_series,
    stop_through_a_signal,
    walk,
)
from vektorix.backtest import turtle_nautilus as tn
from vektorix.backtest import turtle_reference as tr

GOLD = tr.Spec(digits=3, contract_size=100.0)
H4 = 4 * H1
DATA = Path(r"<PROJECT_ROOT>\data")


def first_difference(got: tr.Log, want: tr.Log) -> str:
    """Empty when the logs are equal, else ONE differing row (never an aggregate)."""
    pairs: tuple[tuple[str, list[Any], list[Any]], ...] = (("event", got.events, want.events), ("bar", got.bars, want.bars))
    for name, a, b in pairs:
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            if name == "bar":
                same = x[:9] == y[:9] and x[10] == y[10] and (x[9] == y[9] or (np.isnan(x[9]) and np.isnan(y[9])) or abs(x[9] - y[9]) <= 1e-6)
            else:
                same = x == y
            if not same:
                return f"{name} #{i}: nautilus={x} reference={y}"
        if len(a) != len(b):
            return f"{name} count: nautilus={len(a)} reference={len(b)}"
    return ""


def assert_costs_equal(got: tr.Log, want: tr.Log) -> None:
    """One cost row per closed position; the integers exactly, the money within 1e-9."""
    assert len(got.costs) == len(want.costs), f"cost rows: nautilus={len(got.costs)} reference={len(want.costs)}"
    for n, (x, y) in enumerate(zip(got.costs, want.costs, strict=True)):
        assert x[:4] == y[:4] and abs(x[4] - y[4]) <= 1e-9 and abs(x[5] - y[5]) <= 1e-9, f"cost row #{n}: nautilus={x} reference={y}"


def assert_parity(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame: int, spec: tr.Spec, **kw: Any) -> tr.Log:
    want = tr.run(ts, ts, bid, ask, frame, spec, **kw)
    got = tn.run(ts, ts, bid, ask, frame, spec, **kw)
    assert got.events == want.events, first_difference(got, want)  # exact, tuple by tuple
    assert not first_difference(got, want)
    assert_costs_equal(got, want)
    return want


WALKS = [
    pytest.param({"bars": 600, "seed": 11}, id="plain"),
    pytest.param({"bars": 3000, "seed": 2}, id="reversals"),
    pytest.param({"bars": 400, "seed": 3, "drift": 0.6}, id="end-of-test"),
    pytest.param({"bars": 1500, "seed": 5}, id="stops-and-exits"),
    pytest.param({"bars": 1500, "seed": 182}, id="stop-and-entry-on-one-tick"),
    pytest.param({"bars": 1500, "seed": 202}, id="stop-and-entry-on-one-tick-b"),
    pytest.param({"bars": 1500, "seed": 36}, id="stop-on-an-exit-signal-tick"),
]


@pytest.mark.parametrize("kw", WALKS)
def test_log_equals_reference_on_synthetic_walks(kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    log = assert_parity(ts, bid, ask, H1, SPEC)
    assert any(e[2] == "ENTRY" for e in log.events)


def test_the_special_walks_really_contain_the_cases_they_are_named_after() -> None:
    def pairs(kw: dict[str, Any]) -> list[tuple[str, str]]:
        ts, bid, ask = walk(**kw)
        ev = tr.run(ts, ts, bid, ask, H1, SPEC).events
        return [(a[2] + ":" + a[7], b[2] + ":" + b[7]) for a, b in itertools.pairwise(ev) if a[0] == b[0]]

    assert ("EXIT:SL", "ENTRY:SIGNAL") in pairs({"bars": 1500, "seed": 182})
    assert ("EXIT:CHANNEL", "ENTRY:SIGNAL") in pairs({"bars": 3000, "seed": 2})
    ts, bid, ask = walk(bars=400, seed=3, drift=0.6)
    assert tr.run(ts, ts, bid, ask, H1, SPEC).events[-1][7] == "END_OF_TEST"
    ts, bid, ask = walk(bars=1500, seed=36)
    log = tr.run(ts, ts, bid, ask, H1, SPEC)
    signal_of = {b[0]: b[10] for b in log.bars}
    stops_on_bar_open = [e for e in log.events if e[7] == "SL" and e[0] % 40 == 0]  # walk(): 40 ticks per bar
    assert any("X" in signal_of[int(ts[e[0]]) // H1 * H1 - H1] for e in stops_on_bar_open), "exit signal of the bar the stop shares a tick with"


def test_ss43_signal_formed_with_a_position_open_is_ignored_when_the_stop_closes_it() -> None:
    ts, bid, ask, k = stop_through_a_signal()
    log = assert_parity(ts, bid, ask, H1, SPEC)
    assert [(e[2], e[7]) for e in log.events if e[0] == k] == [("EXIT", "SL")], "no entry and no SKIP on the stop tick"


@pytest.mark.parametrize("kw", [{"bars": 1500, "seed": 5}, {"bars": 3000, "seed": 2}])
def test_warm_up_data_blocks_entries_only(kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    log = assert_parity(ts, bid, ask, H1, SPEC, trade_from=len(ts) // 2)
    assert any(e[7] == "WARMUP_DATA" for e in log.events)


def test_gaps_block_a_fixed_subset_of_ticks() -> None:
    ts, bid, ask = walk(bars=3000, seed=2)
    blocked: Callable[[int, int], bool] = lambda a, b: (b // 3_600_000) % 7 == 0  # noqa: E731
    log = assert_parity(ts, bid, ask, H1, SPEC, in_gap=blocked)
    reasons = {e[7] for e in log.events if e[2] == "SKIP"}
    assert "SKIPPED_BLOCKED:gap" in reasons
    assert any(e[2] == "ENTRY" for e in log.events)


@pytest.mark.parametrize("kw", COST_WALKS)
@pytest.mark.parametrize("case", list(COST_CASES))
def test_costs_book_like_the_reference(case: str, kw: dict[str, Any]) -> None:
    ts, bid, ask, spec, scn, costs = cost_case(case, kw)
    want = tr.run(ts, ts, bid, ask, H1, spec, costs=costs)
    got = tn.run(ts, ts, bid, ask, H1, spec, costs=costs)
    assert got.events == want.events, first_difference(got, want)
    assert not first_difference(got, want)
    assert_costs_equal(got, want)
    assert len(got.costs) >= 10 and max(r[3] for r in got.costs) >= 3, "the walk trades and spans a Wednesday rollover"
    assert scn.name  # the scenario is the one the case names


def test_zero_costs_equal_no_costs_in_nautilus() -> None:
    ts, bid, ask = walk(bars=1500, seed=5)
    from vektorix.backtest import costs as cm

    a, b = tn.run(ts, ts, bid, ask, H1, SPEC), tn.run(ts, ts, bid, ask, H1, SPEC, costs=cm.ZERO)
    assert a.events == b.events and repr(a.bars) == repr(b.bars)
    assert a.costs == b.costs == [(e[0], 0, 0, 0, 0.0, 0.0) for e in a.events if e[2] == "EXIT"]


def test_three_digit_gold_like_instrument() -> None:
    ts, bid5, _ = walk(bars=1500, seed=5)
    bid = 1_200_000 + (bid5 - 110_000) * 15  # 3 digits: 0.001 per point, prices around 1 200.000
    ask = bid + 160
    log = assert_parity(ts, bid, ask, H1, GOLD)
    assert len([e for e in log.events if e[2] == "ENTRY"]) >= 10


def test_small_account_skips_for_size_like_the_reference() -> None:
    ts, bid, ask = walk(bars=800, seed=5)
    poor = tr.Spec(digits=5, contract_size=100_000.0, start_balance=5.0)
    log = assert_parity(ts, bid, ask, H1, poor)
    assert {e[7] for e in log.events} == {"SKIPPED_SIZE"}
    tight = tr.Spec(digits=5, contract_size=100_000.0, leverage=0.5)
    assert "SKIPPED_MARGIN" in {e[7] for e in assert_parity(ts, bid, ask, H1, tight).events}


def test_a_stop_already_in_the_market_is_skipped_and_never_reaches_the_engine() -> None:
    ts, bid, _ = walk(bars=1500, seed=5)
    ask = bid + 100_000  # spread far wider than any 2 x ATR stop: SS-49 skips every entry (before, the engine rejected the stop)
    log = assert_parity(ts, bid, ask, H1, SPEC)
    skips = [e for e in log.events if e[2] == "SKIP"]
    assert skips and len(skips) == len(log.events), "only skips: no entry, no exit"
    assert {e[7] for e in skips} == {"SKIPPED_BEYOND_LEVEL"} and all(e[5] > 0 and e[6] == 0 for e in skips), "stop level logged, 0 steps"
    assert not log.costs


def test_engine_rejection_still_raises_instead_of_being_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    ts, bid, ask = walk(bars=1500, seed=5)
    monkeypatch.setattr(tn, "QUOTE_SIZE", Quantity.from_int(1))  # a quote too thin for any order: the engine fills it partially
    with pytest.raises(tn.EngineRejection):
        tn.run(ts, ts, bid, ask, H1, SPEC)


@pytest.mark.parametrize("side", ["L", "S"])
def test_ss49_stop_already_reached_on_the_entry_tick_is_skipped_like_the_reference(side: str) -> None:
    ts, bid, ask, k, distance = stop_in_market_series(side)
    wide = ask.copy()
    wide[k] = bid[k] + distance  # long: bid == stop; short: ask == stop
    log = assert_parity(ts, bid, wide, H1, SPEC)
    assert [e for e in log.events if e[0] == k] == [ss49_row(side, ts, bid, wide, k, distance)]
    near = ask.copy()
    near[k] = bid[k] + distance - 1  # the stop one point further away: still enters
    log = assert_parity(ts, bid, near, H1, SPEC)
    assert [(e[2], e[3], e[7]) for e in log.events if e[0] == k] == [("ENTRY", side, "SIGNAL")]


def test_a_lot_step_that_is_not_a_whole_number_of_units_is_refused() -> None:
    with pytest.raises(ValueError, match="whole number of units"):
        tn.make_instrument(tr.Spec(digits=5, contract_size=100.0, lot_step=0.001 / 3))


# --- the engine behaviour the strategy relies on, measured ---------------------------------------------------------


class _Probe(Strategy):  # type: ignore[misc]
    """Buys at tick 2 and binds a stop to the position; at tick 6 it sends one more market order."""

    def __init__(self, inst: Any) -> None:
        super().__init__(StrategyConfig(strategy_id="PROBE-001"))
        self.inst, self.n = inst, 0
        self.seen: list[tuple[Any, ...]] = []

    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_quote_tick(self, tick: Any) -> None:
        self.seen.append(("tick", self.n, tick.bid_price.as_double()))
        if self.n == 2:
            self.submit_order(self.order_factory.market(self.inst.id, OrderSide.BUY, Quantity.from_int(1000)))
        if self.n == 6:
            self.submit_order(self.order_factory.market(self.inst.id, OrderSide.BUY, Quantity.from_int(2000)))
        self.n += 1

    def on_order_filled(self, event: Any) -> None:
        self.seen.append(("fill", self.n - 1, float(event.last_px), int(event.last_qty)))  # n-1: last tick DELIVERED
        if int(event.last_qty) == 1000 and event.order_side == OrderSide.BUY:
            stop = self.order_factory.stop_market(self.inst.id, OrderSide.SELL, event.last_qty, Price(0.99990, 5), reduce_only=True)
            self.submit_order(stop, position_id=event.position_id)


def test_measured_engine_order_stop_fills_before_on_quote_tick_and_market_fills_on_the_same_tick() -> None:
    # tick:  0       1       2       3       4      5      6       7
    bids = [100000, 100000, 100000, 100000, 99985, 99985, 99985, 99985]  # tick 4 gaps through the stop at 99990
    bid = np.array(bids, dtype=np.int64)
    ask = bid + 8
    ts = 1_000_000_000_000 + np.arange(len(bid), dtype=np.int64) * 1000
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=tn.VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(tn.ACCOUNT_USD, USD)])
    inst = tn.make_instrument(SPEC)
    engine.add_instrument(inst)
    engine.add_data(tn.make_ticks(inst, ts, bid, ask, 5))
    probe = _Probe(inst)
    engine.add_strategy(probe)
    engine.run()
    engine.dispose()
    seen = probe.seen
    # a market order sent in on_quote_tick(2) is filled on tick 2 (at the ask), after that callback returned
    assert seen.index(("fill", 2, 1.00008, 1000)) == seen.index(("tick", 2, 1.0)) + 1
    # the stop is filled BEFORE on_quote_tick of the tick that triggers it (tick 4), at that tick's bid (the gap price)
    stop_fill = ("fill", 3, 0.99985, 1000)  # booked while tick 3 is the last one delivered
    assert seen.index(stop_fill) == seen.index(("tick", 4, 0.99985)) - 1
    # and again for a market order sent in the last ticks: it is filled on the tick that sent it
    assert seen.index(("fill", 6, 0.99993, 2000)) == seen.index(("tick", 6, 0.99985)) + 1


# --- real data ----------------------------------------------------------------------------------------------------


def _month(month: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    path = DATA / "curated" / "exness" / "EURUSD" / f"{month}.parquet"
    if not path.exists():
        pytest.skip(f"missing {path}")
    t = pq.read_table(path, columns=["ts", "bid_i", "ask_i"])
    return (t.column("ts").cast(pa.int64()).to_numpy().astype(np.int64), t.column("bid_i").to_numpy().astype(np.int64),
            t.column("ask_i").to_numpy().astype(np.int64))


def test_real_eurusd_h4_september_warm_up_and_october_test_month() -> None:
    gaps = DATA / "reports" / "gaps_catalog.json"
    if not gaps.exists():
        pytest.skip(f"missing {gaps}")
    from vektorix.backtest.data_policy import GapIndex

    in_gap = GapIndex.from_catalog(json.loads(gaps.read_text(encoding="utf-8")), "EURUSD").in_gap
    t9, b9, a9 = _month("2017-09")
    t10, b10, a10 = _month("2017-10")
    ts, bid, ask = np.concatenate([t9, t10]), np.concatenate([b9, b10]), np.concatenate([a9, a10])
    spec = tr.Spec(digits=5, contract_size=100_000.0)
    want = tr.run(ts, ts, bid, ask, H4, spec, trade_from=len(t9), in_gap=in_gap)
    assert any(e[2] == "ENTRY" for e in want.events), "the month must trade for the comparison to mean anything"
    started = time.perf_counter()
    got = tn.run(ts, ts, bid, ask, H4, spec, trade_from=len(t9), in_gap=in_gap)
    print(f"nautilus replay of {len(ts)} ticks took {time.perf_counter() - started:.0f} s")  # timing only
    assert got.events == want.events, first_difference(got, want)
    assert not first_difference(got, want)


# --- data policy (SS-35, 7.6): the Nautilus log equals the reference log under ``blocked`` --------------------------------


def policy_log(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, blocked: np.ndarray | None, **kw: Any) -> tr.Log:
    """The reference log, after asserting that Nautilus writes exactly the same events, bars and costs."""
    return assert_parity(ts, bid, ask, H1, SPEC, blocked=blocked, **kw)


@pytest.mark.parametrize("kw", POLICY_WALKS)
def test_policy_p0_none_and_all_zero_equal_a_run_without_the_parameter_in_nautilus(kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    plain = tn.run(ts, ts, bid, ask, H1, SPEC)
    for blocked in (None, np.zeros(len(ts), dtype=np.uint8)):
        got = tn.run(ts, ts, bid, ask, H1, SPEC, blocked=blocked)
        assert got.events == plain.events and repr(got.bars) == repr(plain.bars) and got.costs == plain.costs
    assert plain.events == tr.run(ts, ts, bid, ask, H1, SPEC).events


@pytest.mark.parametrize("side", ["L", "S"])
def test_policy_refused_entry_tick_is_a_skip_like_the_reference(side: str) -> None:
    ts, bid, ask, k, _ = stop_in_market_series(side)
    for code in (1, 2, 3):
        blocked = np.zeros(len(ts), dtype=np.uint8)
        blocked[k] = code
        log = policy_log(ts, bid, ask, blocked)
        fill = int(ask[k]) if side == "L" else int(bid[k])
        assert [e for e in log.events if e[0] == k] == [(k, int(ts[k]), "SKIP", side, fill, 0, 0, f"SKIPPED_BLOCKED:P{code}")]
        assert not [e for e in log.events if k < e[0] < k + 4]


def test_policy_exits_on_refused_ticks_still_happen_in_nautilus() -> None:
    seen: set[str] = set()
    for kw in POLICY_WALKS:
        ts, bid, ask = walk(**kw)
        base = tr.run(ts, ts, bid, ask, H1, SPEC)
        blocked = blocked_except(len(ts), attempt_ticks(base))
        log = policy_log(ts, bid, ask, blocked)
        assert log.events == base.events and log.costs == base.costs
        seen |= {e[7] for e in log.events if e[2] == "EXIT" and blocked[e[0]] != 0}
    assert {"SL", "CHANNEL", "END_OF_TEST"} <= seen, seen


def test_policy_reason_order_in_nautilus() -> None:
    ts, bid, ask = walk(bars=1500, seed=5)
    ones = np.ones(len(ts), dtype=np.uint8)
    gapped = policy_log(ts, bid, ask, ones, in_gap=lambda a, b: True)
    assert gapped.events and {e[7] for e in gapped.events} == {"SKIPPED_BLOCKED:gap"}
    cut = len(ts) // 2
    held = policy_log(ts, bid, ask, ones, trade_from=cut)
    assert {e[7] for e in held.events if e[0] < cut} == {"WARMUP_DATA"}
    assert {e[7] for e in held.events if e[0] >= cut} == {"SKIPPED_BLOCKED:P1"}
    ts, bid, ask = rising_series(extra=1)
    last = policy_log(ts, bid, ask, np.ones(len(ts), dtype=np.uint8)).events[-1]
    assert (last[0], last[2], last[7]) == (len(ts) - 1, "SKIP", "LAST_TICK")
    ts, bid, ask, k, distance = stop_in_market_series("L")
    wide = ask.copy()
    wide[k] = bid[k] + distance
    blocked = np.zeros(len(ts), dtype=np.uint8)
    blocked[k] = 2
    log = policy_log(ts, bid, wide, blocked)
    assert [e[7] for e in log.events if e[0] == k] == ["SKIPPED_BLOCKED:P2"]


@pytest.mark.parametrize("kw", [{"bars": 3000, "seed": 2}, {"bars": 1500, "seed": 182}], ids=["channel-reversal", "stop-first-reversal"])
def test_policy_reversal_exit_runs_and_entry_is_refused_in_nautilus(kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    base = tr.run(ts, ts, bid, ask, H1, SPEC)
    k, _ = reversal_ticks(kw)[0]
    blocked = np.zeros(len(ts), dtype=np.uint8)
    blocked[k] = 3
    log = policy_log(ts, bid, ask, blocked)
    exit_row, entry_row = (e for e in base.events if e[0] == k)
    assert [e for e in log.events if e[0] == k] == [exit_row, (k, int(ts[k]), "SKIP", entry_row[3], entry_row[4], 0, 0, "SKIPPED_BLOCKED:P3")]


@pytest.mark.parametrize("seed", [2, 5, 11])
def test_policy_random_blocked_array_gives_the_reference_log(seed: int) -> None:
    ts, bid, ask = walk(bars=3000, seed=seed)
    rng = np.random.default_rng(100 + seed)
    blocked = (rng.random(len(ts)) < 0.5).astype(np.uint8) * rng.integers(1, 4, len(ts)).astype(np.uint8)
    log = policy_log(ts, bid, ask, blocked)
    refused = [e for e in log.events if e[7].startswith("SKIPPED_BLOCKED:P")]
    assert len(refused) >= 3 and len([e for e in log.events if e[2] == "ENTRY"]) >= 3, (len(refused), seed)
    assert all(e[7] == f"SKIPPED_BLOCKED:P{blocked[e[0]]}" for e in refused)


# --- chunked feeding (``nautilus_feed.run_chunked``): the log must not depend on the chunk size --------------------------


def log_key(log: tr.Log) -> tuple[str, str, str]:
    """Exact comparison including NaN and float bits (``repr`` of every row)."""
    return repr(log.events), repr(log.bars), repr(log.costs)


@pytest.mark.parametrize("kw", [{"bars": 3000, "seed": 2}, {"bars": 1500, "seed": 5}], ids=["seed2", "seed5"])
def test_chunk_size_does_not_change_the_log_also_with_costs_and_a_blocked_array(kw: dict[str, Any]) -> None:
    ts, bid, ask, spec, _, costs = cost_case("ss06b-two-sided-swap", kw)
    rng = np.random.default_rng(kw["seed"] + 100)
    flags = np.where(rng.random(len(ts)) < 0.45, rng.integers(1, 4, len(ts)), 0).astype(np.uint8)
    cases: dict[str, dict[str, Any]] = {"plain": {}, "costs": {"costs": costs}, "blocked": {"blocked": flags}, "both": {"costs": costs, "blocked": flags}}
    for label, extra in cases.items():
        base = tn.run(ts, ts, bid, ask, H1, spec, **extra)  # default chunk: every tick of the walk in one chunk
        assert any(e[2] == "ENTRY" for e in base.events), label
        if "costs" in extra:
            assert any(r[1] != 0 for r in base.costs), label
        if "blocked" in extra:
            assert any(e[7].startswith("SKIPPED_BLOCKED:P") for e in base.events), label
        for chunk in (997, 10_000):
            assert log_key(tn.run(ts, ts, bid, ask, H1, spec, chunk_ticks=chunk, **extra)) == log_key(base), (label, chunk)
        want = tr.run(ts, ts, bid, ask, H1, spec, **extra)
        assert base.events == want.events, (label, first_difference(base, want))  # and the chunked log is still the reference's
