"""Independent audit of the backtest engines (thread "Backtest dvigatelini audit qilish", 2026-12-30).

Everything here is written from the module docstrings and re-derived with plain numpy / arithmetic; it does not reuse
the expected values of the existing unit tests. Cloud-only: synthetic ticks and the repository fixtures, no market data.

Groups
  A  negative controls (random walk must show no edge before costs and a loss after costs)
  B  cost bookkeeping: every cost is booked once, with the amount the cost model states
  C  small-account sizing ($50 / $100): minimum lot, rounding, risk is never exceeded by the sizer
  D  gap through a stop: the fill is the gap price, so the realised loss can exceed the planned risk (documented)
  E  metrics against an independent numpy recomputation
  F  BT-1 bar runner defects (xfail, strict: they flip to a failure the day somebody fixes them)
"""

from __future__ import annotations

import dataclasses
import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib import import_module
from pathlib import Path

import numpy as np
import pytest

from tests.fixtures import f2_scenarios as fx
from tests.fixtures.f2_scenarios import EUR, DaySpec
from vektorix.backtest import costs as cs
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import metrics as mx


def _run(sc: fx.Scenario, k: float, cost: str | None = None) -> f2.Log:
    if cost is None:
        return f2.run(sc.ts, sc.bid, sc.ask, sc.windows, sc.spec, f2.Variant.of(k))
    scn = cs.scenario(cost, "SWAP0", "EURUSD")
    bid, ask = cs.stress_ticks(sc.bid, sc.ask, scn.spread_mult)
    return f2.run(sc.ts, bid, ask, sc.windows, sc.spec, f2.Variant.of(k), costs=cs.Costs(scn), signal_bid=sc.bid)


def _trades(log: f2.Log, spec: f2.Spec) -> list[mx.Trade]:
    ev9 = [(*e, 0) for e in log.events if e[2] != "RISK_ALERT"]  # F2 rows have 8 columns; the metrics module wants the breakout layout (tail = tp)
    return mx.trades_from_log("breakout", ev9, log.costs, spec.digits, spec.contract_size)


# ------------------------------------------------------------------------------------------------ A: negative controls
def test_a1_random_walk_without_spread_or_costs_has_no_edge() -> None:
    """Zero spread, zero costs, random-walk ticks: E[pnl] = 0 whatever the entry rule (stop + time exit is a stopping time)."""
    pnl: list[int] = []
    for seed in range(60):
        sc = fx.random_walk(seed, days=300, spread=0, k=0.5)
        for e, x in zip((e for e in _run(sc, 0.5).events if e[2] == "ENTRY"),
                        (e for e in _run(sc, 0.5).events if e[2] == "EXIT"), strict=True):
            pnl.append((1 if e[3] == "L" else -1) * (x[4] - e[4]))
    a = np.asarray(pnl, dtype=float)
    t = a.mean() / (a.std(ddof=1) / math.sqrt(len(a)))
    assert len(a) > 5000
    assert abs(t) < 3.0, f"mean {a.mean():.2f} points over {len(a)} trades, t = {t:.2f}"


@pytest.mark.parametrize("cost, per_trade_points", [("V2S0", 12), ("V2S1", 24)])
def test_a2_random_walk_after_costs_loses_about_the_cost(cost: str, per_trade_points: int) -> None:
    """Spread 8 widened x1.5 = 12 points paid once per round trip (+ 2 x 6 points slippage for V2S1)."""
    pnl: list[float] = []
    for seed in range(60):
        sc = fx.random_walk(seed, days=300, spread=8, k=0.5)
        log = _run(sc, 0.5, cost)
        ent = [e for e in log.events if e[2] == "ENTRY"]
        ext = [e for e in log.events if e[2] == "EXIT"]
        for e, x, c in zip(ent, ext, log.costs, strict=True):
            side = 1 if e[3] == "L" else -1
            pnl.append(side * (x[4] - e[4]) - c[1] - c[2])
    a = np.asarray(pnl)
    se = a.std(ddof=1) / math.sqrt(len(a))
    # raw prices here are the STRESSED quotes, so the mean must be -per_trade_points within a few standard errors
    assert abs(a.mean() + per_trade_points) < 4 * se, f"{a.mean():.2f} vs -{per_trade_points} (se {se:.2f})"


