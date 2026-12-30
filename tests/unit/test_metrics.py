"""Trades, reconciliation, equity and the metric table: every expected number below is derived by hand in a comment.

Evidence layers (none of them is a round trip of the module's own arithmetic):
* hand-built logs in the exact tuple layout of each of the four references, with hand-computed answers;
* the Troika and Turtle references run on small scripted tick series, asserted against hand-computed numbers;
* the references run on random walks with real cost scenarios: every trade is re-derived from the tick arrays and a
  brute-force rollover count, and the BALANCE FINGERPRINT is checked (see ``test_balance_fingerprint``);
* metrics on fixed trade lists with hand-computed answers.
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import math
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from vektorix.backtest import breakout_reference as br
from vektorix.backtest import costs as cm
from vektorix.backtest import metrics as mx
from vektorix.backtest import nr_reference as nr
from vektorix.backtest import troika_reference as tz
from vektorix.backtest import turtle_reference as tr

_spec = importlib.util.spec_from_file_location("trial_run_under_test", Path(__file__).resolve().parents[2] / "scripts" / "trial_run.py")
assert _spec is not None and _spec.loader is not None
trial_run: Any = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(trial_run)  # the file writer of the real runner, so the CSV format under test is the real one

H1 = 3_600_000
MIN = 60_000
T0 = 1_500_000_000_000
SV = 0.01  # account currency per point for one lot step of a EURUSD-like 5-digit symbol with contract 100 000


def approx(x: float) -> Any:
    return pytest.approx(x, abs=1e-9, rel=0)


# ---------------------------------------------------------------------------------------------------------------------
# hand-built logs in the layout of each reference

TAIL: dict[str, tuple[int, ...]] = {"turtle": (), "breakout": (0,), "troika": (0,), "nr": (0, 0, 0, 0)}
STRATEGIES = list(TAIL)


def ev(strategy: str, tick: int, kind: str, side: str, price: int, stop: int, steps: int, reason: str) -> tuple[Any, ...]:
    return (tick, T0 + tick * MIN, kind, side, price, stop, steps, reason, *TAIL[strategy])


def hand_log(strategy: str) -> tuple[list[tuple[Any, ...]], list[tuple[int, int, int, int, float, float]]]:
    """Five positions (hand numbers in ``HAND``), the last two on one tick (exit first), with the other row kinds mixed in."""
    e = [
        ev(strategy, 5, "SKIP", "L", 110_000, 0, 0, "WARMUP_DATA"),
        ev(strategy, 10, "ENTRY", "L", 110_000, 109_800, 20, "SIGNAL"),
        ev(strategy, 50, "EXIT", "L", 110_500, 109_800, 20, "TP"),
        ev(strategy, 60, "ENTRY", "S", 110_600, 110_800, 10, "SIGNAL"),
        ev(strategy, 90, "EXIT", "S", 110_800, 110_800, 10, "SL"),
        ev(strategy, 100, "ENTRY", "L", 111_000, 110_900, 5, "SIGNAL"),
        ev(strategy, 120, "EXIT", "L", 111_000, 110_900, 5, "SL"),
        ev(strategy, 130, "ENTRY", "L", 111_000, 110_800, 15, "SIGNAL"),
        ev(strategy, 160, "EXIT", "L", 111_100, 110_800, 15, "TP"),
        ev(strategy, 160, "ENTRY", "S", 111_500, 111_700, 8, "SIGNAL"),  # reversal on the exit tick
        ev(strategy, 200, "EXIT", "S", 111_450, 111_700, 8, "END_OF_TEST"),
    ]
    if strategy == "troika":
        e.insert(2, ev(strategy, 30, "MODIFY", "L", 110_300, 110_000, 20, "BREAKEVEN"))
    if strategy == "nr":
        e.insert(0, ev(strategy, 2, "PENDING", "LS", 0, 0, 0, "NR5"))
        e.insert(1, ev(strategy, 3, "CANCEL", "-", 0, 0, 0, "REPLACED"))
    # exit tick, entry slip, exit slip, swap weight, swap_usd (signed), commission_usd (positive amount)
    c = [(50, 10, 10, 0, 0.0, 1.4), (90, 10, 10, 1, -0.14, 0.7), (120, 0, 0, 0, 0.0, 0.0),
         (160, 10, 10, 3, -0.585, 1.05), (200, 10, 10, 0, 0.0, 0.56)]
    return e, c


# per position: side, entry_booked, exit_booked, gross, slippage, swap, commission, net, initial risk, R, holding minutes
# A  long 20 steps 110_000 -> 110_500: gross 500 * 20 * 0.01 = 100.0; slip 2 * 10 pts * 20 * 0.01 = 4.0; commission 7 * 0.20 lot = 1.4
#    net 100 - 4 - 1.4 = 94.6; risk |110_000 - 109_800| * 20 * 0.01 = 40.0; R 94.6 / 40 = 2.365
# B  short 10 steps 110_600 -> 110_800: gross -200 * 10 * 0.01 = -20.0; slip -2.0; swap -1.4 * 1 * 10 * 0.01 = -0.14; comm 0.7
#    net -20 - 2 - 0.14 - 0.7 = -22.84; risk 200 * 10 * 0.01 = 20.0; R -1.142; booked entry 110_590 (sold lower), exit 110_810
# C  long 5 steps, entry = exit, no cost: net 0.0; risk 100 * 5 * 0.01 = 5.0; R 0.0
# D  long 15 steps 111_000 -> 111_100, Wednesday swap weight 3: gross 100 * 15 * 0.01 = 15.0; slip -3.0;
#    swap -1.3 * 3 * 15 * 0.01 = -0.585; comm 7 * 0.15 = 1.05; net 15 - 3 - 0.585 - 1.05 = 10.365; risk 200 * 15 * 0.01 = 30; R 0.3455
# E  short 8 steps 111_500 -> 111_450 END_OF_TEST: gross +50 * 8 * 0.01 = 4.0; slip -1.6; comm 7 * 0.08 = 0.56; net 1.84; risk 16; R 0.115
HAND = [
    (+1, 110_010, 110_490, 100.0, -4.0, 0.0, -1.4, 94.6, 40.0, 2.365, 40),
    (-1, 110_590, 110_810, -20.0, -2.0, -0.14, -0.7, -22.84, 20.0, -1.142, 30),
    (+1, 111_000, 111_000, 0.0, 0.0, 0.0, 0.0, 0.0, 5.0, 0.0, 20),
    (+1, 111_010, 111_090, 15.0, -3.0, -0.585, -1.05, 10.365, 30.0, 0.3455, 30),
    (-1, 111_490, 111_460, 4.0, -1.6, 0.0, -0.56, 1.84, 16.0, 0.115, 40),
]


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_hand_built_log_of_every_layout(strategy: str) -> None:
    events, costs = hand_log(strategy)
    trades = mx.trades_from_log(strategy, events, costs, 5, 100_000.0)
    assert len(trades) == 5
    for t, (side, eb, xb, gross, slip, swap, comm, net, risk, r, minutes) in zip(trades, HAND, strict=True):
        assert (t.side, t.entry_booked, t.exit_booked) == (side, eb, xb)
        assert t.step_value == SV
        assert t.gross_usd == approx(gross) and t.slippage_usd == approx(slip) and t.swap_usd == approx(swap)
        assert t.commission_usd == approx(comm) and t.net_usd == approx(net)
        assert t.initial_risk_usd == approx(risk) and t.r_multiple == approx(r)
        assert t.holding_ms == minutes * MIN
    assert [t.exit_reason for t in trades] == ["TP", "SL", "SL", "TP", "END_OF_TEST"]
    assert [t.swap_weight for t in trades] == [0, 1, 0, 3, 0]
    assert trades[3].exit_tick == trades[4].entry_tick == 160, "reversal: the exit and the next entry share a tick"
    assert sum(t.net_usd for t in trades) == approx(83.965)  # 94.6 - 22.84 + 0 + 10.365 + 1.84


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_hand_built_log_reconciles_and_balance_steps_at_every_exit(strategy: str) -> None:
    trades = mx.trades_from_log(strategy, *hand_log(strategy), 5, 100_000.0)
    rec = mx.reconcile(trades)
    assert rec.ok and rec.max_abs_residual <= 1e-9 and rec.n_trades == 5
    curve = mx.balance_curve(trades, 10_000.0)
    assert [ms for ms, _ in curve] == [T0 + k * MIN for k in (50, 90, 120, 160, 200)]
    for (_, b), want in zip(curve, (10_094.6, 10_071.76, 10_071.76, 10_082.125, 10_083.965), strict=True):
        assert b == approx(want)


@pytest.mark.parametrize("strategy", STRATEGIES)
def test_the_wrong_column_count_for_the_layout_is_refused(strategy: str) -> None:
    events, costs = hand_log(strategy)
    other = "nr" if strategy != "nr" else "turtle"
    with pytest.raises(mx.LogError, match="columns"):
        mx.trades_from_log(other, events, costs, 5, 100_000.0)
    with pytest.raises(mx.LogError, match="costs row"):
        mx.trades_from_log(strategy, events, [c[:5] for c in costs], 5, 100_000.0)


def test_unknown_strategy_and_event_kind_are_refused() -> None:
    events, costs = hand_log("turtle")
    with pytest.raises(mx.LogError, match="unknown strategy"):
        mx.trades_from_log("renko", events, costs, 5, 100_000.0)
    bad = [*events, ev("turtle", 300, "EXPLODE", "L", 0, 0, 0, "x")]
    with pytest.raises(mx.LogError, match="unknown event kind"):
        mx.trades_from_log("turtle", bad, costs, 5, 100_000.0)


# --- pairing errors ------------------------------------------------------------------------------------------------------


def test_exit_without_entry_raises() -> None:
    events, costs = hand_log("turtle")
    with pytest.raises(mx.LogError, match="without an open position"):
        mx.trades_from_log("turtle", [e for e in events if not (e[2] == "ENTRY" and e[0] == 10)], costs, 5, 100_000.0)


def test_two_entries_in_a_row_raise() -> None:
    events, costs = hand_log("turtle")
    doubled = [e for e in events if not (e[2] == "EXIT" and e[0] == 50)]
    with pytest.raises(mx.LogError, match="still open"):
        mx.trades_from_log("turtle", doubled, costs, 5, 100_000.0)


def test_a_position_that_is_never_closed_raises() -> None:
    events, costs = hand_log("turtle")
    with pytest.raises(mx.LogError, match="never closed"):
        mx.trades_from_log("turtle", events[:-1], costs[:-1], 5, 100_000.0)


def test_costs_row_count_mismatch_raises() -> None:
    events, costs = hand_log("turtle")
    with pytest.raises(mx.LogError, match="costs rows"):
        mx.trades_from_log("turtle", events, costs[:-1], 5, 100_000.0)
    with pytest.raises(mx.LogError, match="costs rows"):
        mx.trades_from_log("turtle", events, [*costs, costs[-1]], 5, 100_000.0)


def test_costs_row_of_another_exit_tick_raises() -> None:
    events, costs = hand_log("turtle")
    swapped = [costs[1], costs[0], *costs[2:]]
    with pytest.raises(mx.LogError, match="belongs to exit tick"):
        mx.trades_from_log("turtle", events, swapped, 5, 100_000.0)
    shifted = [(costs[0][0] + 1, *costs[0][1:]), *costs[1:]]
    with pytest.raises(mx.LogError, match="belongs to exit tick"):
        mx.trades_from_log("turtle", events, shifted, 5, 100_000.0)


def test_inconsistent_entry_exit_rows_raise() -> None:
    events, costs = hand_log("turtle")
    wrong_side = [(*e[:3], "S", *e[4:]) if (e[2] == "EXIT" and e[0] == 50) else e for e in events]
    with pytest.raises(mx.LogError, match="side or size"):
        mx.trades_from_log("turtle", wrong_side, costs, 5, 100_000.0)
    wrong_size = [(*e[:6], 19, *e[7:]) if (e[2] == "EXIT" and e[0] == 50) else e for e in events]
    with pytest.raises(mx.LogError, match="side or size"):
        mx.trades_from_log("turtle", wrong_size, costs, 5, 100_000.0)
    early = [(e[0] - 100, e[1] - 100 * MIN, *e[2:]) if (e[2] == "EXIT" and e[0] == 50) else e for e in events]
    with pytest.raises(mx.LogError, match="before the ENTRY"):
        mx.trades_from_log("turtle", early, costs, 5, 100_000.0)
    backwards = [e for e in events if not (e[2] == "ENTRY" and e[0] == 60)] + [ev("turtle", 70, "ENTRY", "S", 110_600, 110_800, 10, "SIGNAL")]
    with pytest.raises(mx.LogError):
        mx.trades_from_log("turtle", backwards, costs, 5, 100_000.0)
    with pytest.raises(mx.LogError, match="negative"):
        mx.trades_from_log("turtle", events, [(50, -1, 10, 0, 0.0, 1.4), *costs[1:]], 5, 100_000.0)


# ---------------------------------------------------------------------------------------------------------------------
# reconciliation fails when something is wrong


def test_reconciliation_fails_when_a_component_or_the_net_is_tampered() -> None:
    trades = mx.trades_from_log("turtle", *hand_log("turtle"), 5, 100_000.0)
    assert mx.reconcile(trades).ok
    for field, delta in (("swap_usd", 0.01), ("commission_usd", -0.02), ("slippage_usd", 0.5), ("gross_usd", 1e-6), ("net_usd", 0.01)):
        bad = [trades[0], replace(trades[1], **{field: getattr(trades[1], field) + delta}), *trades[2:]]
        rec = mx.reconcile(bad)
        assert not rec.ok and rec.worst_index == 1 and rec.max_abs_residual == pytest.approx(abs(delta), rel=1e-6), field
        with pytest.raises(ValueError, match="UNEXPLAINED"):
            mx.assert_reconciled(bad)
    assert mx.assert_reconciled(trades).ok


def test_a_tampered_cost_row_is_caught_by_the_cost_model_check() -> None:
    """The identity alone cannot see a wrong cost row (net uses the same row); the scenario recomputation does."""
    ts = T0 + np.arange(0, 400, dtype=np.int64) * MIN
    model = cm.Costs(cm.scenario("SS06B", "SWAPCUR", "EURUSD"), *cm.rollovers(int(ts[0]), int(ts[-1])))
    # one long, 20 steps, ticks 10..50, SS06B: slip 10 + 10, commission 7 * 0.20 = 1.4, EURUSD long swap -5.6 / lot / night
    events = [ev("turtle", 10, "ENTRY", "L", 110_000, 109_800, 20, "SIGNAL"), ev("turtle", 50, "EXIT", "L", 110_500, 109_800, 20, "TP")]
    good = mx.trades_from_log("turtle", events, [(50, 10, 10, 0, 0.0, 1.4)], 5, 100_000.0)
    rec = mx.reconcile(good, model)
    assert rec.ok and rec.max_model_residual is not None and rec.max_model_residual <= 1e-12 and rec.model_mismatches == 0
    for row in ((50, 10, 10, 0, 0.0, 1.5), (50, 10, 10, 0, -0.01, 1.4), (50, 10, 10, 1, 0.0, 1.4), (50, 11, 10, 0, 0.0, 1.4), (50, 10, 9, 0, 0.0, 1.4)):
        bad = mx.trades_from_log("turtle", events, [row], 5, 100_000.0)
        assert mx.reconcile(bad).ok, "the identity is blind to a consistent wrong row"
        assert not mx.reconcile(bad, model).ok, row


# ---------------------------------------------------------------------------------------------------------------------
# Troika on a scripted tick series: hand numbers, an end-of-test close and a Wednesday triple swap

DAY = 86_400_000
B0, RNG = 110_000, 300
MIRROR = 2 * B0 + RNG
TZ_SPEC = tz.Spec(digits=5, contract_size=100_000.0)
TZ_T0 = 1_500_000_000_000 // DAY * DAY + 21 * H1  # 21:00 UTC
SIG = [[110_050, 110_040, 110_120, 110_100], [110_100, 110_090, 110_180, 110_160], [110_160, 110_150, 110_230, 110_220]]


def _hist(n: int) -> list[list[int]]:
    green = [B0 + 10, B0, B0 + RNG, B0 + RNG - 10]
    red = [B0 + RNG - 10, B0 + RNG, B0, B0 + 10]
    return [red if k % 2 == 0 else green for k in range(n)]


def _feed(bars: list[list[int]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ts = [TZ_T0 + h * H1 + k * 60_000 for h, bar in enumerate(bars) for k in range(len(bar))]
    bid = np.array([p for bar in bars for p in bar], dtype=np.int64)
    return np.array(ts, dtype=np.int64), bid, bid + 8


def _utc(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%d %H:%M")


@pytest.mark.parametrize("side", ["L", "S"])
def test_troika_end_of_test_close_with_a_wednesday_triple_swap(side: str) -> None:
    # Entry tick Tuesday 2017-07-25 21:00 UTC (opened exactly at Tuesday's rollover: not charged), last tick Wednesday
    # 2017-07-26 21:03 UTC: Wednesday's rollover counts, weight 3. GBPUSD SS06B / SWAPCUR: slip 10 + 10, commission 7 / lot,
    # swap long -1.3, short -1.4 points per lot per night.
    flat = [[110_235, 110_236, 110_234, 110_235]] * 24
    bars = _hist(189) + SIG + [[110_225, 110_230, 110_240, 110_235], *flat]
    if side == "S":
        bars = [[MIRROR - p for p in bar] for bar in bars]
    ts, bid, ask = _feed(bars)
    ts = ts + 3 * DAY
    assert _utc(int(ts[4 * 192])) == "2017-07-25 21:00" and _utc(int(ts[-1])) == "2017-07-26 21:03"
    model = cm.Costs(cm.scenario("SS06B", "SWAPCUR", "GBPUSD"), *cm.rollovers(int(ts[0]), int(ts[-1])))
    log = tz.run(ts, ts, bid, ask, ts + 3 * H1, tz.Variant("D1", 1), TZ_SPEC, costs=model)
    trades = mx.trades_from_log("troika", log.events, log.costs, 5, 100_000.0)
    assert len(trades) == 1
    t = trades[0]
    assert t.exit_reason == "END_OF_TEST" and t.exit_tick == len(ts) - 1 and t.swap_weight == 3
    if side == "L":
        # hand: fill = ask 110_233, SL = lowest low 110_040 - 20 = 110_020, distance 213, steps = floor(100 / (213 * 0.01)) = 46
        # exit = last bid 110_235; booked 110_243 -> 110_225; gross 2 * 46 * 0.01 = 0.92; slip -20 * 0.46 = -9.2;
        # swap -1.3 * 3 * 46 * 0.01 = -1.794; commission 7 * 0.46 = 3.22; net 0.92 - 9.2 - 1.794 - 3.22 = -13.294
        assert (t.side, t.steps, t.entry_px, t.stop_px, t.exit_px) == (1, 46, 110_233, 110_020, 110_235)
        assert (t.entry_booked, t.exit_booked) == (110_243, 110_225)
        assert t.gross_usd == approx(0.92) and t.slippage_usd == approx(-9.2) and t.swap_usd == approx(-1.794)
        assert t.commission_usd == approx(-3.22) and t.net_usd == approx(-13.294)
        assert t.initial_risk_usd == approx(97.98) and t.r_multiple == approx(-13.294 / 97.98)  # 213 * 0.46
    else:
        # hand: fill = bid 110_075, SL = highest high 110_260 + 20 = 110_280, distance 205, steps = floor(100 / 2.05) = 48
        # exit = last ask 110_073; booked entry 110_065 (sold lower), exit 110_083; gross -(110_073 - 110_075) * 0.48 = 0.96;
        # slip -9.6; swap -1.4 * 3 * 48 * 0.01 = -2.016; commission 3.36; net 0.96 - 9.6 - 2.016 - 3.36 = -14.016
        assert (t.side, t.steps, t.entry_px, t.stop_px, t.exit_px) == (-1, 48, 110_075, 110_280, 110_073)
        assert (t.entry_booked, t.exit_booked) == (110_065, 110_083)
        assert t.gross_usd == approx(0.96) and t.slippage_usd == approx(-9.6) and t.swap_usd == approx(-2.016)
        assert t.commission_usd == approx(-3.36) and t.net_usd == approx(-14.016)
    assert mx.reconcile(trades, model).ok


def test_turtle_gap_through_the_stop_loses_two_hundred_r() -> None:
    # Steady rise of 3 points per tick, 4 ticks per hourly bar: every true range is 12, ATR 12, stop distance round(2 * 12) = 24.
    # Long opens at the ask of tick 404: 110_000 + 3 * 404 + 8 = 111_220, SL 111_196, steps = floor(100 / (24 * 0.01)) = 416.
    # Tick 480 gaps 5 000 points down: bid = 110_000 + 3 * 479 - 5 000 = 106_437 (exit at the tick bid, not at the stop).
    n = 140 * 4
    ts = 1_500_000_000_000 // H1 * H1 + np.arange(n, dtype=np.int64) * (H1 // 4)
    bid = 110_000 + np.arange(n, dtype=np.int64) * 3
    bid[480:] = bid[479] - 5_000 - np.arange(n - 480, dtype=np.int64) * 3
    model = cm.Costs(cm.scenario("SS06B", "SWAPCUR", "EURUSD"), *cm.rollovers(int(ts[0]), int(ts[-1])))
    log = tr.run(ts, ts, bid, bid + 8, H1, tr.Spec(digits=5, contract_size=100_000.0), costs=model)
    trades = mx.trades_from_log("turtle", log.events, log.costs, 5, 100_000.0)
    assert len(trades) == 1
    t = trades[0]
    # gross (106 437 - 111 220) * 416 * 0.01 = -4 783 * 4.16 = -19 897.28; slip -20 * 4.16 = -83.2; the trade spans Tuesday's
    # rollover only (weight 1): swap -5.6 * 416 * 0.01 = -23.296; commission 7 * 4.16 = 29.12
    assert (t.steps, t.entry_px, t.stop_px, t.exit_px, t.exit_reason, t.swap_weight) == (416, 111_220, 111_196, 106_437, "SL", 1)
    assert t.gross_usd == approx(-19_897.28) and t.slippage_usd == approx(-83.2) and t.swap_usd == approx(-23.296)
    assert t.commission_usd == approx(-29.12) and t.net_usd == approx(-20_032.896)
    assert t.initial_risk_usd == approx(99.84) and t.r_multiple == approx(-20_032.896 / 99.84)
    assert mx.reconcile(trades, model).ok
    # the account is below zero afterwards: every ratio on the daily returns is undefined, nothing is NaN
    e = mx.daily_equity(trades, 10_000.0, [int(ts[-1])], [int(bid[-1])], [int(bid[-1]) + 8], SV)
    assert e == [approx(-10_032.896)]
    m = mx.metrics(trades, [10_000.0, e[0], e[0]], 10_000.0)
    assert m["sharpe"] is None and m["sortino"] is None
    json.dumps(m, allow_nan=False)


# ---------------------------------------------------------------------------------------------------------------------
# the four references on random walks with real cost scenarios

TickSet = tuple[np.ndarray, np.ndarray, np.ndarray]


@cache
def _walk(bars: int, per_bar: int, seed: int, step: int = 9, spread: int = 8) -> TickSet:
    rng = np.random.default_rng(seed)
    n = bars * per_bar
    ts = 1_500_000_000_000 // H1 * H1 + np.arange(n, dtype=np.int64) * (H1 // per_bar)
    bid = 110_000 + np.cumsum(rng.integers(-step, step + 1, n)).astype(np.int64)
    return ts, bid, bid + spread


@dataclass(frozen=True)
class Case:
    strategy: str
    walk: tuple[int, int, int]  # bars, ticks per bar, seed
    symbol: str = "EURUSD"
    cost: str = "SS06B"
    swap: str = "SWAPCUR"

    @property
    def ticks(self) -> TickSet:
        return _walk(*self.walk)

    @property
    def gold(self) -> bool:
        return self.symbol == "XAUUSD"


CASES: dict[str, Case] = {
    "turtle": Case("turtle", (1500, 40, 5)),
    "turtle-gold": Case("turtle", (1500, 40, 5), symbol="XAUUSD", cost="SS06A"),
    "breakout": Case("breakout", (4000, 40, 11)),
    "nr-hard": Case("nr", (2400, 12, 21)),
    "nr-close": Case("nr", (2400, 12, 21)),
    "troika-d1": Case("troika", (1440, 40, 1)),
    "troika-h1": Case("troika", (1440, 40, 1)),
}
CASE_NAMES = list(CASES)


def _run(name: str, start_balance: float, model: cm.Costs) -> Any:
    case = CASES[name]
    ts, bid, ask = case.ticks
    eur = case.symbol != "XAUUSD"
    kw: dict[str, Any] = {"digits": 5 if eur else 3, "contract_size": 100_000.0 if eur else 100.0, "start_balance": start_balance}
    if case.strategy == "turtle":
        return tr.run(ts, ts, bid, ask, H1, tr.Spec(**kw), costs=model)
    if case.strategy == "breakout":
        return br.run(ts, ts, bid, ask, H1, br.Spec(**kw), br.Variant(2), costs=model)
    if case.strategy == "nr":
        return nr.run(ts, ts, bid, ask, H1, nr.Spec(**kw), nr.Variant(None, False) if name == "nr-hard" else nr.Variant(20, True), costs=model)
    return tz.run(ts, ts, bid, ask, ts + 3 * H1, tz.Variant("D1" if name == "troika-d1" else "H1", 1), tz.Spec(**kw), costs=model)


def _model(case: Case) -> cm.Costs:
    ts = case.ticks[0]
    return cm.Costs(cm.scenario(case.cost, case.swap, case.symbol), *cm.rollovers(int(ts[0]), int(ts[-1])))


@cache
def _run_case(name: str, start_balance: float) -> tuple[Case, Any, list[mx.Trade], cm.Costs]:
    """The reference's log on raw (unstressed) ticks with a real cost scenario, and the trades built from it."""
    case = CASES[name]
    model = _model(case)
    log = _run(name, start_balance, model)
    digits, size = (5, 100_000.0) if not case.gold else (3, 100.0)
    return case, log, mx.trades_from_log(case.strategy, log.events, log.costs, digits, size), model


