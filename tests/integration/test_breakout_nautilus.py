"""Breakout Targets execution parity: the NautilusTrader strategy must write the reference's decision log, row for row.

Not a profitability test: nothing here computes or prints a performance figure, only whether two logs are equal.
"""

from __future__ import annotations

import json
import math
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

from tests.unit.test_breakout_reference import (
    COST_CASES,
    COST_WALKS,
    FX_A,
    GOLD,
    H1,
    M15,
    SPEC,
    V1,
    V2,
    V3,
    attempt_ticks,
    blocked_at,
    blocked_except,
    cost_setup,
    first_entry,
    first_entry_of,
    stop_reached_and_one_point_farther,
    tweak,
    walk,
)
from vektorix.backtest import breakout_nautilus as bn
from vektorix.backtest import breakout_reference as br

DATA = Path(r"<PROJECT_ROOT>\data")
VARIANTS = [pytest.param(V1, id="tp1"), pytest.param(V2, id="tp2"), pytest.param(V3, id="tp3")]
FLOAT_COLUMNS = (5, 6, 7)  # atr, v1, v2


def _same_float(x: float, y: float) -> bool:
    return (np.isnan(x) and np.isnan(y)) or abs(x - y) <= 1e-6


def _same_cost_row(x: tuple[Any, ...], y: tuple[Any, ...]) -> bool:
    return x[:4] == y[:4] and abs(x[4] - y[4]) <= 1e-9 and abs(x[5] - y[5]) <= 1e-9


def first_difference(got: br.Log, want: br.Log) -> str:
    """Empty when the logs are equal, else ONE differing row (never an aggregate)."""
    for i, (x, y) in enumerate(zip(got.events, want.events, strict=False)):
        if x != y:
            return f"event #{i}: nautilus={x} reference={y}"
    if len(got.events) != len(want.events):
        return f"event count: nautilus={len(got.events)} reference={len(want.events)}"
    for i, (x, y) in enumerate(zip(got.bars, want.bars, strict=False)):
        same = all(_same_float(x[c], y[c]) if c in FLOAT_COLUMNS else x[c] == y[c] for c in range(len(br.BAR_COLUMNS)))
        if not same:
            col = next(c for c in range(len(br.BAR_COLUMNS)) if not (_same_float(x[c], y[c]) if c in FLOAT_COLUMNS else x[c] == y[c]))
            return f"bar #{i} column {br.BAR_COLUMNS[col]}: nautilus={x} reference={y}"
    if len(got.bars) != len(want.bars):
        return f"bar count: nautilus={len(got.bars)} reference={len(want.bars)}"
    for i, (x, y) in enumerate(zip(got.costs, want.costs, strict=False)):
        if not _same_cost_row(x, y):
            return f"cost row #{i}: nautilus={x} reference={y}"
    if len(got.costs) != len(want.costs):
        return f"cost row count: nautilus={len(got.costs)} reference={len(want.costs)}"
    return ""


def assert_parity(ticks: tuple[np.ndarray, np.ndarray, np.ndarray], frame: int, spec: br.Spec, variant: br.Variant, **kw: Any) -> br.Log:
    ts, bid, ask = ticks
    want = br.run(ts, ts, bid, ask, frame, spec, variant, **kw)
    got = bn.run(ts, ts, bid, ask, frame, spec, variant, **kw)
    assert got.events == want.events, first_difference(got, want)  # exact, tuple by tuple
    assert not first_difference(got, want)
    return want


# seeds chosen with a scan of the reference: entries, SL and TP exits, END_OF_TEST, signals ignored while a position
# is open, and levels that fire on the very tick that closes a bar (exit-on-bar-open), for every exit target
WALKS = [
    pytest.param({"bars": 3000, "seed": 1}, id="plain-sl-and-tp"),
    pytest.param({"bars": 3000, "seed": 11}, id="end-of-test-and-bar-open-exits"),
    pytest.param({"bars": 3000, "seed": 6}, id="end-of-test"),
    pytest.param({"bars": 1500, "seed": 18}, id="short-run"),
]


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("kw", WALKS)
def test_log_equals_reference_on_synthetic_walks(kw: dict[str, Any], variant: br.Variant) -> None:
    log = assert_parity(walk(**kw), H1, SPEC, variant)
    assert any(e[2] == "ENTRY" for e in log.events)