# ------------------------------------------------------------------------------------------------ B: costs booked once
def test_b1_v2s1_costs_are_booked_exactly_once_on_a_known_trade() -> None:
    case = fx.build_case([*fx.history([200] * 20), DaySpec()])
    scn = cs.scenario("V2S1", "SWAP0", "EURUSD")
    bid, ask = cs.stress_ticks(case.bid, case.ask, scn.spread_mult)
    log = f2.run(case.ts, bid, ask, case.windows, EUR, f2.Variant.of(1.0), costs=cs.Costs(scn), signal_bid=case.bid)
    (trade,) = _trades(log, EUR)
    entry_ev = next(e for e in log.events if e[2] == "ENTRY")
    exit_ev = next(e for e in log.events if e[2] == "EXIT")
    spread = int(ask[entry_ev[0]] - bid[entry_ev[0]])
    assert spread == 12, "8 points x 1.5"
    slip = 0 + round(0.5 * spread)  # V2S1: 0.5 x spread of the execution tick, no fixed points
    assert (log.costs[0][1], log.costs[0][2]) == (slip, slip)
    # raw fill = ask (long), raw exit = bid; booked = raw -/+ slip. Hand arithmetic, not the ledger's expression:
    expected_points = (int(bid[exit_ev[0]]) - slip) - (int(ask[entry_ev[0]]) + slip)
    assert trade.net_usd == pytest.approx(expected_points * trade.steps * 0.01, abs=1e-9)
    assert trade.commission_usd == 0 and trade.swap_usd == 0
    # the spread is not charged a second time on top of the quotes: gross (raw quotes) already contains it once
    assert trade.gross_usd == pytest.approx((int(bid[exit_ev[0]]) - int(ask[entry_ev[0]])) * trade.steps * 0.01)


def test_b2_swap_counts_rollovers_between_open_and_close_once() -> None:
    # Friday 2026-12-04 .. Monday 2026-12-07 (NY winter): rollovers Fri 17:00 NY = 22:00 UTC (weight 1) only if open across it.
    fri_open = int(datetime(2026, 12, 4, 10, tzinfo=UTC).timestamp() * 1000)
    mon_close = int(datetime(2026, 12, 7, 10, tzinfo=UTC).timestamp() * 1000)
    ms, w = cs.rollovers(fri_open - 4 * 86_400_000, mon_close + 86_400_000)
    c = cs.Costs(cs.Scenario("t"), ms, w)
    assert c.swap_weight(fri_open, mon_close) == 1  # Fri 17:00 NY only; Sat/Sun have no rollover
    wed_open = int(datetime(2026, 12, 2, 10, tzinfo=UTC).timestamp() * 1000)
    thu_close = int(datetime(2026, 12, 3, 10, tzinfo=UTC).timestamp() * 1000)
    assert c.swap_weight(wed_open, thu_close) == 3  # Wednesday 17:00 NY counts three times
    boundary = ms[w.index(1)]
    assert c.swap_weight(boundary, boundary + 1) == 0, "open_ms < r: a position opened exactly at the rollover is not charged"
    assert c.swap_weight(boundary - 1, boundary) == 1, "r <= close_ms: a position closed exactly at the rollover is charged"


# ------------------------------------------------------------------------------------------------ C: small accounts
@pytest.mark.parametrize("balance, risk, d_points, expect_entry", [
    (50.0, 0.01, 200, False),   # 0.01 lot loses 2.00 USD on 200 points; 1% of 50 = 0.50
    (50.0, 0.03, 200, False),   # 3% = 1.50 < 2.00
    (50.0, 0.03, 150, True),    # 1.50 USD: exactly one lot step
    (100.0, 0.01, 100, True),   # 1.00 USD = 1% of 100
    (100.0, 0.01, 101, False),
    (100.0, 0.03, 300, True),
])
def test_c1_minimum_lot_is_never_inflated_to_get_a_trade(balance: float, risk: float, d_points: int, expect_entry: bool) -> None:
    spec = dataclasses.replace(EUR, start_balance=balance, risk=risk, cost_mult=0)
    case = fx.build_case([*fx.history([d_points] * 20), DaySpec(hi=fx.BASE + d_points)])
    log = case.run(k=1.0, spec=spec)
    kinds = [e[2:] for e in log.events]
    if expect_entry:
        assert kinds[0][0] == "ENTRY" and log.events[0][6] == 1
    else:
        assert kinds[0][0] == "SKIP" and kinds[0][-1] == "SKIPPED_SIZE", kinds


def test_c2_sizer_never_risks_more_than_the_configured_fraction() -> None:
    """On random walks at $100 / 3%: initial risk (lots x stop distance) <= 3% of the realised balance before the trade."""
    spec = dataclasses.replace(EUR, start_balance=100.0, risk=0.03, cost_mult=0)
    n = 0
    for seed in range(10):
        sc = fx.random_walk(seed, days=250, spec=spec, k=0.5, step=3)
        log = _run(sc, 0.5)
        bal = 100.0
        for t in _trades(log, spec):
            assert t.initial_risk_usd <= 0.03 * bal + 1e-9, (seed, t.initial_risk_usd, bal)
            bal += t.net_usd
            n += 1
    assert n > 50, "the check must have seen trades"


