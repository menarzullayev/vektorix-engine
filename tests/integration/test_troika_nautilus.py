"""Troika execution parity: the NautilusTrader strategy must write the reference's decision log, row for row.

Not a profitability test: nothing here computes or prints a performance figure, only whether two logs are equal.
"""

from __future__ import annotations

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

from tests.unit.test_troika_reference import (
    COST_CASES,
    D1_TP1,
    D1_TP3,
    H1,
    H1_TP1,
    H1_TP3,
    MIXED,
    POLICY_EXITS,
    SHIFT,
    SIG,
    SPEC,
    STEP_VALUE,
    T0,
    all_but,
    attempts,
    cost_case,
    feed,
    flagged,
    hist,
    hist_len,
    mirrored,
    walk,
)
from tests.unit.test_troika_reference import DAY as DAY_MS
from vektorix.backtest import costs as cs
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest import troika_nautilus as tn
from vektorix.backtest import troika_reference as tz

GOLD = tz.Spec(digits=3, contract_size=100.0, sl_buffer=0.20)
DATA = Path(r"<PROJECT_ROOT>\data")
ALL = list(tz.VARIANTS)


def first_difference(got: tz.Log, want: tz.Log) -> str:
    """Empty when the logs are equal, else ONE differing row (never an aggregate)."""
    for i, (x, y) in enumerate(zip(got.events, want.events, strict=False)):
        if x != y:
            return f"event #{i}: nautilus={x} reference={y}"
    if len(got.events) != len(want.events):
        return f"event count: nautilus={len(got.events)} reference={len(want.events)}"
    for i, (x, y) in enumerate(zip(got.bars, want.bars, strict=False)):
        same = x[:5] == y[:5] and x[6:] == y[6:] and (x[5] == y[5] or (np.isnan(x[5]) and np.isnan(y[5])) or abs(x[5] - y[5]) <= 1e-6)
        if not same:
            return f"bar #{i}: nautilus={x} reference={y}"
    if len(got.bars) != len(want.bars):
        return f"bar count: nautilus={len(got.bars)} reference={len(want.bars)}"
    return ""


def assert_parity(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, variant: tz.Variant, spec: tz.Spec = SPEC, shift: int = SHIFT,
                  **kw: Any) -> tz.Log:
    day = ts + shift
    want = tz.run(ts, ts, bid, ask, day, variant, spec, **kw)
    got = tn.run(ts, ts, bid, ask, day, variant, spec, **kw)
    assert got.events == want.events, first_difference(got, want)  # exact, tuple by tuple
    assert not first_difference(got, want)
    assert_costs_equal(got, want)
    return want


def assert_costs_equal(got: tz.Log, want: tz.Log) -> None:
    """One cost row per closed position, the same rows: integers exactly, money within 1e-9."""
    assert len(got.costs) == len(want.costs), f"cost rows: nautilus={len(got.costs)} reference={len(want.costs)}"
    for i, (x, y) in enumerate(zip(got.costs, want.costs, strict=True)):
        assert x[:4] == y[:4] and abs(x[4] - y[4]) <= 1e-9 and abs(x[5] - y[5]) <= 1e-9, f"cost row #{i}: nautilus={x} reference={y}"


def kinds(log: tz.Log) -> list[tuple[str, str]]:
    return [(e[2], e[7]) for e in log.events]


# --- synthetic random walks, every registered variant -----------------------------------------------------------------
# 60 000 ticks are enough for the D1 variants; the H1 variants need 196 bars of warm-up, so their walks are longer.
D1_WALKS = [{"bars": 1500, "seed": 1}, {"bars": 1500, "seed": 3}, {"bars": 1500, "seed": 6}]
H1_WALKS = [{"bars": 2400, "seed": 6}, {"bars": 2400, "seed": 3}, {"bars": 2400, "seed": 1}]


def _cases() -> list[Any]:
    out = []
    for v in ALL:
        for kw in D1_WALKS if v.adr_method == "D1" else H1_WALKS:
            out.append(pytest.param(v, kw, id=f"{v.adr_method}-TP{v.exit_tp}-seed{kw['seed']}"))
    return out