def _expected_steps(balance: float, distance: int, step_value: float) -> int:
    """The sizing rule that all four references document: 1% of the realised balance over the stop distance, floored."""
    return min(math.floor(0.01 * balance / (distance * step_value) + 1e-9), 20_000)


def _brute_force_weight(model: cm.Costs, open_ms: int, close_ms: int) -> int:
    return sum(w for r, w in zip(model.roll_ms, model.roll_w, strict=True) if open_ms < r <= close_ms)


@pytest.mark.parametrize("start_balance", [10_000.0, 500_000.0])
@pytest.mark.parametrize("name", CASE_NAMES)
def test_balance_fingerprint(name: str, start_balance: float) -> None:
    """``start_balance + cumulative net`` must reproduce the balance the reference used to size each next entry.

    The references keep ``balance`` in a local variable and do not return it, so the check uses the SIZE SEQUENCE as the
    fingerprint of the ledger's PnL: before entry k the realised balance is ``start + sum(net of positions 0..k-1)``;
    the logged lot steps of entry k must equal ``min(floor(0.01 * balance / (|fill - stop| * step_value) + 1e-9), 20000)``.
    A wrong net (slippage, swap, commission or price arithmetic) that moves the balance by more than the width of one size
    step (about ``100 * distance * step_value`` USD) breaks this at a later entry; the independent per-trade recomputation
    below covers the smaller errors.
    """
    _, _, trades, model = _run_case(name, start_balance)
    assert len(trades) >= 5, "the walk must trade for this test to mean anything"
    sv = trades[0].step_value
    balance = start_balance
    for k, t in enumerate(trades):
        assert t.steps == _expected_steps(balance, abs(t.entry_px - t.stop_px), sv), (name, k, balance)
        balance += t.net_usd
    assert mx.reconcile(trades, model).ok
    assert balance == approx(start_balance + sum(t.net_usd for t in trades))
    assert mx.balance_curve(trades, start_balance)[-1][1] == balance