def test_c3_l3_cost_filter_makes_eurusd_untradable_at_one_percent_on_small_accounts() -> None:
    """Finding: L3 needs D >= 15 x 7 = 105 points; one 0.01 lot loses D x 0.01 = 1.05 USD at that stop, so it needs risk >= 1.05 USD."""
    d_min = 15 * f2.S_MED_FROZEN["EURUSD"]
    one_lot_step_loss = d_min * 0.01
    assert one_lot_step_loss == pytest.approx(1.05)
    can_trade = {(bal, r): bal * r >= one_lot_step_loss for bal in (50.0, 100.0) for r in (0.01, 0.02, 0.03)}
    assert can_trade == {(50.0, 0.01): False, (50.0, 0.02): False, (50.0, 0.03): True,
                         (100.0, 0.01): False, (100.0, 0.02): True, (100.0, 0.03): True}


def test_c4_margin_level_breach_is_only_logged_never_acted_on() -> None:
    """Finding: the entry guard is ``margin > balance`` (SKIPPED_MARGIN), so a position may use up to 100% of the balance as margin.
    At $100 / 3% with tight stops the engine's own monitor then fires RISK_ALERT (margin level <= 100) on hundreds of ticks while
    the run goes on: no forced close, no broker stop-out. The run is only labelled UNEXPLAINED (G0)."""
    spec = dataclasses.replace(EUR, start_balance=100.0, risk=0.03, cost_mult=0)
    entries = alerts = 0
    for seed in range(5):
        log = _run(fx.random_walk(seed, days=250, spec=spec, k=0.5, step=3), 0.5)
        entries += sum(1 for e in log.events if e[2] == "ENTRY")
        alerts += sum(1 for e in log.events if e[2] == "RISK_ALERT")
    assert entries > 100 and alerts > 100


# ------------------------------------------------------------------------------------------------ G: look-ahead
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_g1_signal_inputs_do_not_change_when_every_tick_after_the_signal_instant_is_removed(seed: int) -> None:
    """Truncation test: cut the tick series at t1 of day j (the instant the signal is read). The day row up to ``r`` must be
    identical to the full run's, i.e. B(t0), B(t1), the window extremes, M20 and r use nothing after t1."""
    sc = fx.random_walk(seed, days=60, spec=EUR, k=0.5, step=25)
    full = f2.run(sc.ts, sc.bid, sc.ask, sc.windows, sc.spec, f2.Variant.of(0.5))
    for j in (22, 35, 49):
        t1 = sc.windows[j].t1_ms
        n = int(np.searchsorted(sc.ts, t1, side="right"))  # keep ticks with ts <= t1
        cut = f2.run(sc.ts[:n], sc.bid[:n], sc.ask[:n], sc.windows[: j + 1], sc.spec, f2.Variant.of(0.5))
        assert cut.days[j][:10] == full.days[j][:10]
        assert cut.days[:j] == full.days[:j], "earlier days are not affected either"


def test_g2_changing_only_the_future_never_changes_the_entry_decision() -> None:
    sc = fx.random_walk(9, days=60, spec=EUR, k=0.5, step=25)
    full = f2.run(sc.ts, sc.bid, sc.ask, sc.windows, sc.spec, f2.Variant.of(0.5))
    rng = np.random.default_rng(0)
    j = 40
    entry_idx = int(np.searchsorted(sc.ts, sc.windows[j].t1_ms, side="right"))
    bid, ask = sc.bid.copy(), sc.ask.copy()
    noise = rng.integers(-500, 500, len(bid) - (entry_idx + 1))
    bid[entry_idx + 1 :] += noise  # everything AFTER the entry tick is rewritten
    ask[entry_idx + 1 :] += noise
    mut = f2.run(sc.ts, bid, ask, sc.windows, sc.spec, f2.Variant.of(0.5))
    ev_full = [e for e in full.events if e[0] <= entry_idx]
    ev_mut = [e for e in mut.events if e[0] <= entry_idx]
    assert ev_full == ev_mut


# ------------------------------------------------------------------------------------------------ D: gap through stop
def test_d1_gap_through_the_stop_fills_at_the_gap_and_exceeds_the_planned_risk() -> None:
    sc = fx.s08_stop_gap("L")
    log = f2.run(sc.case.ts, sc.case.bid, sc.case.ask, sc.case.windows, EUR, f2.Variant.of(1.0)) if hasattr(sc, "case") else \
        f2.run(sc.ts, sc.bid, sc.ask, sc.windows, sc.spec, f2.Variant.of(1.0))
    (t,) = _trades(log, EUR)
    assert t.exit_reason == "SL" and t.exit_px < t.stop_px, "filled beyond the stop, at the gap tick"
    assert t.r_multiple is not None and t.r_multiple < -1.0, "a gap makes the loss larger than the 1% that was planned"


