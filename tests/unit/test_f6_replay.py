"""F6 tick replay on synthetic ticks: fills, stop-first, gap fill at the next price, exits, fold end, flags, hooks, window guard."""

from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest

from vektorix.backtest import f6_replay as rp
from vektorix.backtest.costs import Costs, Scenario
from vektorix.backtest.f1_reference import Spec
from vektorix.backtest.f6_signals import H4_MS, Plan

T0 = int(datetime(2017, 1, 2, tzinfo=UTC).timestamp() * 1000)
SPEC = Spec(digits=5, contract_size=100_000, s_med=7)
PLAN = Plan(signal_bar=1, entry_bar=2, side=1, box_high=100_100, box_low=99_900, stop=99_850)
BARS = np.array([T0 + k * H4_MS for k in range(40)], dtype=np.int64)


def ticks(
    minutes: int = 6 * 24 * 60,
    mid: int = 100_000,
    spread: int = 10,
    path: dict[int, int] | None = None,
):
    ts = T0 + np.arange(minutes, dtype=np.int64) * 60_000
    bid = np.full(minutes, mid, dtype=np.int64)
    for m, v in sorted((path or {}).items()):  # a level held from minute m on
        bid[m:] = v
    return ts, bid, bid + spread


ENTRY_MIN = 2 * 240  # first tick of bar 2


def test_long_entry_at_ask_and_tp_at_target_without_slippage() -> None:
    ts, bid, ask = ticks(path={ENTRY_MIN + 100: 100_400})
    log = rp.run(
        ts, bid, ask, BARS, [PLAN], SPEC, "tp1R", costs=Costs(Scenario("X", slip_points=3))
    )
    t = log.trades[0]
    assert (t.entry_px, t.entry_booked, t.stop_px, t.dist) == (100_010, 100_013, 99_850, 160)
    assert (
        t.exit_reason == "TP" and t.exit_px == t.exit_booked == 100_170
    )  # fill + 1 R, limit: no slippage
    assert (
        t.steps == 62
        and not t.min_lot
        and t.net_usd == pytest.approx((100_170 - 100_013) * 62 * 0.01)
    )


def test_gap_through_stop_fills_at_the_next_available_price() -> None:
    ts, bid, ask = ticks(path={ENTRY_MIN + 50: 99_700})
    t = rp.run(ts, bid, ask, BARS, [PLAN], SPEC, "tp1R").trades[0]
    assert t.exit_reason == "SL" and t.exit_px == 99_700 < t.stop_px  # not at 99_850


def test_stop_is_checked_before_target_on_the_same_tick() -> None:
    ts, bid, ask = ticks(path={ENTRY_MIN + 10: 100_400})
    bid[ENTRY_MIN + 10] = 99_000  # one tick hits the stop, the next ones reach the target
    t = rp.run(ts, bid, ask, BARS, [PLAN], SPEC, "tp1R").trades[0]
    assert t.exit_reason == "SL"


def test_time_exit_after_48_hours_and_time_variant_has_no_target() -> None:
    ts, bid, ask = ticks(minutes=5 * 24 * 60, path={ENTRY_MIN + 100: 100_400})
    t = rp.run(ts, bid, ask, BARS, [PLAN], SPEC, "time").trades[0]
    assert t.exit_reason == "TIME_EXIT" and t.exit_ms == BARS[2] + 12 * H4_MS


def test_end_of_fold_closes_at_quote_with_costs() -> None:
    ts, bid, ask = ticks()
    end = int(BARS[2]) + 6 * 3_600_000
    t = rp.run(
        ts,
        bid,
        ask,
        BARS,
        [PLAN],
        SPEC,
        "time",
        window_end_ms=end,
        costs=Costs(Scenario("X", slip_points=3)),
    ).trades[0]
    assert t.exit_reason == "END_OF_FOLD" and t.exit_ms == end
    assert (
        t.exit_px == 100_000 and t.exit_booked == 99_997
    )  # sell at the bid, booked lower by the slippage


def test_entries_outside_the_fold_and_overlaps_are_skipped() -> None:
    ts, bid, ask = ticks()
    p2 = Plan(5, 6, 1, 100_100, 99_900, 99_850)
    log = rp.run(ts, bid, ask, BARS, [PLAN, p2], SPEC, "time")
    assert [t.plan_signal_bar for t in log.trades] == [1] and log.skips[0][
        2
    ] == "SKIPPED_OPEN_POSITION"
    late = rp.run(ts, bid, ask, BARS, [PLAN], SPEC, "time", window_start_ms=int(BARS[3]))
    assert late.trades == [] and late.skips[0][2] == "OUT_OF_WINDOW"