@pytest.mark.parametrize("name", CASE_NAMES)
def test_every_trade_is_rederived_from_the_ticks_and_the_cost_model(name: str) -> None:
    case, _, trades, model = _run_case(name, 10_000.0)
    ts, bid, ask = case.ticks
    sc = model.scenario
    for t in trades:
        assert int(ts[t.entry_tick]) == t.entry_ms and int(ts[t.exit_tick]) == t.exit_ms
        assert t.entry_px == (int(ask[t.entry_tick]) if t.side > 0 else int(bid[t.entry_tick]))  # a long buys at the ask
        if t.exit_reason == "TP":
            assert (int(bid[t.exit_tick]) >= t.exit_px) if t.side > 0 else (int(ask[t.exit_tick]) <= t.exit_px)
        else:
            assert t.exit_px == (int(bid[t.exit_tick]) if t.side > 0 else int(ask[t.exit_tick]))
        spread_entry, spread_exit = int(ask[t.entry_tick] - bid[t.entry_tick]), int(ask[t.exit_tick] - bid[t.exit_tick])
        slip_in = sc.slip_points + math.floor(sc.slip_spread_mult * spread_entry + 0.5)
        slip_out = sc.slip_points + math.floor(sc.slip_spread_mult * spread_exit + 0.5)
        assert (abs(t.entry_booked - t.entry_px), abs(t.exit_booked - t.exit_px)) == (slip_in, slip_out)
        weight = _brute_force_weight(model, t.entry_ms, t.exit_ms)
        rate = sc.swap_long if t.side > 0 else sc.swap_short
        lots = t.steps * 0.01
        want = (t.side * ((t.exit_px - t.entry_px) - t.side * (slip_in + slip_out)) * t.steps * t.step_value
                + rate * weight * t.steps * t.step_value - sc.commission_per_lot * lots)
        assert t.swap_weight == weight
        assert t.net_usd == pytest.approx(want, abs=1e-9, rel=1e-12)
    assert any(t.swap_weight > 0 for t in trades)
    assert any(t.commission_usd < 0 for t in trades) == (sc.commission_per_lot > 0)