def test_the_walks_really_contain_the_cases_they_are_named_after() -> None:
    reasons: dict[int, set[str]] = {1: set(), 2: set(), 3: set()}
    bar_open_exits = ignored = 0
    for kw in (w.values[0] for w in WALKS):
        ticks = walk(**kw)
        ts = ticks[0]
        for v in (V1, V2, V3):
            log = br.run(ts, ts, ticks[1], ticks[2], H1, SPEC, v)
            reasons[v.exit_target] |= {e[7] for e in log.events if e[2] == "EXIT"}
            bar_open_exits += sum(1 for e in log.events if e[2] == "EXIT" and e[0] > 0 and ts[e[0] - 1] // H1 != ts[e[0]] // H1)
            ignored += sum(1 for b in log.bars if b[18] != "" and b[19] == "")
    for target, seen in reasons.items():
        assert seen == {"SL", "TP", "END_OF_TEST"}, (target, seen)
    assert bar_open_exits > 0 and ignored > 0


@pytest.mark.parametrize("variant", VARIANTS)
def test_m15_frame(variant: br.Variant) -> None:
    log = assert_parity(walk(bars=1500, seed=5), M15, SPEC, variant)
    assert any(e[2] == "ENTRY" for e in log.events)
    assert len(log.bars) == 5999


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("kw", [{"bars": 3000, "seed": 1}, {"bars": 3000, "seed": 11}])
def test_warm_up_data_blocks_entries_only(kw: dict[str, Any], variant: br.Variant) -> None:
    ticks = walk(**kw)
    log = assert_parity(ticks, H1, SPEC, variant, trade_from=len(ticks[0]) // 2)
    assert any(e[7] == "WARMUP_DATA" for e in log.events) and any(e[2] == "ENTRY" for e in log.events)


@pytest.mark.parametrize("variant", VARIANTS)
def test_gaps_block_a_fixed_subset_of_ticks(variant: br.Variant) -> None:
    blocked: Callable[[int, int], bool] = lambda a, b: (b // 3_600_000) % 7 == 0  # noqa: E731
    log = assert_parity(walk(bars=3000, seed=11), H1, SPEC, variant, in_gap=blocked)
    assert "SKIPPED_BLOCKED:gap" in {e[7] for e in log.events if e[2] == "SKIP"}
    assert any(e[2] == "ENTRY" for e in log.events)


@pytest.mark.parametrize("variant", VARIANTS)
def test_three_digit_gold_like_instrument(variant: br.Variant) -> None:
    ts, bid5, _ = walk(bars=3000, seed=11)
    bid = 1_500_000 + (bid5 - 110_000) * 15  # 3 digits: 0.001 per point, prices around 1 500.000
    ask = bid + 160
    log = assert_parity((ts, bid, ask), H1, GOLD, variant)
    assert len([e for e in log.events if e[2] == "ENTRY"]) >= 5
    assert min(e[4] for e in log.events) > 1_000_000


def test_small_account_skips_for_size_and_margin_like_the_reference() -> None:
    ticks = walk(bars=3000, seed=11)
    poor = br.Spec(digits=5, contract_size=100_000.0, start_balance=5.0)
    assert {e[7] for e in assert_parity(ticks, H1, poor, V1).events} == {"SKIPPED_SIZE"}
    tight = br.Spec(digits=5, contract_size=100_000.0, leverage=0.5)
    assert "SKIPPED_MARGIN" in {e[7] for e in assert_parity(ticks, H1, tight, V1).events}
    capped = br.Spec(digits=5, contract_size=100_000.0, lot_max=0.05)
    assert max(e[6] for e in assert_parity(ticks, H1, capped, V2).events if e[2] == "ENTRY") == 5


def test_entry_on_the_last_tick_is_skipped_like_the_reference() -> None:
    ticks = walk(bars=3000, seed=11)
    ts = ticks[0]
    i = first_entry(br.run(ts, ts, ticks[1], ticks[2], H1, SPEC, V1))[0]
    cut = (ticks[0][:i + 1], ticks[1][:i + 1], ticks[2][:i + 1])
    log = assert_parity(cut, H1, SPEC, V1)
    assert log.events[-1][2] == "SKIP" and log.events[-1][7] == "LAST_TICK"


def test_skipped_beyond_level_like_the_reference() -> None:
    ticks = walk(bars=3000, seed=11)
    e = first_entry(br.run(ticks[0], ticks[0], ticks[1], ticks[2], H1, SPEC, V1))
    i, side, stop = e[0], e[3], e[5]
    worse = tweak(ticks, i, ask=stop) if side == "L" else tweak(ticks, i, bid=stop)  # fill at the stop level
    crossed = tweak(ticks, i, bid=e[4] + 1_000_000) if side == "L" else tweak(ticks, i, ask=e[4] - 1_000_000)  # target already reached
    for t in (worse, crossed):
        log = assert_parity(t, H1, SPEC, V1)
        assert [x[7] for x in log.events if x[0] == i] == ["SKIPPED_BEYOND_LEVEL"]


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("target", ["TP", "SL"])
def test_a_quote_that_jumps_over_a_level_fills_the_limit_at_its_level_and_the_stop_at_the_tick(variant: br.Variant, target: str) -> None:
    ticks = walk(bars=3000, seed=11)
    e = first_entry(br.run(ticks[0], ticks[0], ticks[1], ticks[2], H1, SPEC, variant))
    i, side, stop, tp = e[0], e[3], e[5], e[8]
    level = tp if target == "TP" else stop
    beyond = level + 500 if (side == "L") == (target == "TP") else level - 500
    t = tweak(ticks, i + 1, bid=beyond, ask=beyond + 8) if side == "L" else tweak(ticks, i + 1, ask=beyond, bid=beyond - 8)
    log = assert_parity(t, H1, SPEC, variant)
    x = next(v for v in log.events if v[2] == "EXIT")
    assert x[0] == i + 1 and x[7] == target
    assert x[4] == (level if target == "TP" else beyond), "TP at its level (SS-38), SL at the tick price"


@pytest.mark.parametrize("target", ["TP", "SL"])
def test_a_level_fires_on_the_touching_tick_and_not_one_point_before(target: str) -> None:
    ticks = walk(bars=3000, seed=11)
    e = first_entry(br.run(ticks[0], ticks[0], ticks[1], ticks[2], H1, SPEC, V2))
    i, side, stop, tp = e[0], e[3], e[5], e[8]
    level = tp if target == "TP" else stop
    toward_entry = -1 if (side == "L") == (target == "TP") else 1
    for px, fires in ((level, True), (level + toward_entry, False)):
        t = tweak(ticks, i + 1, bid=px, ask=px + 8) if side == "L" else tweak(ticks, i + 1, ask=px, bid=px - 8)
        log = assert_parity(t, H1, SPEC, V2)
        first_exit = next((v for v in log.events if v[2] == "EXIT"), None)
        assert first_exit is not None
        assert (first_exit[0] == i + 1 and first_exit[7] == target) == fires


def test_a_stop_already_in_the_market_is_skipped_so_the_engine_has_nothing_to_reject() -> None:
    """Before SS-49 this spread made Nautilus refuse a short's buy stop (the ask is beyond it) and ``run`` raised."""
    ts, bid, _ = walk(bars=3000, seed=11)
    ask = bid + 100_000  # spread far wider than any 5 x ATR stop
    log = assert_parity((ts, bid, ask), H1, SPEC, V1)
    skips = [e for e in log.events if e[2] == "SKIP"]
    assert skips and not any(e[2] == "ENTRY" and e[3] == "S" for e in log.events)
    assert {e[7] for e in skips if e[3] == "S"} == {"SKIPPED_BEYOND_LEVEL"}, "every short request met an ask beyond its stop"


@pytest.mark.parametrize("side", ["L", "S"])
def test_ss49_a_stop_reached_on_the_entry_tick_is_skipped_and_one_point_farther_it_still_enters(side: str) -> None:
    ticks = walk(bars=3000, seed=11)
    e = first_entry_of(br.run(ticks[0], ticks[0], ticks[1], ticks[2], H1, SPEC, V1), side)
    i, stop = e[0], e[5]
    reached, farther = stop_reached_and_one_point_farther(ticks, e)
    skipped = assert_parity(reached, H1, SPEC, V1)
    assert [x for x in skipped.events if x[0] == i] == [(i, int(ticks[0][i]), "SKIP", side, e[4], stop, 0, "SKIPPED_BEYOND_LEVEL", e[8])]
    entered = assert_parity(farther, H1, SPEC, V1)
    assert [x for x in entered.events if x[0] == i] == [e]


@pytest.mark.parametrize(("seed", "variant"), COST_WALKS)
@pytest.mark.parametrize(("sc", "spec", "gold"), COST_CASES)
def test_costs_log_equals_reference(sc: Any, spec: br.Spec, gold: bool, seed: int, variant: br.Variant) -> None:
    ticks, costs = cost_setup(sc, gold, seed)
    log = assert_parity(ticks, H1, spec, variant, costs=costs)
    assert len(log.costs) >= 6 and any(r[1] > 0 for r in log.costs) and any(r[4] != 0.0 for r in log.costs)
    assert len(log.costs) == len([e for e in log.events if e[2] == "EXIT"])


def test_zero_costs_equal_no_costs_in_nautilus() -> None:
    from vektorix.backtest import costs as cm

    ts, bid, ask = walk(bars=3000, seed=11)
    plain = bn.run(ts, ts, bid, ask, H1, SPEC, V1)
    zero = bn.run(ts, ts, bid, ask, H1, SPEC, V1, costs=cm.ZERO)
    assert plain.events == zero.events and plain.costs == zero.costs == [(e[0], 0, 0, 0, 0.0, 0.0) for e in plain.events if e[2] == "EXIT"]
    assert not first_difference(plain, zero)


def test_a_lot_step_that_is_not_a_whole_number_of_units_is_refused() -> None:
    with pytest.raises(ValueError, match="whole number of units"):
        bn.make_instrument(br.Spec(digits=5, contract_size=100.0, lot_step=0.001 / 3))


# --- the engine behaviour the strategy relies on, measured ---------------------------------------------------------


class _Probe(Strategy):  # type: ignore[misc]
    """Buys at tick 2 and binds a stop and a limit to the position."""

    def __init__(self, inst: Any, stop_px: float, limit_px: float) -> None:
        super().__init__(StrategyConfig(strategy_id="PROBE-001"))
        self.inst, self.stop_px, self.limit_px, self.n = inst, stop_px, limit_px, 0  # not ``stop``: that shadows an engine method
        self.seen: list[tuple[Any, ...]] = []
        self.orders: dict[str, str] = {}
        self.objects: dict[str, Any] = {}

    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_quote_tick(self, tick: Any) -> None:
        self.seen.append(("tick", self.n, tick.bid_price.as_double()))
        if self.n == 2:
            self.submit_order(self.order_factory.market(self.inst.id, OrderSide.BUY, Quantity.from_int(1000)))
        self.n += 1

    def on_order_filled(self, event: Any) -> None:
        name = self.orders.get(event.client_order_id.value, "entry")
        self.seen.append(("fill", name, self.n - 1, float(event.last_px), int(event.last_qty)))  # n-1: last tick DELIVERED
        if name == "entry":
            stop = self.order_factory.stop_market(self.inst.id, OrderSide.SELL, event.last_qty, Price(self.stop_px, 5), reduce_only=True)
            limit = self.order_factory.limit(self.inst.id, OrderSide.SELL, event.last_qty, Price(self.limit_px, 5), reduce_only=True)
            self.orders[stop.client_order_id.value], self.orders[limit.client_order_id.value] = "stop", "limit"
            self.objects = {"stop": stop, "limit": limit}
            self.submit_order(stop, position_id=event.position_id)
            self.submit_order(limit, position_id=event.position_id)
        else:
            sibling = self.objects["limit" if name == "stop" else "stop"]
            if sibling.is_open:
                self.cancel_order(sibling)


def _probe(bids: list[int]) -> list[tuple[Any, ...]]:
    bid = np.array(bids, dtype=np.int64)
    ask = bid + 8
    ts = 1_000_000_000_000 + np.arange(len(bid), dtype=np.int64) * 1000
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=bn.VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(bn.ACCOUNT_USD, USD)])
    inst = bn.make_instrument(SPEC)
    engine.add_instrument(inst)
    engine.add_data(bn.make_ticks(inst, ts, bid, ask, 5))
    probe = _Probe(inst, stop_px=0.99900, limit_px=1.00020)
    engine.add_strategy(probe)
    engine.run()
    engine.dispose()
    return probe.seen


def test_measured_engine_order_a_limit_fills_at_its_own_price_before_on_quote_tick() -> None:
    # entry at tick 2 (ask 100008); the sell limit rests at 100020; tick 4 gaps through it (bid 100030)
    seen = _probe([100000, 100000, 100000, 100000, 100030, 100030, 100030])
    fill = ("fill", "limit", 3, 1.0002, 1000)  # at the LEVEL, not at the better bid; booked while tick 3 is the last delivered
    assert seen.index(fill) == seen.index(("tick", 4, 1.0003)) - 1
    assert [s for s in seen if s[0] == "fill" and s[1] == "stop"] == []


def test_measured_engine_order_a_limit_fills_when_the_bid_touches_it_and_not_one_point_below() -> None:
    touching = _probe([100000, 100000, 100000, 100000, 100020, 100020])
    assert ("fill", "limit", 3, 1.0002, 1000) in touching
    short = _probe([100000, 100000, 100000, 100000, 100019, 100019])
    assert not [s for s in short if s[0] == "fill" and s[1] == "limit"]


# --- real data ----------------------------------------------------------------------------------------------------


def _month(month: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pq = pytest.importorskip("pyarrow.parquet")
    path = DATA / "curated" / "exness" / "EURUSD" / f"{month}.parquet"
    if not path.exists():
        pytest.skip(f"missing {path}")
    t = pq.read_table(path, columns=["ts", "bid_i", "ask_i"])
    return (t.column("ts").to_numpy().astype("datetime64[ms]").astype(np.int64), t.column("bid_i").to_numpy().astype(np.int64),
            t.column("ask_i").to_numpy().astype(np.int64))


def test_real_eurusd_m15_september_warm_up_and_october_test_month_tp1() -> None:
    gaps = DATA / "reports" / "gaps_catalog.json"
    if not gaps.exists():
        pytest.skip(f"missing {gaps}")
    from vektorix.backtest.data_policy import GapIndex

    in_gap = GapIndex.from_catalog(json.loads(gaps.read_text(encoding="utf-8")), "EURUSD").in_gap
    t9, b9, a9 = _month("2017-09")
    t10, b10, a10 = _month("2017-10")
    ts, bid, ask = np.concatenate([t9, t10]), np.concatenate([b9, b10]), np.concatenate([a9, a10])
    spec = br.Spec(digits=5, contract_size=100_000.0)
    want = br.run(ts, ts, bid, ask, M15, spec, V1, trade_from=len(t9), in_gap=in_gap)
    assert any(e[2] == "ENTRY" for e in want.events), "the month must trade for the comparison to mean anything"
    started = time.perf_counter()
    got = bn.run(ts, ts, bid, ask, M15, spec, V1, trade_from=len(t9), in_gap=in_gap)
    print(f"nautilus replay of {len(ts)} ticks took {time.perf_counter() - started:.0f} s")  # timing only
    assert got.events == want.events, first_difference(got, want)
    assert not first_difference(got, want)


def test_the_nautilus_module_exposes_the_reference_run_signature() -> None:
    import inspect

    nautilus, reference = list(inspect.signature(bn.run).parameters), list(inspect.signature(br.run).parameters)
    assert nautilus == [*reference, "chunk_ticks"], "the reference signature plus the optional feeding keyword, nothing else"
    assert inspect.signature(bn.run).parameters["chunk_ticks"].default == bn.DEFAULT_CHUNK_TICKS


# --- data policy (SS-35, 7.6): the Nautilus log equals the reference log under ``blocked`` ---------------------------------


def policy_parity(ticks: tuple[np.ndarray, np.ndarray, np.ndarray], variant: br.Variant, blocked: np.ndarray | None, **kw: Any) -> br.Log:
    return assert_parity(ticks, H1, SPEC, variant, blocked=blocked, **kw)


@pytest.mark.parametrize("variant", VARIANTS)
def test_policy_p0_none_and_all_zero_equal_a_run_without_the_parameter_in_nautilus(variant: br.Variant) -> None:
    ts, bid, ask = walk(bars=3000, seed=11)
    plain = bn.run(ts, ts, bid, ask, H1, SPEC, variant)
    for blocked in (None, np.zeros(len(ts), dtype=np.uint8)):
        got = bn.run(ts, ts, bid, ask, H1, SPEC, variant, blocked=blocked)
        assert got.events == plain.events and repr(got.bars) == repr(plain.bars) and got.costs == plain.costs
    assert plain.events == br.run(ts, ts, bid, ask, H1, SPEC, variant).events


@pytest.mark.parametrize("side", ["L", "S"])
def test_policy_refused_entry_tick_is_a_skip_like_the_reference(side: str) -> None:
    ticks = walk(bars=3000, seed=11)
    n = len(ticks[0])
    e = first_entry_of(br.run(ticks[0], ticks[0], ticks[1], ticks[2], H1, SPEC, V1), side)
    i = e[0]
    assert [x for x in policy_parity(ticks, V1, blocked_at(n, {i: 0})).events if x[0] == i] == [e]
    for code in (1, 2, 3):
        log = policy_parity(ticks, V1, blocked_at(n, {i: code}))
        assert [x for x in log.events if x[0] == i] == [(i, int(ticks[0][i]), "SKIP", side, e[4], e[5], 0, f"SKIPPED_BLOCKED:P{code}", e[8])]


@pytest.mark.parametrize("variant", VARIANTS)
def test_policy_does_not_depend_on_the_take_profit_variant_in_nautilus(variant: br.Variant) -> None:
    ticks = walk(bars=3000, seed=11)
    n = len(ticks[0])
    e = first_entry(br.run(ticks[0], ticks[0], ticks[1], ticks[2], H1, SPEC, V1))
    i, side, fill, stop = e[0], e[3], e[4], e[5]
    reach1 = math.floor(0.5 * abs(fill - stop) + 0.5)
    t = tweak(ticks, i, bid=fill + reach1) if side == "L" else tweak(ticks, i, ask=fill - reach1)  # TP1 reached by the other side
    log = policy_parity(t, variant, blocked_at(n, {i: 2}))
    assert [x[7] for x in log.events if x[0] == i] == ["SKIPPED_BLOCKED:P2"]
    free = policy_parity(t, variant, None)
    assert [x[7] for x in free.events if x[0] == i] == (["SKIPPED_BEYOND_LEVEL"] if variant is V1 else ["SIGNAL"])


@pytest.mark.parametrize("kw", [{"bars": 3000, "seed": 1}, {"bars": 3000, "seed": 11}])
def test_policy_exits_on_flagged_ticks_still_happen_in_nautilus(kw: dict[str, Any]) -> None:
    for variant in (V1, V2, V3):
        ticks = walk(**kw)
        ts = ticks[0]
        base = br.run(ts, ts, ticks[1], ticks[2], H1, SPEC, variant)
        blocked = blocked_except(len(ts), attempt_ticks(base))
        log = policy_parity(ticks, variant, blocked)
        assert log.events == base.events and log.costs == base.costs
        assert any(e[2] == "EXIT" and blocked[e[0]] != 0 for e in log.events)


def test_policy_every_exit_kind_runs_on_a_flagged_tick_in_nautilus() -> None:
    seen: set[str] = set()
    for kw in ({"bars": 3000, "seed": 1}, {"bars": 3000, "seed": 11}):
        ticks = walk(**kw)
        ts = ticks[0]
        for variant in (V1, V2, V3):
            base = br.run(ts, ts, ticks[1], ticks[2], H1, SPEC, variant)
            blocked = blocked_except(len(ts), attempt_ticks(base))
            log = policy_parity(ticks, variant, blocked)
            seen |= {e[7] for e in log.events if e[2] == "EXIT"}
    assert seen == {"SL", "TP", "END_OF_TEST"}, seen


def test_policy_reason_order_in_nautilus() -> None:
    ticks = walk(bars=3000, seed=11)
    ts, n = ticks[0], len(ticks[0])
    i = first_entry(br.run(ts, ts, ticks[1], ticks[2], H1, SPEC, V1))[0]
    one = blocked_at(n, {i: 1})
    assert [x[7] for x in policy_parity(ticks, V1, one, trade_from=i + 1).events if x[0] == i] == ["WARMUP_DATA"]
    cut = tuple(x[:i + 1] for x in ticks)
    last = policy_parity(cut, V1, one[:i + 1]).events[-1]  # type: ignore[arg-type]
    assert (last[0], last[2], last[7]) == (i, "SKIP", "LAST_TICK")
    assert [x[7] for x in policy_parity(ticks, V1, one, in_gap=lambda a, b: b == ts[i]).events if x[0] == i] == ["SKIPPED_BLOCKED:gap"]
    assert [x[7] for x in policy_parity(ticks, V1, one).events if x[0] == i] == ["SKIPPED_BLOCKED:P1"]
    e = first_entry_of(br.run(ts, ts, ticks[1], ticks[2], H1, SPEC, V1), "L")
    reached, _ = stop_reached_and_one_point_farther(ticks, e)  # SS-49 stop already in the market: the policy still comes first
    assert [x[7] for x in policy_parity(reached, V1, blocked_at(n, {e[0]: 2})).events if x[0] == e[0]] == ["SKIPPED_BLOCKED:P2"]


@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("seed", [2, 5, 11])
def test_policy_random_blocked_array_gives_the_reference_log(seed: int, variant: br.Variant) -> None:
    ticks = walk(bars=3000, seed=seed)
    rng = np.random.default_rng(100 + seed)
    blocked = (rng.random(len(ticks[0])) < 0.5).astype(np.uint8) * rng.integers(1, 4, len(ticks[0])).astype(np.uint8)
    log = policy_parity(ticks, variant, blocked)
    refused = [e for e in log.events if e[7].startswith("SKIPPED_BLOCKED:P")]
    assert len(refused) >= 3 and len([e for e in log.events if e[2] == "ENTRY"]) >= 3, (len(refused), seed)
    assert all(e[7] == f"SKIPPED_BLOCKED:P{blocked[e[0]]}" for e in refused)


# --- chunked feeding (``nautilus_feed.run_chunked``): the log must not depend on the chunk size --------------------------


def log_key(log: br.Log) -> tuple[str, str, str]:
    """Exact comparison including NaN and float bits (``repr`` of every row)."""
    return repr(log.events), repr(log.bars), repr(log.costs)


@pytest.mark.parametrize(("variant", "seed"), [pytest.param(V2, 2, id="tp2-seed2"), pytest.param(V3, 11, id="tp3-seed11")])
def test_chunk_size_does_not_change_the_log_also_with_costs_and_a_blocked_array(variant: br.Variant, seed: int) -> None:
    ticks, costs = cost_setup(FX_A, False, seed)
    ts, bid, ask = ticks
    rng = np.random.default_rng(seed + 100)
    flags = np.where(rng.random(len(ts)) < 0.45, rng.integers(1, 4, len(ts)), 0).astype(np.uint8)
    cases: dict[str, dict[str, Any]] = {"plain": {}, "costs": {"costs": costs}, "blocked": {"blocked": flags}, "both": {"costs": costs, "blocked": flags}}
    for label, kw in cases.items():
        base = bn.run(ts, ts, bid, ask, H1, SPEC, variant, **kw)  # default chunk: every tick of the walk in one chunk
        assert any(e[2] == "ENTRY" for e in base.events), label
        if "costs" in kw:
            assert any(r[1] != 0 for r in base.costs), label
        if "blocked" in kw:
            assert any(e[7].startswith("SKIPPED_BLOCKED:P") for e in base.events), label
        for chunk in (997, 10_000):
            assert log_key(bn.run(ts, ts, bid, ask, H1, SPEC, variant, chunk_ticks=chunk, **kw)) == log_key(base), (label, chunk)
        want = br.run(ts, ts, bid, ask, H1, SPEC, variant, **kw)
        assert base.events == want.events, (label, first_difference(base, want))  # and the chunked log is still the reference's