@pytest.mark.parametrize(("variant", "kw"), _cases())
def test_log_equals_reference_on_synthetic_walks(variant: tz.Variant, kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    log = assert_parity(ts, bid, ask, variant)
    assert any(e[2] == "ENTRY" for e in log.events)


def test_the_walks_together_contain_every_event_kind_and_reason_and_both_sides() -> None:
    seen: set[tuple[str, str, str]] = set()
    for variant in ALL:
        for kw in D1_WALKS if variant.adr_method == "D1" else H1_WALKS:
            ts, bid, ask = walk(**kw)
            seen |= {(e[2], e[3], e[7]) for e in tz.run(ts, ts, bid, ask, ts + SHIFT, variant, SPEC).events}
    for side in ("L", "S"):
        for want in (("ENTRY", "SIGNAL"), ("MODIFY", "BREAKEVEN"), ("EXIT", "SL"), ("EXIT", "TP")):
            assert (want[0], side, want[1]) in seen, (side, want)
    assert any(r == "END_OF_TEST" for _, _, r in seen)


@pytest.mark.parametrize("variant", ALL, ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
def test_warm_up_data_blocks_entries_only(variant: tz.Variant) -> None:
    ts, bid, ask = walk(bars=2400, seed=3)
    log = assert_parity(ts, bid, ask, variant, trade_from=len(ts) // 2)
    assert any(e[7] == "WARMUP_DATA" for e in log.events)
    assert any(e[2] == "ENTRY" for e in log.events)


@pytest.mark.parametrize("variant", ALL, ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
def test_gaps_block_a_fixed_subset_of_ticks(variant: tz.Variant) -> None:
    ts, bid, ask = walk(bars=2400, seed=3)

    def blocked(a: int, b: int) -> bool:
        return (b // 60_000) % 331 == 0 or (b % H1 == 0 and (b // H1) % 5 == 0)

    log = assert_parity(ts, bid, ask, variant, in_gap=blocked)
    reasons = {e[7] for e in log.events if e[2] == "SKIP"}
    assert reasons & {"SKIPPED_BLOCKED:gap", "SKIPPED_CONTIGUITY"}
    if variant.adr_method == "D1":
        assert {"SKIPPED_BLOCKED:gap", "SKIPPED_CONTIGUITY"} <= reasons
    assert any(e[2] == "ENTRY" for e in log.events)


@pytest.mark.parametrize("variant", [D1_TP1, D1_TP3, H1_TP1], ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
def test_three_digit_gold_like_instrument(variant: tz.Variant) -> None:
    ts, bid5, _ = walk(bars=2400, seed=3)
    bid = 1_500_000 + (bid5 - 110_000) * 15  # 3 digits: 0.001 per point, prices around 1 500.000
    ask = bid + 160
    log = assert_parity(ts, bid, ask, variant, GOLD)
    assert len([e for e in log.events if e[2] == "ENTRY"]) >= 3


def test_small_account_skips_for_size_and_margin_like_the_reference() -> None:
    ts, bid, ask = walk(bars=1500, seed=3)
    poor = tz.Spec(digits=5, contract_size=100_000.0, start_balance=5.0)
    assert {e[7] for e in assert_parity(ts, bid, ask, D1_TP1, poor).events} == {"SKIPPED_SIZE"}
    tight = tz.Spec(digits=5, contract_size=100_000.0, leverage=0.5)
    assert "SKIPPED_MARGIN" in {e[7] for e in assert_parity(ts, bid, ask, D1_TP1, tight).events}


def test_the_day_clock_is_read_by_tick_index_and_changes_the_adr() -> None:
    ts, bid, ask = walk(bars=1500, seed=3)
    a = assert_parity(ts, bid, ask, D1_TP1, shift=SHIFT)
    b = assert_parity(ts, bid, ask, D1_TP1, shift=12 * H1)
    assert [x[5] for x in a.bars if x[5] == x[5]] != [x[5] for x in b.bars if x[5] == x[5]]


def test_bar_clock_can_differ_from_the_log_clock() -> None:
    ts, bid, ask = walk(bars=1500, seed=3)
    day = ts + SHIFT
    want = tz.run(ts + 7 * H1, ts, bid, ask, day, D1_TP1, SPEC)
    got = tn.run(ts + 7 * H1, ts, bid, ask, day, D1_TP1, SPEC)
    assert got.events == want.events, first_difference(got, want)
    assert not first_difference(got, want)
    assert any(e[2] == "ENTRY" for e in want.events)


# --- hand-built ticks: one case per protective-order rule -----------------------------------------------------------
def build(after: list[list[int]], side: str = "L", n_hist: int = 189, spread: int = 8) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    bars = hist(n_hist) + SIG + after
    return feed(mirrored(bars) if side == "S" else bars, spread)


HAND: dict[str, list[list[int]]] = {
    "end-of-test": [[110_225, 110_230, 110_240, 110_235]],
    "tp-by-small-step": [[110_225, 110_300]],
    "break-even-one-point-short": [[110_225, 110_332, 110_332]],
    "break-even-exact": [[110_225, 110_332, 110_333]],
    "break-even-then-stop-touch": [[110_225, 110_340, 110_240, 110_233, 110_100]],
    "break-even-then-stop-gap": [[110_225, 110_340, 110_240, 110_100]],
    "stop-before-break-even": [[110_225, 110_021, 110_000]],
    "tp-gap-over-level": [[110_225, 110_340, 110_600, 110_700]],
    "break-even-and-tp-same-tick": [[110_225, 110_700]],
    "tp3-reached": [[110_225, 111_500]],
    "beyond-level": [[110_000, 110_001]],
    "last-tick": [[110_225]],
    "signal-while-open": [[110_225, 110_230, 110_200, 110_210], [110_210, 110_205, 110_260, 110_250], [110_250, 110_245, 110_290, 110_280],
                          [110_280, 110_275, 110_320, 110_310], [110_700, 110_690]],
    "reverse-pattern-while-long": [[110_225, 110_240, 110_330, 110_235], [110_235, 110_230, 110_232, 110_190],
                                   [110_190, 110_170, 110_180, 110_150], [110_150, 110_140, 110_130, 110_120], [110_125, 110_121]],
}


@pytest.mark.parametrize("variant", [D1_TP1, D1_TP3, H1_TP1], ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
@pytest.mark.parametrize("side", ["L", "S"])
@pytest.mark.parametrize("name", list(HAND))
def test_hand_built_cases_equal_the_reference(name: str, side: str, variant: tz.Variant) -> None:
    ts, bid, ask = build(HAND[name], side, n_hist=193 if variant.adr_method == "H1" else 189)
    assert_parity(ts, bid, ask, variant)


def test_the_hand_built_cases_contain_the_events_they_are_named_after() -> None:
    def log_of(name: str, side: str = "L", variant: tz.Variant = D1_TP1) -> tz.Log:
        ts, bid, ask = build(HAND[name], side)
        return tz.run(ts, ts, bid, ask, ts + SHIFT, variant, SPEC)

    assert kinds(log_of("break-even-and-tp-same-tick")) == [("ENTRY", "SIGNAL"), ("MODIFY", "BREAKEVEN"), ("EXIT", "TP")]
    assert kinds(log_of("break-even-and-tp-same-tick", "S")) == [("ENTRY", "SIGNAL"), ("MODIFY", "BREAKEVEN"), ("EXIT", "TP")]
    assert kinds(log_of("break-even-then-stop-touch")) == [("ENTRY", "SIGNAL"), ("MODIFY", "BREAKEVEN"), ("EXIT", "SL")]
    gap_exit = log_of("break-even-then-stop-gap").events[-1]
    assert (gap_exit[4], gap_exit[5]) == (110_100, 110_233), "stop after break-even, filled at the gap tick price"
    tp_exit = log_of("tp-gap-over-level").events[-1]
    assert (tp_exit[4], tp_exit[7]) == (110_533, "TP"), "the TP fills at its level although the bid was 110_600"
    assert log_of("tp3-reached", variant=D1_TP3).events[-1][4] == 111_133
    assert kinds(log_of("stop-before-break-even")) == [("ENTRY", "SIGNAL"), ("EXIT", "SL")]
    assert log_of("signal-while-open").bars[195][6:] == ("L", "")
    assert [e[2] for e in log_of("last-tick").events] == ["SKIP"]
    assert [e[7] for e in log_of("beyond-level").events] == ["SKIPPED_BEYOND_LEVEL"]


def test_gap_and_contiguity_skips_in_hand_built_series() -> None:
    n = 189
    base = 4 * n

    def gap_at(tick: int) -> Callable[[int, int], bool]:
        stamp = T0 + (tick // 4) * H1 + (tick % 4) * 60_000
        return lambda a, b: b == stamp

    got = set()
    for tick in (base + 12, base + 9, base + 8, base, base - 2, base - 4, base - 5):
        ts, bid, ask = build([[110_225, 110_230]])
        got.add(assert_parity(ts, bid, ask, D1_TP1, in_gap=gap_at(tick)).events[0][7])
    assert got == {"SKIPPED_BLOCKED:gap", "SKIPPED_CONTIGUITY", "SIGNAL"}
    ts, bid, ask = build([[110_225, 110_230]])
    assert_parity(ts, bid, ask, D1_TP1, trade_from=10**9)
    assert_parity(ts, bid, ask, D1_TP1, in_gap=lambda a, b: True)


# --- a stop that is already in the market (SS-49): skipped, never sent, so the engine has nothing to reject -------------
@pytest.mark.parametrize("variant", [D1_TP1, D1_TP3, H1_TP1], ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
def test_a_stop_already_reached_on_the_entry_tick_is_skipped_like_the_reference(variant: tz.Variant) -> None:
    n_hist = 193 if variant.adr_method == "H1" else 189
    # spread 12; long SL 110_020 (reached by bid <= SL), short SL 110_280 (``after`` is mirrored: reached by ask >= SL)
    for side, first, entered in (("L", 110_020, False), ("L", 110_015, False), ("L", 110_021, True),
                                 ("S", 110_032, False), ("S", 110_020, False), ("S", 110_033, True)):
        ts, bid, ask = build([[first, 110_030]], side, n_hist, spread=12)
        log = assert_parity(ts, bid, ask, variant)
        row = log.events[0]
        if entered:  # one point further away from the stop: the same series enters
            assert (row[2], row[7]) == ("ENTRY", "SIGNAL"), (side, first)
        else:
            assert (row[2], row[3], row[5], row[6], row[7]) == ("SKIP", side, 110_020 if side == "L" else 110_280, 0, "SKIPPED_BEYOND_LEVEL")
            assert len(log.events) == 1 and not log.costs


def test_a_stop_already_in_the_market_is_skipped_not_rejected_by_the_engine() -> None:
    """Formerly: the engine refused a short's stop that was already in the market and ``run`` raised ``EngineRejection``."""
    ts, bid, _ = walk(bars=1500, seed=3)
    ask = bid + 100_000  # every short has ``ask >= SL`` on its entry tick
    log = assert_parity(ts, bid, ask, D1_TP1)  # no exception, and the reference writes the same rows
    shorts = [e for e in log.events if e[3] == "S"]
    assert shorts and {(e[2], e[7]) for e in shorts} == {("SKIP", "SKIPPED_BEYOND_LEVEL")}, "skipped, not entered, not rejected"


def test_an_engine_rejection_is_raised_by_the_strategy_not_swallowed() -> None:
    ts, bid, ask = walk(bars=10, seed=1)
    strategy = tn.TroikaStrategy(tn.make_instrument(SPEC), SPEC, D1_TP1, ts, ts + SHIFT, 0, None, ask - bid, cs.ZERO)
    strategy.on_order_rejected("stub event")
    assert isinstance(strategy.error, tn.EngineRejection)


def test_a_lot_step_that_is_not_a_whole_number_of_units_is_refused() -> None:
    with pytest.raises(ValueError, match="whole number of units"):
        tn.make_instrument(tz.Spec(digits=5, contract_size=100.0, lot_step=0.001 / 3))


# --- the engine behaviour the strategy relies on, measured -----------------------------------------------------------------
class _Probe(Strategy):  # type: ignore[misc]
    """Buys at tick 2 and binds a stop (0.99990) and a limit (1.00050) to the position; optionally moves the stop at tick 3."""

    def __init__(self, inst: Any, modify: bool) -> None:
        super().__init__(StrategyConfig(strategy_id="PROBE-001"))
        self.inst, self.n, self.modify = inst, 0, modify
        self.seen: list[tuple[Any, ...]] = []
        self.stop_order: Any = None
        self.limit_order: Any = None

    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_quote_tick(self, tick: Any) -> None:
        self.seen.append(("tick", self.n, tick.bid_price.as_double()))
        if self.n == 2:
            self.submit_order(self.order_factory.market(self.inst.id, OrderSide.BUY, Quantity.from_int(1000)))
        if self.modify and self.n == 3 and self.stop_order is not None:  # break-even style move of the resting stop
            self.modify_order(self.stop_order, trigger_price=Price(0.99995, 5))
        self.n += 1

    def on_order_updated(self, event: Any) -> None:
        self.seen.append(("updated", self.n - 1, float(event.trigger_price)))

    def on_order_filled(self, event: Any) -> None:
        self.seen.append(("fill", self.n - 1, float(event.last_px), int(event.last_qty)))  # n-1: last tick DELIVERED
        if event.order_side == OrderSide.BUY:
            self.stop_order = self.order_factory.stop_market(self.inst.id, OrderSide.SELL, event.last_qty, Price(0.99990, 5), reduce_only=True)
            self.limit_order = self.order_factory.limit(self.inst.id, OrderSide.SELL, event.last_qty, Price(1.00050, 5), reduce_only=True)
            self.submit_order(self.stop_order, position_id=event.position_id)
            self.submit_order(self.limit_order, position_id=event.position_id)


def _probe_run(bids: list[int], modify: bool) -> list[tuple[Any, ...]]:
    bid = np.array(bids, dtype=np.int64)
    ask = bid + 8
    ts = 1_000_000_000_000 + np.arange(len(bid), dtype=np.int64) * 1000
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=tn.VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(tn.ACCOUNT_USD, USD)])
    inst = tn.make_instrument(SPEC)
    engine.add_instrument(inst)
    engine.add_data(tn.make_ticks(inst, ts, bid, ask, 5))
    probe = _Probe(inst, modify)
    engine.add_strategy(probe)
    engine.run()
    engine.dispose()
    return probe.seen


def test_measured_limit_order_fills_at_its_level_when_the_tick_jumps_over_it() -> None:
    # tick:  0       1       2       3       4       5
    seen = _probe_run([100000, 100000, 100000, 100000, 100100, 100100], modify=False)  # tick 4 jumps over the limit 1.00050
    # filled BEFORE on_quote_tick of the tick that reaches it, at its own price, not at the tick's bid
    assert ("fill", 3, 1.00050, 1000) in seen
    assert seen.index(("fill", 3, 1.00050, 1000)) == seen.index(("tick", 4, 1.001)) - 1


def test_measured_modify_order_moves_the_resting_stop_for_the_next_tick() -> None:
    # stop 0.99990 is moved to 0.99995 on tick 3; tick 4 (0.99996) is above both; tick 5 (0.99992) is below the NEW level only
    seen = _probe_run([100000, 100000, 100000, 100000, 99996, 99992, 99992], modify=True)
    assert ("updated", 3, 0.99995) in seen
    assert ("fill", 4, 0.99992, 1000) in seen, "the stop at its new level is filled at the tick price, before on_quote_tick of tick 5"
    assert seen.index(("fill", 4, 0.99992, 1000)) == seen.index(("tick", 5, 0.99992)) - 1


# --- real data ----------------------------------------------------------------------------------------------------------
def _month(month: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pq = pytest.importorskip("pyarrow.parquet")
    path = DATA / "curated" / "exness" / "EURUSD" / f"{month}.parquet"
    if not path.exists():
        pytest.skip(f"missing {path}")
    t = pq.read_table(path, columns=["ts", "bid_i", "ask_i"])
    return (t.column("ts").to_numpy().astype("datetime64[ms]").astype(np.int64), t.column("bid_i").to_numpy().astype(np.int64),
            t.column("ask_i").to_numpy().astype(np.int64))


def test_real_eurusd_september_warm_up_and_october_test_month_d1_tp1() -> None:
    gaps = DATA / "reports" / "gaps_catalog.json"
    if not gaps.exists():
        pytest.skip(f"missing {gaps}")
    from vektorix.backtest.data_policy import GapIndex

    in_gap = GapIndex.from_catalog(json.loads(gaps.read_text(encoding="utf-8")), "EURUSD").in_gap
    t9, b9, a9 = _month("2017-09")
    t10, b10, a10 = _month("2017-10")
    ts, bid, ask = np.concatenate([t9, t10]), np.concatenate([b9, b10]), np.concatenate([a9, a10])
    day = mt.ny_close_server_ms_np(ts)
    spec = tz.Spec(digits=5, contract_size=100_000.0)
    want = tz.run(ts, ts, bid, ask, day, D1_TP1, spec, trade_from=len(t9), in_gap=in_gap)
    assert any(e[2] == "ENTRY" for e in want.events), "the month must trade for the comparison to mean anything"
    started = time.perf_counter()
    got = tn.run(ts, ts, bid, ask, day, D1_TP1, spec, trade_from=len(t9), in_gap=in_gap)
    print(f"nautilus replay of {len(ts)} ticks took {time.perf_counter() - started:.0f} s")  # timing only
    assert got.events == want.events, first_difference(got, want)
    assert not first_difference(got, want)


# --- costs (SS-50): the private ledger of the strategy equals the reference's ------------------------------------------------
@pytest.mark.parametrize(("name", "seed"), COST_CASES, ids=[f"{n}-seed{k}" for n, k in COST_CASES])
@pytest.mark.parametrize("variant", [D1_TP1, D1_TP3], ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
def test_costed_logs_and_cost_rows_equal_the_reference(name: str, seed: int, variant: tz.Variant) -> None:
    ts, bid, ask, spec, k = cost_case(name, seed)
    log = assert_parity(ts, bid, ask, variant, spec, costs=k)
    assert len(log.costs) >= 5 and any(e[2] == "ENTRY" for e in log.events)
    plain = tz.run(ts, ts, bid, ask, ts + SHIFT, variant, spec)
    assert log.events != plain.events, "the costs must have changed the sizes, otherwise the comparison proves little"


@pytest.mark.parametrize("side", ["L", "S"])
def test_a_wednesday_trade_has_the_same_weight_and_money_in_nautilus(side: str) -> None:
    flat = [[110_235, 110_236, 110_234, 110_235]] * 24  # entry at Tuesday 21:00 (the rollover instant), last tick Wednesday 21:03
    ts, bid, ask = build([[110_225, 110_230, 110_240, 110_235], *flat], side)
    ts = ts + 3 * DAY_MS
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    k = cs.Costs(cs.scenario("SS06B", "SWAPCUR", "GBPUSD"), times, weights)
    log = assert_parity(ts, bid, ask, D1_TP1, costs=k)
    steps = log.events[0][6]
    rate = -1.3 if side == "L" else -1.4
    assert log.costs[0][:4] == (len(ts) - 1, 10, 10, 3)
    assert abs(log.costs[0][4] - rate * 3 * steps * STEP_VALUE) <= 1e-9 and abs(log.costs[0][5] - 7.0 * steps * 0.01) <= 1e-9


@pytest.mark.parametrize("side", ["L", "S"])
def test_break_even_exit_and_take_profit_are_booked_like_the_reference(side: str) -> None:
    k = cs.Costs(cs.scenario("SS06A", "SWAP0", "XAUUSD"))  # slippage 0.5 x the spread of the execution tick
    for after in HAND["break-even-then-stop-touch"], HAND["break-even-then-stop-gap"], HAND["tp-gap-over-level"], HAND["end-of-test"]:
        ts, bid, ask = build(after, side, spread=9)
        log = assert_parity(ts, bid, ask, D1_TP1, costs=k)
        assert len(log.costs) == 1 and log.costs[0][1:3] == (5, 5), "0.5 x 9 points = 4.5 -> 5 on entry and on exit"


# --- data policy (SS-35, 7.6): the Nautilus log equals the reference log under ``blocked`` --------------------------------
PVARIANTS = [D1_TP1, D1_TP3, H1_TP1, H1_TP3]


def pid(v: tz.Variant) -> str:
    return f"{v.adr_method}-TP{v.exit_tp}"


@pytest.mark.parametrize("variant", PVARIANTS, ids=pid)
def test_policy_p0_none_and_all_zero_equal_a_run_without_the_parameter_in_nautilus(variant: tz.Variant) -> None:
    ts, bid, ask = walk(bars=1500 if variant.adr_method == "D1" else 2400, seed=3)
    day = ts + SHIFT
    plain = tn.run(ts, ts, bid, ask, day, variant, SPEC)
    assert any(e[2] == "ENTRY" for e in plain.events)
    for blocked in (None, np.zeros(len(ts), dtype=np.uint8)):
        got = tn.run(ts, ts, bid, ask, day, variant, SPEC, blocked=blocked)
        assert got.events == plain.events and repr(got.bars) == repr(plain.bars) and got.costs == plain.costs
    assert plain.events == tz.run(ts, ts, bid, ask, day, variant, SPEC).events


@pytest.mark.parametrize("variant", PVARIANTS, ids=pid)
@pytest.mark.parametrize("side", ["L", "S"])
def test_policy_refused_entry_tick_is_a_skip_like_the_reference_and_code_0_enters(variant: tz.Variant, side: str) -> None:
    n_hist = hist_len(variant)
    ts, bid, ask = build([[110_225, 110_230, 110_240, 110_235]], side, n_hist=n_hist)
    k = 4 * (n_hist + 3)
    fill = int(ask[k]) if side == "L" else int(bid[k])
    for code in (0, 1, 2, 3):
        log = assert_parity(ts, bid, ask, variant, blocked=flagged(len(ts), {k}, code))
        if code == 0:
            assert log.events[0][:3] == (k, int(ts[k]), "ENTRY")
        else:
            assert log.events == [(k, int(ts[k]), "SKIP", side, fill, 0, 0, f"SKIPPED_BLOCKED:P{code}", 0)]


@pytest.mark.parametrize("variant", PVARIANTS, ids=pid)
@pytest.mark.parametrize("side", ["L", "S"])
@pytest.mark.parametrize("name", list(POLICY_EXITS))
def test_policy_exits_and_break_even_on_refused_ticks_are_unchanged_in_nautilus(name: str, side: str, variant: tz.Variant) -> None:
    n_hist = hist_len(variant)
    ts, bid, ask = build(POLICY_EXITS[name], side, n_hist=n_hist)
    k = 4 * (n_hist + 3)
    base = assert_parity(ts, bid, ask, variant)
    log = assert_parity(ts, bid, ask, variant, blocked=all_but(len(ts), {k}, 2))
    assert log.events == base.events and log.costs == base.costs and repr(log.bars) == repr(base.bars)


def test_policy_exits_on_refused_ticks_on_random_walks_in_nautilus() -> None:
    seen: set[str] = set()
    for variant, kw in ((D1_TP1, {"bars": 1500, "seed": 3}), (D1_TP3, {"bars": 1500, "seed": 1}), (H1_TP1, {"bars": 2400, "seed": 3})):
        ts, bid, ask = walk(**kw)
        base = tz.run(ts, ts, bid, ask, ts + SHIFT, variant, SPEC)
        blocked = all_but(len(ts), attempts(base))
        log = assert_parity(ts, bid, ask, variant, blocked=blocked)
        assert log.events == base.events and log.costs == base.costs
        seen |= {e[7] for e in log.events if e[2] in ("EXIT", "MODIFY") and blocked[e[0]] != 0}
    assert {"SL", "TP", "BREAKEVEN", "END_OF_TEST"} <= seen, seen


@pytest.mark.parametrize("variant", [D1_TP1, H1_TP3], ids=pid)
def test_policy_reason_order_in_nautilus(variant: tz.Variant) -> None:
    n_hist = hist_len(variant)
    ts, bid, ask = build([[110_225, 110_230]], n_hist=n_hist)
    base_tick = 4 * n_hist  # first tick of the first signal bar; the entry tick is base_tick + 12
    ones = np.ones(len(ts), dtype=np.uint8)

    def gap_at(tick: int) -> Callable[[int, int], bool]:
        stamp = int(ts[tick])
        return lambda a, b: b == stamp

    log = assert_parity(ts, bid, ask, variant, in_gap=gap_at(base_tick + 12), blocked=ones)
    assert [e[7] for e in log.events] == ["SKIPPED_BLOCKED:gap"]
    log = assert_parity(ts, bid, ask, variant, in_gap=gap_at(base_tick + 9))
    assert [e[7] for e in log.events] == ["SKIPPED_CONTIGUITY"]
    for code in (1, 2, 3):
        log = assert_parity(ts, bid, ask, variant, in_gap=gap_at(base_tick + 9), blocked=flagged(len(ts), {base_tick + 12}, code))
        assert [e[7] for e in log.events] == [f"SKIPPED_BLOCKED:P{code}"], "gap -> policy -> contiguity"
    log = assert_parity(ts, bid, ask, variant, trade_from=10**9, blocked=ones)
    assert [e[7] for e in log.events] == ["WARMUP_DATA"]
    ts1, bid1, ask1 = build([[110_225]], n_hist=n_hist)
    log = assert_parity(ts1, bid1, ask1, variant, blocked=np.ones(len(ts1), dtype=np.uint8))
    assert [e[7] for e in log.events] == ["LAST_TICK"]
    flag = flagged(len(ts), {base_tick + 12}, 2)
    for after, spec, side in (([[110_000, 110_001]], SPEC, "L"), ([[110_000, 110_001]], SPEC, "S"),
                              ([[110_225, 110_230]], tz.Spec(digits=5, contract_size=100_000.0, start_balance=5.0), "L"),
                              ([[110_225, 110_230]], tz.Spec(digits=5, contract_size=100_000.0, leverage=0.5), "L")):
        t2, b2, a2 = build(after, side, n_hist=n_hist)
        open_log = assert_parity(t2, b2, a2, variant, spec=spec)
        assert open_log.events[0][7] in ("SKIPPED_BEYOND_LEVEL", "SKIPPED_SIZE", "SKIPPED_MARGIN")
        log = assert_parity(t2, b2, a2, variant, spec=spec, blocked=flag)
        assert [(e[2], e[7], e[5], e[6], e[8]) for e in log.events] == [("SKIP", "SKIPPED_BLOCKED:P2", 0, 0, 0)]


@pytest.mark.parametrize("variant", PVARIANTS, ids=pid)
@pytest.mark.parametrize("seed", [3, 6])
def test_policy_random_blocked_array_nautilus_log_equals_reference(variant: tz.Variant, seed: int) -> None:
    ts, bid, ask = walk(bars=1500 if variant.adr_method == "D1" else 2400, seed=seed)
    blocked = np.random.default_rng(seed).choice(MIXED, size=len(ts), p=[0.5, 0.2, 0.15, 0.15])
    log = assert_parity(ts, bid, ask, variant, blocked=blocked)
    refused = [e for e in log.events if e[2] == "SKIP" and e[7].startswith("SKIPPED_BLOCKED:P")]
    taken = [e for e in log.events if e[2] == "ENTRY"]
    assert len(refused) >= 3 and len(taken) >= 3, (len(refused), len(taken))
    assert all(e[7] == f"SKIPPED_BLOCKED:P{blocked[e[0]]}" for e in refused) and all(blocked[e[0]] == 0 for e in taken)


# --- chunked feeding (``nautilus_feed.run_chunked``): the log must not depend on the chunk size --------------------------


def log_key(log: tz.Log) -> tuple[str, str, str]:
    """Exact comparison including NaN and float bits (``repr`` of every row)."""
    return repr(log.events), repr(log.bars), repr(log.costs)


@pytest.mark.parametrize("variant", [D1_TP1, H1_TP3], ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
@pytest.mark.parametrize("seed", [1, 3])
def test_chunk_size_does_not_change_the_log_also_with_costs_and_a_blocked_array(variant: tz.Variant, seed: int) -> None:
    ts, bid, ask, spec, costs = cost_case("fx-ss06a", seed)
    day = ts + SHIFT
    rng = np.random.default_rng(seed + 100)
    flags = np.where(rng.random(len(ts)) < 0.45, rng.integers(1, 4, len(ts)), 0).astype(np.uint8)
    cases: dict[str, dict[str, Any]] = {"plain": {}, "costs": {"costs": costs}, "blocked": {"blocked": flags}, "both": {"costs": costs, "blocked": flags}}
    for label, kw in cases.items():
        base = tn.run(ts, ts, bid, ask, day, variant, spec, **kw)  # default chunk: every tick of the walk in one chunk
        assert any(e[2] == "ENTRY" for e in base.events), label
        if "costs" in kw:
            assert any(r[1] != 0 for r in base.costs), label
        if "blocked" in kw:
            assert any(e[7].startswith("SKIPPED_BLOCKED:P") for e in base.events), label
        for chunk in (997, 10_000):
            assert log_key(tn.run(ts, ts, bid, ask, day, variant, spec, chunk_ticks=chunk, **kw)) == log_key(base), (label, chunk)
        want = tz.run(ts, ts, bid, ask, day, variant, spec, **kw)
        assert base.events == want.events, (label, first_difference(base, want))  # and the chunked log is still the reference's