def test_the_fingerprint_catches_a_tampered_cost_row_and_the_walks_contain_weight_three() -> None:
    _, log, trades, model = _run_case("troika-d1", 10_000.0)
    assert 3 in {t.swap_weight for t in trades}, "a Wednesday triple swap occurs in this walk"
    rows = list(log.costs)
    rows[2] = (*rows[2][:5], rows[2][5] + 300.0)  # 300 USD more commission on the third position
    bad = mx.trades_from_log("troika", log.events, rows, 5, 100_000.0)
    assert not mx.reconcile(bad, model).ok, "cost model recomputation"
    balance, hits = 10_000.0, 0
    for t in bad:
        hits += t.steps != _expected_steps(balance, abs(t.entry_px - t.stop_px), t.step_value)
        balance += t.net_usd
    assert hits > 0, "balance fingerprint"


def test_metrics_of_a_reference_run_are_deterministic_and_json_safe() -> None:
    case, log, trades, _ = _run_case("nr-close", 10_000.0)
    ts, bid, ask = case.ticks
    ends, eb, ea = mx.day_ends_from_ticks(ts, bid, ask, "ny17")
    eq = mx.daily_equity(trades, 10_000.0, ends, eb, ea, trades[0].step_value)
    first = mx.metrics(trades, eq, 10_000.0)
    rebuilt = mx.trades_from_log("nr", log.events, log.costs, 5, 100_000.0)
    again = mx.metrics(rebuilt, mx.daily_equity(rebuilt, 10_000.0, ends, eb, ea, rebuilt[0].step_value), 10_000.0)
    assert first == again and json.dumps(first, allow_nan=False) == json.dumps(again, allow_nan=False)
    assert first["n_trades"] == len(trades) and first["n_days"] == len(ends)
    assert eq[-1] == approx(10_000.0 + sum(t.net_usd for t in trades)), "the last day end is the last tick: everything is closed"