def test_short_plan_and_beyond_level_and_cost_skips() -> None:
    ts, bid, ask = ticks()
    short = Plan(1, 2, -1, 100_100, 99_900, 100_150)
    t = rp.run(ts, bid, ask, BARS, [short], SPEC, "time").trades[0]
    assert t.side == -1 and t.entry_px == 100_000 and t.dist == 150  # short sold at the bid
    tight = Plan(1, 2, 1, 100_100, 99_900, 99_990)  # stop 20 points from the ask: below 15 x s_med
    assert rp.run(ts, bid, ask, BARS, [tight], SPEC, "time").skips[0][2] == "SKIPPED_COST"
    beyond = Plan(1, 2, 1, 100_100, 99_900, 100_050)  # stop above the market
    assert rp.run(ts, bid, ask, BARS, [beyond], SPEC, "time").skips[0][2] == "SKIPPED_COST"


def test_minimum_lot_is_taken_and_flagged_not_dropped() -> None:
    ts, bid, ask = ticks()
    small = Spec(digits=5, contract_size=100_000, s_med=7, start_balance=50.0)
    t = rp.run(ts, bid, ask, BARS, [PLAN], small, "time").trades[0]
    assert (
        t.steps == 1 and t.min_lot and t.initial_risk_usd == pytest.approx(1.6)
    )  # 3.2 % of 50: the owner sees it in view (b)


class Deny:
    def allow(
        self,
        ts_ms: int,
        planned_risk_usd: float,
        side: str,
        symbol: str,
        account: rp.Account,
        margin_usd: float = 0.0,
    ) -> str | None:
        return "SKIPPED_RISK:DAILY"


def test_risk_hook_can_veto() -> None:
    ts, bid, ask = ticks()
    log = rp.run(ts, bid, ask, BARS, [PLAN], SPEC, "time", risk=Deny())
    assert log.trades == [] and log.skips[0][2] == "SKIPPED_RISK:DAILY"


class Spy:
    """Records what the gate sees at each decision: (symbol, balance, open risk)."""

    def __init__(self, cap_open_risk: float | None = None) -> None:
        self.seen: list[tuple[str, float, float]] = []
        self.cap = cap_open_risk

    def allow(
        self,
        ts_ms: int,
        planned_risk_usd: float,
        side: str,
        symbol: str,
        account: rp.Account,
        margin_usd: float = 0.0,
    ) -> str | None:
        open_risk = account.open_risk_at(ts_ms)
        self.seen.append((symbol, account.balance_at(ts_ms), open_risk))
        return (
            "SKIPPED_RISK:OPEN_RISK"
            if self.cap is not None and open_risk + planned_risk_usd > self.cap
            else None
        )


def legs(spy: Spy, plans_b: list[Plan], path_a: dict[int, int] | None = None):
    acc = rp.Account(SPEC.start_balance)
    ts, bid, ask = ticks(path=path_a)
    a = rp.Replayer("AAA", ts, bid, ask, BARS, SPEC, "time", risk=spy, account=acc)
    ts2, bid2, ask2 = ticks()
    b = rp.Replayer("BBB", ts2, bid2, ask2, BARS, SPEC, "time", risk=spy, account=acc)
    return acc, {"AAA": (a, [PLAN]), "BBB": (b, plans_b)}


def test_portfolio_gate_sees_open_risk_of_the_other_instrument() -> None:
    spy = Spy()
    later = Plan(3, 4, 1, 100_100, 99_900, 99_850)  # enters 8 h after AAA, while AAA is still open
    _acc, lg = legs(spy, [later])
    out = rp.run_portfolio(lg)
    assert [t.plan_signal_bar for t in out["AAA"].trades] == [1] and [
        t.plan_signal_bar for t in out["BBB"].trades
    ] == [3]
    assert spy.seen[0] == ("AAA", 10_000.0, 0.0)
    assert spy.seen[1][0] == "BBB" and spy.seen[1][2] == pytest.approx(
        out["AAA"].trades[0].initial_risk_usd
    )


def test_portfolio_open_risk_cap_blocks_the_second_trade() -> None:
    spy = Spy(cap_open_risk=150.0)  # one trade risks about 100 USD: the second would make 200
    _acc, lg = legs(spy, [Plan(3, 4, 1, 100_100, 99_900, 99_850)])
    out = rp.run_portfolio(lg)
    assert len(out["AAA"].trades) == 1 and out["BBB"].trades == []
    assert out["BBB"].skips[0][2] == "SKIPPED_RISK:OPEN_RISK"


def test_portfolio_sizing_uses_the_shared_balance_only_after_a_close() -> None:
    spy = Spy()
    # AAA loses at once (gap through the stop) long before BBB's entry: BBB must be sized on the reduced balance.
    acc, lg = legs(spy, [Plan(7, 8, 1, 100_100, 99_900, 99_850)], path_a={ENTRY_MIN + 50: 99_700})
    out = rp.run_portfolio(lg)
    loss = out["AAA"].trades[0].net_usd
    assert loss < 0 and spy.seen[1][1] == pytest.approx(10_000.0 + loss)
    assert acc.balance_at(out["BBB"].trades[0].entry_ms) == pytest.approx(10_000.0 + loss)
    assert (
        acc.balance_at(out["AAA"].trades[0].exit_ms - 1) == 10_000.0
    )  # a result is invisible before its exit time