# ------------------------------------------------------------------------------------------------ E: metrics
def test_e1_metrics_match_an_independent_recomputation() -> None:
    spec = EUR
    sc = fx.random_walk(5, days=250, spec=spec, k=0.5, step=40)
    log = _run(sc, 0.5, "V2S1")
    trades = _trades(log, spec)
    assert len(trades) > 30
    ends_ms, ends_bid, ends_ask = mx.day_ends_from_ticks(sc.ts, sc.bid, sc.ask)
    start = spec.start_balance
    eq = mx.daily_equity(trades, start, ends_ms, ends_bid, ends_ask, trades[0].step_value)
    m = mx.metrics(trades, eq, start)

    nets = np.array([t.net_usd for t in trades])
    wins, losses = nets[nets > 1e-9], nets[nets < -1e-9]
    assert m["profit_factor"] == pytest.approx(wins.sum() / -losses.sum())
    assert m["net_profit_usd"] == pytest.approx(nets.sum())
    assert m["win_rate"] == pytest.approx(len(wins) / len(nets))
    e = np.asarray([start, *eq])
    r = e[1:] / e[:-1] - 1
    assert m["sharpe"] == pytest.approx(r.mean() / r.std(ddof=1) * math.sqrt(252))
    peak = np.maximum.accumulate(e)
    assert m["max_equity_dd_pct"] == pytest.approx(((peak - e) / peak).max() * 100)
    assert m["max_equity_dd_usd"] == pytest.approx((peak - e).max())
    assert m["recovery_factor"] == pytest.approx(nets.sum() / (peak - e).max())
    # F2 closes every position before the day end, so day-end equity must equal the realised balance
    exits = np.array([t.exit_ms for t in trades])
    bal = np.array([start + nets[exits <= d].sum() for d in ends_ms])
    assert np.allclose(bal, eq)


# ------------------------------------------------------------------------------------------------ F: BT-1 bar runner
def _bt1_gap_result(tmp_path: Path):  # type: ignore[no-untyped-def]
    from vektorix.backtest.runner import _USD, BacktestRunner
    from vektorix.core.risk import RiskParameters
    from vektorix.core.shared_kernel import (
        Instrument,
        Money,
        Price,
        Quantity,
        Side,
        Signal,
        StrategyInstanceId,
        Timestamp,
    )
    from vektorix.ports.market_data import Bar, Timeframe

    inst = Instrument("XAUUSD")
    t0 = datetime(2025, 1, 6, tzinfo=UTC)

    def bar(i: int, o: str, h: str, lo: str, c: str) -> Bar:
        return Bar(inst, Timeframe.H1, Timestamp(t0 + timedelta(hours=i)), Price(Decimal(o)), Price(Decimal(h)),
                   Price(Decimal(lo)), Price(Decimal(c)))

    bars = [bar(0, "100", "101", "99", "100"),
            bar(1, "100", "101", "99", "100"),     # signal bar: long, SL 95
            bar(2, "100", "101", "99", "100"),     # open at 100 (the fixed runner enters here, the old one at bar 1's close)
            bar(3, "90", "91", "89", "90")]         # gap: the bar OPENS at 90, far below the 95 stop

    class Once:
        def on_bar(self, b: Bar) -> Signal | None:
            if b.timestamp.value != t0 + timedelta(hours=1):
                return None
            return Signal(instrument=inst, side=Side.BUY, strategy_instance_id=StrategyInstanceId("audit"), timestamp=b.timestamp,
                          requested_size=Quantity(Decimal("0.01")), sl_price=Decimal("95"))

    params = RiskParameters(total_exposure_cap=Money(Decimal("100000"), _USD), margin_floor=Decimal("0"),
                            daily_loss_limit=Money(Decimal("1000"), _USD), drawdown_limit=Decimal("0.5"),
                            max_position_size=Quantity(Decimal("1")))
    return BacktestRunner(db_path=tmp_path / "gap.sqlite", instrument=inst, risk_params=params, initial_balance=Money(Decimal("1000"), _USD),
                          strategy=Once(), bars=bars, contract_size=Decimal("100")).run()


# Known defect only while the runner lacks the PR #12 fill model; with the fix the test must pass.
@pytest.mark.xfail(not hasattr(import_module("vektorix.backtest.runner"), "LEGACY_BT1_FILLS"), strict=True,
                   reason="AUDIT F-1: runner.py fills a stop at the stop price even when the bar opened beyond it (no gap handling)")
def test_f1_bt1_runner_stop_gap_fills_at_the_open_not_at_the_stop(tmp_path: Path) -> None:
    result = _bt1_gap_result(tmp_path)
    assert result.trade_count == 1
    assert result.trades[0].exit_price == Decimal("90"), "a bar that opens at 90 cannot fill a 95 stop at 95"