# ---------------------------------------------------------------------------------------------------------------------
# metrics on fixed trade lists


def mk_trade(net: float, exit_ms: int, entry_ms: int | None = None, risk: float = 50.0, side: int = 1, steps: int = 1,
             entry_booked: int = 100_000, step_value: float = SV) -> mx.Trade:
    """A trade with the given net (all of it in ``gross_usd``) and the given initial risk."""
    entry = exit_ms - MIN if entry_ms is None else entry_ms
    return mx.Trade(entry_tick=0, exit_tick=1, entry_ms=entry, exit_ms=exit_ms, side=side, steps=steps, entry_px=entry_booked,
                    exit_px=entry_booked, entry_booked=entry_booked, exit_booked=entry_booked, stop_px=entry_booked - 1, exit_reason="X",
                    swap_weight=0, step_value=step_value, gross_usd=net, slippage_usd=0.0, swap_usd=0.0, commission_usd=0.0, net_usd=net,
                    initial_risk_usd=risk, r_multiple=net / risk if risk > 0 else None)


NETS = [100.0, -50.0, 0.0, 30.0, -20.0, -10.0, -40.0, 60.0]


def nets_to_trades(nets: list[float], start_ms: int = T0, gap_ms: int = H1) -> list[mx.Trade]:
    return [mk_trade(x, start_ms + (k + 1) * gap_ms, start_ms + k * gap_ms + MIN) for k, x in enumerate(nets)]


def test_trade_statistics_with_a_zero_trade() -> None:
    m = mx.metrics(nets_to_trades(NETS), [], 10_000.0)
    # wins 100, 30, 60 (sum 190); losses -50, -20, -10, -40 (sum -120); one zero; 8 trades
    assert (m["n_trades"], m["n_wins"], m["n_losses"], m["n_zero"]) == (8, 3, 4, 1)
    assert m["win_rate"] == 3 / 8 and m["zero_rate"] == 1 / 8
    assert m["avg_win_usd"] == approx(190 / 3) and m["avg_loss_usd"] == approx(30.0) and m["payoff_ratio"] == approx(190 / 3 / 30)
    assert m["expectancy_usd"] == approx(70 / 8)  # P_w * AvgWin - P_l * AvgLoss = 0.375 * 63.33 - 0.5 * 30 = 8.75
    assert m["expectancy_r"] == approx(8.75 / 50)  # every trade risks 50
    assert m["profit_factor"] == approx(190 / 120) and m["profit_factor_no_loss"] is False
    assert m["net_profit_usd"] == approx(70.0) and m["net_return_pct"] == approx(0.7) and m["final_balance_usd"] == approx(10_070.0)
    assert m["longest_losing_streak"] == 3, "losses at positions 5-7; the zero at position 3 ends the first run"
    assert m["avg_holding_hours"] == approx((H1 - MIN) / H1)