def test_portfolio_requires_one_account() -> None:
    ts, bid, ask = ticks()
    a = rp.Replayer("A", ts, bid, ask, BARS, SPEC, "time")
    b = rp.Replayer("B", ts, bid, ask, BARS, SPEC, "time")
    with pytest.raises(ValueError):
        rp.run_portfolio({"A": (a, [PLAN]), "B": (b, [PLAN])})


def test_window_guard_and_bad_input() -> None:
    ts, bid, ask = ticks()
    late = ts + 10 * 365 * 86_400_000
    with pytest.raises(PermissionError):
        rp.run(late, bid, ask, BARS, [PLAN], SPEC, "time")
    with pytest.raises(PermissionError):
        rp.run(ts - 2 * 365 * 86_400_000, bid, ask, BARS, [PLAN], SPEC, "time")
    with pytest.raises(ValueError):
        rp.run(ts, bid[:-1], ask, BARS, [PLAN], SPEC, "time")
    with pytest.raises(ValueError):
        rp.run(ts, bid, ask, BARS, [PLAN], SPEC, "nope")


def test_view_b_cap_skips_oversized_minimum_lot_trades() -> None:
    ts, bid, ask = ticks()
    small = Spec(
        digits=5, contract_size=100_000, s_med=7, start_balance=50.0
    )  # min lot loses 1.6 USD = 3.2 % of 50
    capped = rp.run(ts, bid, ask, BARS, [PLAN], small, "time", minlot_loss_cap=0.03)
    assert capped.trades == [] and capped.skips[0][2] == "SKIPPED_MINLOT_OVER_CAP"
    big = Spec(digits=5, contract_size=100_000, s_med=7, start_balance=100.0)  # 1.6 % of 100: kept
    assert len(rp.run(ts, bid, ask, BARS, [PLAN], big, "time", minlot_loss_cap=0.03).trades) == 1


def test_mark_to_market_drawdown_sees_the_dip_inside_a_winning_trade() -> None:
    ts, bid, ask = ticks(path={ENTRY_MIN + 30: 99_900, ENTRY_MIN + 120: 100_400})
    log = rp.run(ts, bid, ask, BARS, [PLAN], SPEC, "tp1R")
    t = log.trades[0]
    assert t.exit_reason == "TP" and t.net_usd > 0
    d = rp.drawdowns([(t, ts, bid, ask, 0.01)], SPEC.start_balance)
    assert d["dd_closed"] == 0.0 and d["dd_mtm"] > 0 and d["min_equity_mtm"] < SPEC.start_balance
    expect = (t.entry_booked - 99_900) * t.steps * 0.01 / SPEC.start_balance
    assert d["dd_mtm"] == pytest.approx(expect, rel=1e-6)


def test_drawdowns_combine_overlapping_trades_of_two_instruments() -> None:
    ts, bid, ask = ticks(path={ENTRY_MIN + 600: 99_900})
    acc = rp.Account(SPEC.start_balance)
    a = rp.Replayer("A", ts, bid, ask, BARS, SPEC, "time", account=acc)
    b = rp.Replayer("B", ts, bid, ask, BARS, SPEC, "time", account=acc)
    out = rp.run_portfolio({"A": (a, [PLAN]), "B": (b, [PLAN])})
    items = [(tr, ts, bid, ask, 0.01) for lg in out.values() for tr in lg.trades]
    assert len(items) == 2
    one = rp.drawdowns(items[:1], SPEC.start_balance)["dd_mtm"]
    both = rp.drawdowns(items, SPEC.start_balance)["dd_mtm"]
    assert both > 1.5 * one  # two simultaneous positions: the floating losses add on one account


class Half:
    def risk_scale(self, ts_ms: int, symbol: str) -> float:
        return 0.5

    def allow(self, ts_ms, planned_risk_usd, side, symbol, account, margin_usd=0.0):  # type: ignore[no-untyped-def]
        return None


def test_risk_scale_is_applied_before_sizing() -> None:
    ts, bid, ask = ticks()
    full = rp.run(ts, bid, ask, BARS, [PLAN], SPEC, "time", risk=Spy()).trades[0]
    half = rp.run(ts, bid, ask, BARS, [PLAN], SPEC, "time", risk=Half()).trades[0]
    assert full.steps == 62 and half.steps == 31  # halved risk, not a rejection


def test_shared_risk_guard_integration() -> None:
    rg = pytest.importorskip("vektorix.backtest.risk_guard")  # lives in the shared risk-module PR
    ts, bid, ask = ticks()
    acc = rp.Account(SPEC.start_balance)
    r = rp.Replayer("AAA", ts, bid, ask, BARS, SPEC, "time", account=acc)
    guard = rg.RiskGuard(SPEC.start_balance, rg.RiskLimits(), day_of=rg.ny17_day)
    gate = rg.F6Gate(guard)
    gate.attach([r])
    r.risk = gate
    rp.run_portfolio({"AAA": (r, [PLAN])})
    gate.finish()
    assert len(r.log.trades) == 1 and guard.balance == pytest.approx(acc.balance_at(10**15))
