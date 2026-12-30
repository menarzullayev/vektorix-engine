"""Shared portfolio risk guard: every project limit, on hand-computed numbers."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from vektorix.backtest.risk_guard import (
    CryptoGate,
    F6Gate,
    LotRules,
    RiskGuard,
    RiskLimits,
    ny17_day,
    utc_day,
)

DAY = 86_400_000
FX = LotRules(step=0.01, min_qty=0.01, contract_size=100_000.0, leverage=100.0)
BTC = LotRules(step=0.001, min_qty=0.001, min_notional=50.0, leverage=5.0, mmr=0.004)


def guard(start: float = 1000.0, **kw: Any) -> RiskGuard:
    return RiskGuard(start, RiskLimits(**kw))


def enter(g: RiskGuard, ts: int, pid: str = "a", risk: float = 0.02, **kw: object):  # type: ignore[no-untyped-def]
    args: dict[str, object] = {"entry": 100.0, "stop": 90.0, "rules": LotRules(step=0.001, min_qty=0.001, leverage=10.0)}
    args.update(kw)
    return g.try_enter(ts, pid, risk=risk, **args)  # type: ignore[arg-type]


def test_size_is_equity_times_risk_over_stop_distance_floored_to_the_step() -> None:
    d = guard(1000.0).try_enter(0, "x", entry=30_000.0, stop=29_550.0, risk=0.02, rules=BTC)
    assert d.ok and d.qty == pytest.approx(0.044)  # 20 / 450 = 0.0444
    assert d.risk_usd == pytest.approx(19.8)
    assert d.margin_usd == pytest.approx(264.0)


def test_below_minimum_is_rejected_or_forced_and_min_notional_counts() -> None:
    kw: dict[str, Any] = {"entry": 30_000.0, "stop": 29_700.0, "risk": 0.01, "rules": BTC}
    assert guard(50.0).try_enter(0, "x", **kw).reason == "BELOW_MIN_SIZE"
    d = guard(50.0).try_enter(0, "x", force_min=True, **kw)
    assert d.ok and d.qty == pytest.approx(0.002) and d.forced_min  # 50 / 30000 rounded up
    assert d.risk_usd == pytest.approx(0.6)


def test_trade_risk_cap_is_3_percent_and_can_be_flag_only() -> None:
    kw: dict[str, Any] = {"entry": 1.10, "stop": 1.0950, "risk": 0.01, "rules": FX, "force_min": True}  # 0.01 lot loses 5 USD
    assert guard(100.0).try_enter(0, "x", **kw).reason == "TRADE_RISK"
    d = guard(100.0, flag_only=frozenset({"TRADE_RISK"})).try_enter(0, "x", **kw)
    assert d.ok and d.flags == ("TRADE_RISK",)
    assert enter(guard(), 0, risk=0.03).ok


def test_requested_risk_above_the_cap_is_a_caller_error() -> None:
    with pytest.raises(ValueError):
        enter(guard(), 0, risk=0.031)


def test_margin_and_liquidation_are_never_flag_only() -> None:
    with pytest.raises(ValueError):
        RiskLimits(flag_only=frozenset({"MARGIN"}))
    g = guard(100.0)  # 0.5 % stop, 3 % risk, 5x: notional 600, margin 120 > 100
    d = g.try_enter(0, "x", entry=30_000.0, stop=29_850.0, risk=0.03, rules=BTC)
    assert d.reason == "MARGIN" and not g.positions


def test_margin_of_open_positions_is_counted_together() -> None:
    g = guard(1000.0)
    one = LotRules(step=0.001, min_qty=0.001, leverage=1.0)
    assert g.try_enter(0, "a", entry=100.0, stop=97.0, risk=0.02, rules=one).ok  # notional 666
    assert g.try_enter(0, "b", entry=100.0, stop=97.0, risk=0.02, rules=one).reason == "MARGIN"
    g.close(1, "a", 1000.0)
    assert g.try_enter(1, "b", entry=100.0, stop=97.0, risk=0.02, rules=one).ok


def test_stop_must_stay_within_half_of_the_liquidation_distance() -> None:
    # 0.5 * (1/5 - 0.004) = 9.8 %
    assert guard().try_enter(0, "x", entry=30_000.0, stop=27_100.0, risk=0.02, rules=BTC).ok
    assert guard().try_enter(0, "x", entry=30_000.0, stop=27_000.0, risk=0.02, rules=BTC).reason == "LIQ_DISTANCE"


def test_open_risk_is_summed_over_instruments() -> None:
    g = guard()
    assert enter(g, 0, "EURUSD").ok and enter(g, 0, "XAUUSD").ok
    assert g.open_risk_usd == pytest.approx(40.0)
    assert enter(g, 0, "GBPUSD").reason == "OPEN_RISK"
    g.set_risk("EURUSD", 0.0)  # stop trailed to break-even
    assert enter(g, 0, "GBPUSD").ok


def test_daily_loss_blocks_until_the_next_day_and_latches() -> None:
    g = guard()
    g.mark(10, 950.0)
    g.mark(20, 990.0)  # a recovery does not lift the block
    assert enter(g, 30).reason == "DAILY_LOSS"
    assert enter(g, DAY).ok


def test_daily_baseline_is_the_last_equity_of_the_previous_day() -> None:
    g = guard()
    g.mark(10, 1000.0)
    g.mark(DAY + 1, 949.0)  # overnight gap counts for the new day
    assert enter(g, DAY + 2).reason == "DAILY_LOSS"


def test_day_boundary_is_a_parameter() -> None:
    t = 1_704_232_800_000  # 2024-01-02 22:00 UTC = 17:00 New York
    assert utc_day(t) == utc_day(t - 1)
    assert ny17_day(t) == ny17_day(t - 1) + 1
    g = RiskGuard(1000.0, RiskLimits(), day_of=ny17_day)
    g.mark(t - 2, 1000.0)
    g.mark(t - 1, 940.0)
    assert enter(g, t - 1).reason == "DAILY_LOSS"
    assert enter(g, t).ok


def test_drawdown_10_percent_halves_the_risk() -> None:
    g = guard()
    g.mark(0, 960.0)
    g.mark(DAY, 920.0)
    g.mark(2 * DAY, 900.0)
    d = enter(g, 3 * DAY, risk=0.02)
    assert d.ok and d.risk_usd == pytest.approx(9.0)


def test_15_percent_pauses_7_days_then_resumes_at_half_risk_without_repausing() -> None:
    g = guard()
    g.mark(0, 850.0)
    assert enter(g, DAY).reason == "PAUSED"
    assert enter(g, 7 * DAY - 1).reason == "PAUSED"
    d = enter(g, 7 * DAY, risk=0.02)
    assert d.ok and d.risk_usd == pytest.approx(8.5)
    g.mark(8 * DAY, 845.0)  # still the same episode
    g.close(8 * DAY, "a", 845.0)
    assert enter(g, 8 * DAY).ok
    g.close(8 * DAY, "a", 870.0)  # back under 15 %: re-armed
    g.mark(9 * DAY, 849.0)
    assert enter(g, 10 * DAY).reason == "PAUSED"


def test_20_percent_stops_for_good() -> None:
    g = guard()
    g.mark(0, 800.0)
    assert g.halted
    g.mark(400 * DAY, 2000.0)
    assert enter(g, 400 * DAY).reason == "HALTED"


def test_drawdown_from_the_peak_and_from_the_deposit_are_separate() -> None:
    g = guard()
    g.mark(0, 1250.0)
    g.mark(DAY, 1100.0)
    assert g.dd_peak == pytest.approx(0.12) and g.dd_initial == 0.0
    g.mark(2 * DAY, 990.0)
    assert g.dd_initial == pytest.approx(0.01) and g.max_dd_peak == pytest.approx(0.208)


def test_margin_breach_tells_the_engine_to_close() -> None:
    g = guard(1000.0)
    one = LotRules(step=0.001, min_qty=0.001, leverage=1.0)
    assert g.try_enter(0, "a", entry=100.0, stop=97.0, risk=0.028, rules=one).ok  # margin 933.3
    assert not g.mark(1, 940.0)
    assert g.mark(2, 930.0)
    assert g.journal[-1].reason == "MARGIN_STOP_OUT"


def test_every_rejection_and_state_change_is_journalled_with_a_reason() -> None:
    g = guard()
    g.mark(0, 850.0)
    enter(g, 5)
    assert [(e.kind, e.reason) for e in g.journal] == [
        ("STATE", "DAILY_LOSS"), ("STATE", "DD_REDUCE"), ("STATE", "DD_PAUSE"), ("REJECT", "PAUSED")]


def test_bad_calls_raise() -> None:
    g = guard()
    g.mark(10, 1000.0)
    with pytest.raises(ValueError):
        g.mark(9, 1000.0)
    with pytest.raises(ValueError):
        g.mark(11, float("nan"))
    with pytest.raises(KeyError):
        g.close(11, "nope", 1000.0)
    assert enter(g, 11).ok
    with pytest.raises(ValueError):
        enter(g, 12)  # same position id twice
    with pytest.raises(ValueError):
        enter(g, 12, "b", stop=100.0)


def test_a_scheduled_exit_is_invisible_until_its_time() -> None:
    g = guard()
    assert enter(g, 0, "a").ok
    g.close_later(100, "a", -60.0)
    assert enter(g, 50, "b").ok and g.balance == 1000.0
    assert enter(g, 100, "c").reason == "DAILY_LOSS"
    g.close_later(300, "b", 5.0)
    g.finish()
    assert g.balance == pytest.approx(945.0) and not g.positions


def test_scheduled_exits_are_booked_in_time_order_on_their_own_day() -> None:
    g = guard()
    assert enter(g, 0, "a").ok and enter(g, 0, "b").ok
    g.close_later(DAY + 5, "b", -10.0)
    g.close_later(5, "a", -50.0)
    assert enter(g, DAY + 6, "c").ok  # the -50 belonged to the day before
    assert [e.ts_ms for e in g.journal if e.kind == "CLOSE"] == [5, DAY + 5]


def test_crypto_gate_follows_the_crypto_protocol() -> None:
    g = guard(1000.0)
    gate = CryptoGate(g, {"BTCUSDT": BTC, "ETHUSDT": BTC})
    assert gate.approve("BTCUSDT", 0, 1, 30_000.0, 0.015) == (0.044, "OK")
    assert gate.approve("ETHUSDT", 0, -1, 3_000.0, 0.099) == (0.0, "LIQ_DISTANCE")
    gate.exited("BTCUSDT", 60_000, -50.0)
    assert gate.approve("ETHUSDT", 60_000, -1, 3_000.0, 0.015) == (0.0, "DAILY_LOSS")


def test_crypto_gate_flags_an_oversized_minimum_order_in_view_a_and_rejects_it_in_view_b() -> None:
    args = ("BTCUSDT", 0, 1, 30_000.0, 0.06)  # 0.002 BTC loses 3.60 of 50 USD = 7.2 %
    rules = {"BTCUSDT": BTC}
    assert CryptoGate(guard(50.0), rules).approve(*args) == (0.0, "TRADE_RISK")
    view_a = guard(50.0, flag_only=frozenset({"TRADE_RISK", "OPEN_RISK"}))
    assert CryptoGate(view_a, rules).approve(*args) == (0.002, "OK:TRADE_RISK:OPEN_RISK")


class FakeReplayer:
    """The parts of ``f6_replay.Replayer`` the gate reads: symbol, ts, bid, ask, step_value, log.trades."""

    step_value = 1.0

    def __init__(self, symbol: str, bids: list[int]) -> None:
        self.symbol, self.log = symbol, SimpleNamespace(trades=[])
        self.ts = np.arange(len(bids), dtype=np.int64) * 60_000
        self.bid = np.array(bids, dtype=np.int64)
        self.ask = self.bid + 1

    def trade(self, exit_ms: int, net: float, side: int = 1) -> None:
        self.log.trades.append(SimpleNamespace(exit_ms=exit_ms, net_usd=net, side=side, entry_booked=1000, steps=1))


class FakeAccount:
    def __init__(self, balance: float) -> None:
        self.balance = balance

    def balance_at(self, t_ms: int) -> float:
        return self.balance


def test_f6_gate_blocks_on_the_floating_loss_of_another_instrument() -> None:
    """A floats -60 of 1000 USD in minute 3 and recovers to +5: B is refused that day although nothing was ever realised."""
    g = guard(1000.0)
    gate = F6Gate(g)
    a, b = FakeReplayer("A", [1000, 1000, 990, 940, 1000, 1005, 1005]), FakeReplayer("B", [1000] * 7)
    gate.attach([a, b])
    acc = FakeAccount(1000.0)
    assert gate.allow(0, 10.0, "L", "A", acc) is None
    a.trade(360_000, 5.0)
    assert gate.allow(120_000, 10.0, "L", "B", acc) is None  # -10 so far; the -60 lies ahead and must not be seen
    b.trade(180_000, 0.0)
    assert gate.allow(240_000, 10.0, "L", "B", acc) == "SKIPPED_RISK:DAILY_LOSS"
    gate.finish()
    assert g.balance == 1005.0 and g.max_dd_peak == pytest.approx(0.06)
    assert g.daily_equity == [(360_000, 1005.0)]


def test_f6_gate_sums_open_risk_over_instruments_and_checks_margin_when_told() -> None:
    gate = F6Gate(guard(1000.0))
    legs = [FakeReplayer(s, [1000] * 9) for s in "ABC"]
    gate.attach(legs)
    acc = FakeAccount(1000.0)
    assert gate.allow(0, 30.0, "L", "A", acc) is None
    legs[0].trade(400_000, 0.0)
    assert gate.allow(0, 30.0, "L", "B", acc) == "SKIPPED_RISK:OPEN_RISK"
    assert gate.allow(0, 10.0, "S", "C", acc, margin_usd=990.0) == "SKIPPED_RISK:MARGIN"


def test_f6_gate_never_lets_full_risk_through_in_drawdown() -> None:
    g = guard(1000.0)
    gate = F6Gate(g)
    a = FakeReplayer("A", [1000] * 3000)
    gate.attach([a])
    assert gate.allow(0, 10.0, "L", "A", FakeAccount(1000.0)) is None
    a.trade(60_000, -120.0)
    acc = FakeAccount(880.0)
    assert gate.allow(120_000, 8.8, "L", "A", acc) == "SKIPPED_RISK:DAILY_LOSS"
    assert gate.allow(DAY, 8.8, "L", "A", acc) == "SKIPPED_RISK:DD_REDUCE_NOT_APPLIED"
    assert gate.risk_scale(DAY + 1, "A") == 0.5
    assert gate.allow(DAY + 1, 4.4, "L", "A", acc) is None
    a.trade(DAY + 2, 0.0)
    with pytest.raises(ValueError, match="balance"):
        gate.allow(DAY + 3, 4.4, "L", "A", FakeAccount(900.0))


def test_a_short_is_marked_at_the_ask() -> None:
    g = guard(1000.0)
    g.attach_quotes("X", np.array([0, 60_000]), np.array([100.0, 100.0]), np.array([100.0, 110.0]))
    assert g.admit(0, "p", 10.0).ok
    g.close_later(180_000, "p", 0.0, symbol="X", side=-1, entry_px=100.0, usd_per_px=2.0)
    g.risk_scale(120_000)
    assert g.equity == pytest.approx(980.0) and g.balance == 1000.0


def test_margin_must_survive_every_stop_with_cross_margin_only() -> None:
    assert guard().admit(0, "a", 30.0, 971.0).reason == "MARGIN"  # 1000 - 30 < 971
    assert guard().admit(0, "a", 30.0, 970.0).ok
    assert guard(margin_stop_out=0.0).admit(0, "a", 30.0, 1000.0).ok


def test_limits_above_the_project_maximum_are_refused() -> None:
    bad: tuple[dict[str, Any], ...] = ({"trade_risk": 0.04}, {"open_risk": 0.06}, {"daily_loss": 0.07}, {"dd_halt": 0.25}, {"dd_reduce": 0.16})
    for kw in bad:
        with pytest.raises(ValueError):
            RiskLimits(**kw)