def test_max_balance_drawdown_by_hand() -> None:
    m = mx.metrics(nets_to_trades(NETS), [], 10_000.0)
    # balance 10000, 10100, 10050, 10050, 10080, 10060, 10050, 10010, 10070: peak 10100, trough 10010 -> 90 USD = 90 / 10100
    assert m["max_balance_dd_usd"] == approx(90.0) and m["max_balance_dd_pct"] == approx(90 / 10_100 * 100)
    seq = nets_to_trades([100.0, -50.0, -30.0, 20.0, -60.0, 200.0])
    m2 = mx.metrics(seq, [], 10_000.0)
    # 10100, 10050, 10020, 10040, 9980, 10180: the second run down 10100 -> 9980 = 120 beats 80
    assert m2["max_balance_dd_usd"] == approx(120.0) and m2["max_balance_dd_pct"] == approx(120 / 10_100 * 100)
    assert m2["max_equity_dd_usd"] is None and m2["max_equity_dd_pct"] is None, "no day supplied: equity drawdown undefined"


def test_equity_drawdown_marks_the_open_position_and_differs_from_the_balance_drawdown() -> None:
    # One long of 100 steps (1 USD per point) bought at a booked 110_000, net +50 at the close in day 4 (exit at 3_500):
    # day ends 1_000 .. 4_000 with bids 109_900, 109_500, 109_800, 120_000 (the last is ignored: the trade is closed).
    # equity = 10000 + (bid - 110000) = 9900, 9500, 9800, then the booked balance 10050.
    trade = mk_trade(50.0, exit_ms=3_500, entry_ms=500, steps=100, entry_booked=110_000)
    ends = [1_000, 2_000, 3_000, 4_000]
    eq = mx.daily_equity([trade], 10_000.0, ends, [109_900, 109_500, 109_800, 120_000], [109_908, 109_508, 109_808, 120_008], SV)
    assert eq == [approx(9_900.0), approx(9_500.0), approx(9_800.0), approx(10_050.0)]
    m = mx.metrics([trade], eq, 10_000.0)
    assert m["max_balance_dd_usd"] == 0.0 and m["max_balance_dd_pct"] == 0.0, "the realised balance never fell"
    assert m["max_equity_dd_usd"] == approx(500.0) and m["max_equity_dd_pct"] == approx(5.0), "peak 10000 (the start), trough 9500"
    assert m["recovery_factor"] == approx(50.0 / 500.0)


def test_open_short_is_marked_at_the_ask_and_the_closing_instant_counts_as_closed() -> None:
    short = mk_trade(-40.0, exit_ms=3_000, entry_ms=1_000, steps=100, entry_booked=110_000, side=-1)
    ends = [500, 1_000, 2_000, 3_000, 4_000]
    bids, asks = [1, 109_000, 109_000, 1, 1], [1, 110_100, 110_300, 1, 1]
    eq = mx.daily_equity([short], 10_000.0, ends, bids, asks, SV)
    # day 500: before the entry -> 10000; day 1000: entry at the same ms counts as open: -(110_100 - 110_000) = -100;
    # day 2000: -(110_300 - 110_000) = -300; day 3000: exit at the same ms counts as closed -> balance 9960; day 4000: 9960
    assert eq == [approx(10_000.0), approx(9_900.0), approx(9_700.0), approx(9_960.0), approx(9_960.0)]


def test_daily_equity_rejects_unordered_input() -> None:
    t = mk_trade(1.0, exit_ms=10)
    with pytest.raises(ValueError, match="strictly increasing"):
        mx.daily_equity([t], 1.0, [5, 5], [1, 1], [1, 1], SV)
    with pytest.raises(ValueError, match="same length"):
        mx.daily_equity([t], 1.0, [5, 6], [1], [1, 1], SV)
    with pytest.raises(ValueError, match="exit order"):
        mx.daily_equity([mk_trade(1.0, exit_ms=20), mk_trade(1.0, exit_ms=10, entry_ms=1)], 1.0, [5], [1], [1], SV)
    with pytest.raises(ValueError, match="overlap"):
        mx.daily_equity([mk_trade(1.0, exit_ms=20, entry_ms=1), mk_trade(1.0, exit_ms=30, entry_ms=10)], 1.0, [5], [1], [1], SV)


def test_sharpe_and_sortino_on_a_five_day_series_by_hand() -> None:
    # start 100; equity 110, 99, 118.8, 118.8, 112.86 -> daily returns +0.10, -0.10, +0.20, 0, -0.05
    # mean 0.15 / 5 = 0.03; deviations 0.07, -0.13, 0.17, -0.03, -0.08; squares sum 0.0049 + 0.0169 + 0.0289 + 0.0009 + 0.0064 = 0.058
    # sample variance 0.058 / 4 = 0.0145 -> Sharpe = 0.03 / sqrt(0.0145) * sqrt(252)
    # downside: min(r, 0)^2 = 0.01, 0.0025 -> mean over the 5 days 0.0125 / 5 = 0.0025 -> deviation 0.05 -> Sortino = 0.03 / 0.05 * sqrt(252)
    # literal "std of the negative returns": -0.10, -0.05 -> variance 2 * 0.025^2 / 1 = 0.00125 -> 0.03 / sqrt(0.00125) * sqrt(252)
    m = mx.metrics([], [110.0, 99.0, 118.8, 118.8, 112.86], 100.0)
    assert m["sharpe"] == pytest.approx(0.03 / math.sqrt(0.0145) * math.sqrt(252), rel=1e-9)
    assert m["sortino"] == pytest.approx(0.6 * math.sqrt(252), rel=1e-9)
    assert m["sortino_neg_std"] == pytest.approx(0.03 / math.sqrt(0.00125) * math.sqrt(252), rel=1e-9)
    assert m["n_days"] == 5


def test_days_without_change_are_included_in_the_return_series() -> None:
    # equity 110, 110, 110, 121 from 100: returns +0.1, 0, 0, +0.1 -> mean 0.05, squared deviations 4 * 0.0025 = 0.01, variance 0.01 / 3;
    # with the two flat days dropped (110, 121) the two returns are equal (zero variance), so the flat days change the answer
    with_flat = mx.metrics([], [110.0, 110.0, 110.0, 121.0], 100.0)
    without = mx.metrics([], [110.0, 121.0], 100.0)  # +0.1, +0.1: zero variance
    assert with_flat["sharpe"] == pytest.approx(0.05 / math.sqrt(0.01 / 3) * math.sqrt(252), rel=1e-9)
    assert without["sharpe"] is None


def test_degenerate_cases_are_none_not_nan() -> None:
    empty = mx.metrics([], [], 10_000.0)
    assert empty["n_trades"] == 0 and empty["net_profit_usd"] == 0.0 and empty["longest_losing_streak"] == 0
    assert empty["monthly_returns"] == [] and empty["max_balance_dd_usd"] == 0.0
    for key in ("win_rate", "zero_rate", "avg_win_usd", "avg_loss_usd", "payoff_ratio", "expectancy_usd", "expectancy_r", "profit_factor",
                "sharpe", "sortino", "sortino_neg_std", "max_equity_dd_pct", "max_equity_dd_usd", "recovery_factor", "avg_holding_hours"):
        assert empty[key] is None, key
    assert empty["profit_factor_no_loss"] is False
    flat = mx.metrics([], [10_000.0] * 5, 10_000.0)  # zero variance
    assert flat["sharpe"] is None and flat["sortino"] is None and flat["max_equity_dd_usd"] == 0.0 and flat["recovery_factor"] is None
    growth = mx.metrics([], [10_100.0, 10_201.0, 10_303.01, 10_406.0401], 10_000.0)  # constant 1% return up to rounding noise
    assert growth["sharpe"] is None and growth["sortino"] is None
    assert mx.metrics([], [10_100.0], 10_000.0)["sharpe"] is None, "one day is not enough for a standard deviation"
    one_win = mx.metrics(nets_to_trades([25.0]), [10_025.0], 10_000.0)
    assert one_win["profit_factor"] is None and one_win["profit_factor_no_loss"] is True
    assert one_win["win_rate"] == 1.0 and one_win["avg_loss_usd"] is None and one_win["payoff_ratio"] is None
    assert one_win["expectancy_usd"] == 25.0 and one_win["expectancy_r"] == 0.5
    one_loss = mx.metrics(nets_to_trades([-25.0]), [9_975.0], 10_000.0)
    assert one_loss["profit_factor"] == 0.0 and one_loss["profit_factor_no_loss"] is False and one_loss["payoff_ratio"] is None
    assert one_loss["longest_losing_streak"] == 1 and one_loss["win_rate"] == 0.0
    zeros = mx.metrics(nets_to_trades([0.0, 0.0]), [], 10_000.0)
    assert zeros["profit_factor"] is None and zeros["profit_factor_no_loss"] is False
    assert zeros["win_rate"] == 0.0 and zeros["zero_rate"] == 1.0 and zeros["expectancy_usd"] == 0.0
    for m in (empty, flat, growth, one_win, one_loss, zeros):
        json.dumps(m, allow_nan=False)


def test_an_undefined_r_multiple_makes_expectancy_r_undefined() -> None:
    trades = [mk_trade(10.0, 1_000), mk_trade(5.0, 2_000, risk=0.0)]
    assert trades[1].r_multiple is None
    assert mx.metrics(trades, [], 100.0)["expectancy_r"] is None


def _ms(y: int, mo: int, d: int, h: int = 0, mi: int = 0, s: int = 0) -> int:
    return int(datetime(y, mo, d, h, mi, s, tzinfo=UTC).timestamp()) * 1000


def test_monthly_returns_across_month_boundaries_and_an_empty_month() -> None:
    # start 10000. Jan: +100 and -50 (the second at 23:59:59 on 31 Jan) -> +50 = 0.5 % of 10000.
    # Feb: +100.5 exactly at 00:00:00 on 1 Feb -> 1.0 % of the balance 10050. Mar: nothing -> 0.0 (listed).
    # Apr: -101.505 -> -1.0 % of 10150.5.
    trades = [mk_trade(100.0, _ms(2016, 1, 15, 10)), mk_trade(-50.0, _ms(2016, 1, 31, 23, 59, 59)), mk_trade(100.5, _ms(2016, 2, 1)),
              mk_trade(-101.505, _ms(2016, 4, 20))]
    got = mx.metrics(trades, [], 10_000.0)["monthly_returns"]
    want = [("2016-01", 2, 50.0, 0.5), ("2016-02", 1, 100.5, 1.0), ("2016-03", 0, 0.0, 0.0), ("2016-04", 1, -101.505, -1.0)]
    assert [(g["month"], g["trades"]) for g in got] == [(w[0], w[1]) for w in want]
    for g, w in zip(got, want, strict=True):
        assert g["net_usd"] == approx(w[2]) and g["return_pct"] == approx(w[3])


def test_monthly_returns_over_a_year_boundary() -> None:
    trades = [mk_trade(10.0, _ms(2016, 12, 31, 23)), mk_trade(-20.0, _ms(2017, 1, 1, 1))]
    got = mx.monthly_returns(trades, 1_000.0)
    assert [(g["month"], g["trades"]) for g in got] == [("2016-12", 1), ("2017-01", 1)]
    assert got[0]["return_pct"] == approx(1.0) and got[1]["return_pct"] == approx(-20 / 1_010 * 100)


def test_a_zero_or_a_win_ends_the_losing_streak() -> None:
    assert mx.metrics(nets_to_trades([-1, -1, 0, -1, -1, -1, 5, -1]), [], 100.0)["longest_losing_streak"] == 3
    assert mx.metrics(nets_to_trades([-1, -1, -1, -1]), [], 100.0)["longest_losing_streak"] == 4
    assert mx.metrics(nets_to_trades([1, 2]), [], 100.0)["longest_losing_streak"] == 0
    assert mx.metrics(nets_to_trades([-1e-12, -1e-12]), [], 100.0)["n_zero"] == 2, "below the 1e-9 USD tolerance a trade is a zero trade"


def test_metrics_do_not_depend_on_the_order_of_dictionary_building_and_repeat_exactly() -> None:
    trades = nets_to_trades(NETS)
    eq = [10_050.0, 10_020.0, 10_100.0, 10_080.0, 10_010.0, 10_070.0]
    a, b = mx.metrics(trades, eq, 10_000.0), mx.metrics(list(trades), list(eq), 10_000.0)
    assert a == b and json.dumps(a, allow_nan=False) == json.dumps(b, allow_nan=False)
    assert a["max_equity_dd_usd"] == approx(90.0), "peak 10100, trough 10010 (the start 10000 is below the peak)"


# ---------------------------------------------------------------------------------------------------------------------
# day ends from ticks


def test_day_ends_utc_and_new_york_boundaries() -> None:
    ts = np.array([_ms(2017, 7, 14, 12), _ms(2017, 7, 14, 23, 59, 59) + 500, _ms(2017, 7, 15, 0), _ms(2017, 7, 15, 12), _ms(2017, 7, 16, 0, 0, 1)])
    bid = np.array([1, 2, 3, 4, 5], dtype=np.int64)
    ends, eb, ea = mx.day_ends_from_ticks(ts, bid, bid + 10, "utc")
    assert ends.tolist() == [int(ts[1]), int(ts[3]), int(ts[4])] and eb.tolist() == [2, 4, 5] and ea.tolist() == [12, 14, 15]
    # New York 17:00 = 21:00 UTC in July (EDT) and 22:00 UTC in January (EST): the tick 1 ms before belongs to the old day
    for day, hour in (((2017, 7, 14), 21), ((2017, 1, 10), 22)):
        ts = np.array([_ms(*day, hour - 3), _ms(*day, hour) - 1, _ms(*day, hour), _ms(*day, hour + 1)])
        bid = np.array([1, 2, 3, 4], dtype=np.int64)
        ends, eb, _ = mx.day_ends_from_ticks(ts, bid, bid + 5, "ny17")
        assert eb.tolist() == [2, 4] and ends.tolist() == [int(ts[1]), int(ts[3])], day
    with pytest.raises(ValueError, match="boundary"):
        mx.day_ends_from_ticks(ts, bid, bid, "tokyo")
    two_days = np.array([_ms(2017, 7, 14), _ms(2017, 7, 15)])
    with pytest.raises(ValueError, match="backwards"):
        mx.day_ends_from_ticks(two_days[::-1], np.array([1, 2]), np.array([1, 2]), "utc")


# ---------------------------------------------------------------------------------------------------------------------
# load_run: the files written by scripts/trial_run.py --mode full


def _write_run(tmp_path: Path, case: Case, log: Any, tamper_rows: bool = False) -> Path:
    out = tmp_path / "T-X.json"
    base = out.with_suffix("")
    meta: dict[str, Any] = {"trial": "T-X", "strategy": case.strategy, "symbol": case.symbol, "tf": "H1", "digits": 3 if case.gold else 5,
                            "start_balance": 10_000.0, "cost": case.cost, "swap": case.swap, "policy": "P0",
                            "first_ms": int(case.ticks[0][0]), "last_ms": int(case.ticks[0][-1]), "error": None, "log_files": {}}
    for tag, items in (("events", log.events), ("bars", log.bars), ("costs", log.costs)):
        lines = trial_run.rows(items)
        with gzip.open(f"{base}.{tag}.csv.gz", "wt", encoding="ascii", newline="\n") as fh:
            fh.write("\n".join(lines) + "\n")
        meta["log_files"][tag] = {"file": f"{base.name}.{tag}.csv.gz", "rows": len(lines),
                                  "sha256_of_rows": hashlib.sha256("\n".join(lines).encode()).hexdigest()}
    if tamper_rows:
        meta["log_files"]["costs"]["sha256_of_rows"] = "0" * 64
    out.write_text(json.dumps(meta), encoding="utf-8")
    return out


def test_load_run_reads_the_files_of_trial_run(tmp_path: Path) -> None:
    case, log, trades, _ = _run_case("troika-d1", 10_000.0)
    ts, bid, ask = case.ticks
    ends, eb, ea = mx.day_ends_from_ticks(ts, bid, ask, "ny17")
    path = _write_run(tmp_path, case, log)
    run = mx.load_run(path, ends, eb, ea)
    assert len(run.trades) == len(trades) and run.reconciliation.ok and run.reconciliation.max_model_residual is not None
    for a, b in zip(run.trades, trades, strict=True):  # the CSV keeps six decimals: swap and commission agree to ~1e-12
        assert (a.entry_tick, a.exit_tick, a.entry_px, a.exit_px, a.steps, a.swap_weight) == (b.entry_tick, b.exit_tick, b.entry_px, b.exit_px, b.steps, b.swap_weight)
        assert a.net_usd == pytest.approx(b.net_usd, abs=1e-9)
    direct = mx.metrics(trades, mx.daily_equity(trades, 10_000.0, ends, eb, ea, trades[0].step_value), 10_000.0)
    assert run.metrics["n_trades"] == direct["n_trades"] and run.metrics["net_profit_usd"] == pytest.approx(direct["net_profit_usd"], abs=1e-8)
    assert run.metrics["max_equity_dd_usd"] == pytest.approx(direct["max_equity_dd_usd"], abs=1e-8)
    json.dumps(run.metrics, allow_nan=False)
    assert run.meta["strategy"] == "troika" and len(run.daily_equity) == len(ends) == len(run.day_end_ms)
    cut = mx.load_run(path, ends, eb, ea, trade_from_ms=int(ends[5]))
    assert cut.day_end_ms == [int(x) for x in ends[5:]] and cut.metrics["n_days"] == len(ends) - 5


@pytest.mark.parametrize("strategy_case", ["turtle", "breakout", "nr-hard", "troika-h1"])
def test_load_run_for_every_layout(tmp_path: Path, strategy_case: str) -> None:
    case, log, trades, _ = _run_case(strategy_case, 10_000.0)
    ts, bid, ask = case.ticks
    ends, eb, ea = mx.day_ends_from_ticks(ts, bid, ask, "utc")
    run = mx.load_run(_write_run(tmp_path, case, log), ends, eb, ea)
    assert [t.steps for t in run.trades] == [t.steps for t in trades] and run.reconciliation.ok


def test_load_run_refuses_a_run_that_does_not_match_its_hashes_or_failed(tmp_path: Path) -> None:
    case, log, _, _ = _run_case("turtle", 10_000.0)
    ends = np.array([int(case.ticks[0][-1])])
    q = np.array([1], dtype=np.int64)
    with pytest.raises(mx.LogError, match="sha256"):
        mx.load_run(_write_run(tmp_path, case, log, tamper_rows=True), ends, q, q)
    failed = tmp_path / "failed.json"
    failed.write_text(json.dumps({"error": "ValueError: boom", "strategy": "turtle", "symbol": "EURUSD"}), encoding="utf-8")
    with pytest.raises(mx.LogError, match="failed"):
        mx.load_run(failed, ends, q, q)
    rehearsal = tmp_path / "rehearsal.json"
    rehearsal.write_text(json.dumps({"error": None, "strategy": "turtle", "symbol": "EURUSD"}), encoding="utf-8")
    with pytest.raises(mx.LogError, match="log_files"):
        mx.load_run(rehearsal, ends, q, q)


def test_open_position_is_marked_against_the_booked_entry_price() -> None:
    # raw fill 110_000, booked 110_010 (10 points of slippage paid): 100 steps = 1 USD per point.
    # Long marked at bid 109_990: (109_990 - 110_010) = -20 USD (not -10); short booked 109_990 marked at ask 110_000: -(110_000 - 109_990) = -10.
    base = mk_trade(0.0, exit_ms=5_000, entry_ms=500, steps=100, entry_booked=110_010)
    long_ = replace(base, entry_px=110_000)
    short = replace(base, side=-1, entry_px=110_000, entry_booked=109_990)
    assert mx.daily_equity([long_], 1_000.0, [1_000], [109_990], [110_000], SV) == [approx(980.0)]
    assert mx.daily_equity([short], 1_000.0, [1_000], [109_990], [110_000], SV) == [approx(990.0)]
