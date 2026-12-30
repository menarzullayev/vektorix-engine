"""Walk-forward runner: windows, train-only selection, stitching and statistics on synthetic trades."""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from vektorix.backtest import family_trials, selection_stats
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import RiskGuard

DAY = 86_400_000


def ms(day: str) -> int:
    return int(dt.datetime.fromisoformat(day).replace(tzinfo=dt.UTC).timestamp() * 1000)


def trade(day: str, net: float, risk: float = 1.0, reason: str = "SL") -> dict[str, object]:
    return {"entry_ms": ms(day), "exit_ms": ms(day) + 3_600_000, "net_usd": net, "initial_risk_usd": risk, "exit_reason": reason}


def daily_trades(first: str, last: str, net) -> list[dict[str, object]]:  # type: ignore[no-untyped-def]
    a, z = wf.span_ms(first, last)
    return [trade(dt.datetime.fromtimestamp(t / 1000, dt.UTC).date().isoformat(), net(t)) for t in range(a, z, DAY)]


def steady(halted: bool | None = False) -> Callable[[str, str], wf.TrialRun]:
    return lambda a, z: wf.TrialRun(daily_trades(a, z, lambda t: 1.0 + (t // DAY) % 3), halted=halted)


def failed(gate: dict[str, Any]) -> list[str]:
    return [k for k, ok in gate["checks"].items() if not ok]


def test_folds_match_the_f6_specification() -> None:
    f = wf.folds("2017-04", "2026-10", 24, 6)
    assert len(f) == 15
    assert f[0] == wf.Fold("2017-04", "2019-03", "2019-04", "2019-09")
    assert (f[-1].test_first, f[-1].test_last) == ("2026-04", "2026-10")  # leftover month absorbed
    assert wf.folds("2020-01", "2020-06", 6, 3) == []


def test_trade_columns_are_the_family_trials_ones() -> None:
    assert wf.TRADE_COLUMNS == family_trials.TRADE_COLUMNS


def test_run_fold_returns_train_and_test_trades_and_accepts_rows_in_trade_columns() -> None:
    row = dict.fromkeys(wf.TRADE_COLUMNS, 0) | {"exit_reason": "END_OF_TEST", "net_usd": 1.0}

    def fn(first: str, last: str) -> list[tuple[object, ...]]:
        a, z = wf.span_ms(first, last)
        r = row | {"entry_ms": a, "exit_ms": z - 1}
        return [tuple(r[c] for c in wf.TRADE_COLUMNS)]

    train, test = wf.run_fold(fn, wf.Fold("2020-01", "2020-02", "2020-03", "2020-03"), allowed=("2020-01", "2020-03"))
    assert train[0]["exit_ms"] == ms("2020-03-01") - 1
    assert test[0]["exit_reason"] == "END_OF_FOLD"


def test_a_month_outside_the_allowed_window_is_refused_before_the_trial_runs() -> None:
    def fn(first: str, last: str) -> list[object]:
        raise AssertionError("must not be called")

    with pytest.raises(PermissionError):
        wf.run_fold(fn, wf.Fold("2020-01", "2020-02", "2020-03", "2020-04"), allowed=("2020-01", "2020-03"))


@pytest.mark.parametrize("day", ["2020-02-29", "2020-04-01"])
def test_a_trade_outside_its_period_is_an_error(day: str) -> None:
    with pytest.raises(ValueError, match="outside"):
        wf.evaluate_blocks(lambda c: lambda a, z: [trade(day, 1.0)], [wf.Block("b", "2020-03", "2020-03")],
                           start_balance=100.0, n_trials=141, n_sharpes=2)


def test_a_trade_still_open_at_the_boundary_is_an_error() -> None:
    t = trade("2020-03-31", 1.0) | {"exit_ms": ms("2020-04-01")}
    with pytest.raises(ValueError, match="outside"):
        wf.evaluate_blocks(lambda c: lambda a, z: [t], [wf.Block("b", "2020-03", "2020-03")],
                           start_balance=100.0, n_trials=141, n_sharpes=2)


def test_selection_sees_training_trades_only_and_unselected_variants_never_open_the_test_window() -> None:
    fold = wf.Fold("2020-01", "2020-02", "2020-03", "2020-03")
    calls: list[tuple[str, float, str]] = []

    def make(v: str, cost: float):  # type: ignore[no-untyped-def]
        def fn(first: str, last: str) -> list[dict[str, object]]:
            calls.append((v, cost, first))
            good = (v == "a") == (first == "2020-01")  # "a" wins in training, loses in test
            return daily_trades(first, last, lambda t: 1.0 if good else -1.0)
        return fn

    r = wf.walk_forward(make, ["a", "b"], [fold], wf.by_expectancy_r("b"), start_balance=1000.0, n_trials=141, n_sharpes=2)
    assert r.selected == ("a",)
    assert r.base.net_usd == pytest.approx(-31.0)
    assert ("b", 1.0, "2020-03") not in calls
    assert [c for c in calls if c[2] == "2020-03"] == [("a", 1.0, "2020-03"), ("a", 1.25, "2020-03"), ("a", 1.5, "2020-03")]
    assert all(c[1] == 1.0 for c in calls if c[2] == "2020-01")


def test_selector_falls_back_to_the_default_on_few_trades_or_a_tie() -> None:
    s = wf.by_expectancy_r("tp1R", min_trades=2)
    up, down = [trade("2020-01-01", 2.0)] * 2, [trade("2020-01-01", 1.0)] * 2
    assert s({"tp1R": down, "time": up}) == "time"
    assert s({"tp1R": down, "time": up[:1]}) == "tp1R"
    assert s({"tp1R": up, "time": up}) == "tp1R"


def test_blocks_report_each_block_and_the_pooled_series() -> None:
    nets = {"2020-01": [10.0, -20.0], "2020-02": [-10.0, 30.0]}

    def make(cost: float):  # type: ignore[no-untyped-def]
        return lambda a, z: [trade(f"{a}-{10 + i}", n - (cost - 1) * 4) for i, n in enumerate(nets[a])]

    r = wf.evaluate_blocks(make, [wf.Block("jan", "2020-01", "2020-01"), wf.Block("feb", "2020-02", "2020-02")],
                           start_balance=100.0, n_trials=141, n_sharpes=2, days="all")
    jan, feb = r.base.periods
    assert (jan.label, jan.trades, jan.net_usd) == ("jan", 2, -10.0)
    assert jan.max_dd == pytest.approx(20 / 110)
    assert feb.profit_factor == pytest.approx(3.0)
    assert r.base.profit_factor == pytest.approx(40 / 30)
    assert r.by_cost[1.25].net_usd == pytest.approx(6.0)
    # each block restarts at 100; the pooled curve chains the returns: 110, 90, then x0.9, then x1.2/0.9
    assert r.base.max_dd == pytest.approx(1 - 81 / 110)
    assert r.base.daily_equity[-1][1] == pytest.approx(100 * 0.9 * 1.2)
    assert len(r.base.daily_equity) == 31 + 29
    assert len(r.base.trades) == 4 and r.base.trades[2]["period"] == "feb"


def test_mark_to_market_equity_is_used_when_supplied() -> None:
    def make(cost: float):  # type: ignore[no-untyped-def]
        def fn(a: str, z: str) -> wf.TrialRun:
            return wf.TrialRun([trade("2020-01-20", 5.0)], [(ms("2020-01-10") + 5, 70.0), (ms("2020-01-20") + 7_200_000, 105.0)])
        return fn

    r = wf.evaluate_blocks(make, [wf.Block("b", "2020-01", "2020-01")], start_balance=100.0, n_trials=141, n_sharpes=2)
    assert r.base.max_dd == pytest.approx(0.30) and r.base.equity_basis == "mtm"


def test_dsr_equals_selection_stats_on_the_stitched_daily_returns() -> None:
    rng = np.random.default_rng(1)
    noise = {t: float(rng.normal(0.3, 1.0)) for t in range(ms("2020-01-01"), ms("2020-07-01"), DAY)}
    sharpes = [0.1, -0.05, 0.02]
    r = wf.evaluate_blocks(lambda c: lambda a, z: daily_trades(a, z, lambda t: noise[t]),
                           [wf.Block("b", "2020-01", "2020-06")], start_balance=1000.0, n_trials=141, n_sharpes=2,
                           trial_sharpes=sharpes, days="all")
    eq = np.array([1000.0] + [e for _, e in r.base.daily_equity])
    want = selection_stats.deflated_sharpe_ratio(eq[1:] / eq[:-1] - 1, sharpes, 141)
    assert r.dsr == pytest.approx(want.dsr)


def test_dsr_needs_the_trial_sharpes_and_the_gate_fails_without_them() -> None:
    r = wf.evaluate_blocks(lambda c: steady(), [wf.Block("b", "2020-01", "2020-06")], start_balance=1000.0, n_trials=141, n_sharpes=2)
    assert r.dsr is None
    assert failed(wf.demo_gate(r)) == ["dsr"]
    done = wf.with_dsr(r, [0.1, 0.0, 0.2])
    assert done.dsr is not None and done.n_trial_sharpes == 3 and r.dsr is None


def test_walk_forward_never_deflates_with_its_own_two_variants() -> None:
    """Auditor B3: two look-alike variants gave DSR 0.999 where the six registered trials give 0.67."""
    f = wf.Fold("2020-01", "2020-02", "2020-03", "2020-05")
    r = wf.walk_forward(lambda v, c: steady(), ["a", "b"], [f], wf.by_expectancy_r("a"), start_balance=1000.0, n_trials=141, n_sharpes=2)
    assert set(r.train_sharpes) == {"a", "b"} and r.dsr is None and not wf.demo_gate(r)["ok"]


def test_a_halt_inside_a_test_block_fails_the_gate_although_the_day_ends_well() -> None:
    """Auditor B1: -21 % inside a day, recovered by the evening, was invisible in the day-end equity."""
    def crash(first: str, last: str) -> wf.TrialRun:
        g = RiskGuard(1000.0)
        run = steady()(first, last)
        if first == "2020-01":
            t = ms("2020-01-10")
            assert g.admit(t, "x", 10.0).ok
            g.mark(t + 1, 790.0)
            g.close(t + 2, "x", 1001.0)
        g.finish()
        return wf.TrialRun.from_guard(run.trades, g)

    blocks = [wf.Block("a", "2020-01", "2020-03"), wf.Block("b", "2020-04", "2020-06")]
    r = wf.evaluate_blocks(lambda c: crash, blocks, start_balance=1000.0, n_trials=141, n_sharpes=2, trial_sharpes=[0.1, 0.0])
    assert [p.halted for p in r.base.periods] == [True, False]
    assert r.base.max_dd == pytest.approx(0.21)
    assert failed(wf.demo_gate(r)) == ["max_dd", "not_halted", "cost_x1.25_not_halted"]


def test_a_run_that_does_not_report_the_risk_guard_can_not_pass_the_gate() -> None:
    r = wf.evaluate_blocks(lambda c: lambda a, z: steady()(a, z).trades, [wf.Block("b", "2020-01", "2020-06")],
                           start_balance=1000.0, n_trials=141, n_sharpes=2, trial_sharpes=[0.1, 0.0])
    assert r.base.halted is None and failed(wf.demo_gate(r)) == ["not_halted", "cost_x1.25_not_halted"]


def test_a_variant_halted_in_training_is_reported() -> None:
    f = wf.Fold("2020-01", "2020-02", "2020-03", "2020-03")
    r = wf.walk_forward(lambda v, c: steady(halted=v == "b"), ["a", "b"], [f], wf.by_expectancy_r("a"), start_balance=1000.0,
                        n_trials=141, n_sharpes=2)
    assert r.train_halted == (("b",),)


@pytest.mark.parametrize("reason", ["SL", "TP", "TIME_EXIT", "END_OF_FOLD"])
def test_an_exit_on_the_first_quote_after_a_weekend_boundary_is_accepted(reason: str) -> None:
    """Auditor M1: 2020-02-29 is a Saturday, so the first quote after the February fold is on Sunday 22:05."""
    quotes = np.array([ms("2020-02-28"), ms("2020-03-01") + 79_500_000, ms("2020-03-01") + 79_560_000])
    t = trade("2020-02-28", -1.0, reason=reason) | {"exit_ms": int(quotes[1])}
    b = [wf.Block("b", "2020-02", "2020-02")]
    r = wf.evaluate_blocks(lambda c: lambda a, z: wf.TrialRun([t], quotes_ms=(quotes,)), b, start_balance=100.0, n_trials=141, n_sharpes=2)
    assert r.base.trades[0]["exit_reason"] == "END_OF_FOLD"
    late = t | {"exit_ms": int(quotes[2]), "exit_reason": reason}  # one quote later: the trade ran into the next period
    with pytest.raises(ValueError, match="outside"):
        wf.evaluate_blocks(lambda c: lambda a, z: wf.TrialRun([late], quotes_ms=(quotes,)), b, start_balance=100.0, n_trials=141, n_sharpes=2)


@pytest.mark.parametrize("sharpes", [[0.1, 0.0], [0.1, 0.0, 0.2, float("nan"), 0.0, 0.1], [0.1] * 5])
def test_dsr_needs_as_many_finite_sharpes_as_the_specification_has_trials(sharpes: list[float]) -> None:
    r = wf.evaluate_blocks(lambda c: steady(), [wf.Block("b", "2020-01", "2020-06")], start_balance=1000.0, n_trials=141,
                           n_sharpes=6, trial_sharpes=sharpes)
    assert r.dsr is None and failed(wf.demo_gate(r)) == ["dsr"]
    assert wf.with_dsr(r, [0.1, 0.0, 0.2, -0.1, 0.0, 0.1]).dsr is not None


def test_look_alike_trials_do_not_inflate_the_dsr() -> None:
    """Auditor: six near-identical variants have almost no Sharpe variance, so 141 trials deflated an annual Sharpe of 1.0 to
    only 0.92. Pure noise over T days alone spreads the Sharpes by 1/sqrt(T): that is the floor, and the DSR is about 0.21."""
    n = 850
    x = np.random.default_rng(0).normal(size=n)
    x = (x - x.mean()) / x.std(ddof=1)
    returns = list(0.01 * (x + 1.0 / math.sqrt(252)))
    alike = [0.0600, 0.0605, 0.0610, 0.0615, 0.0620, 0.0630]
    got = wf._dsr(returns, alike, 141, 6)
    raw = selection_stats.deflated_sharpe_ratio(returns, alike, 141)
    sr0 = selection_stats.expected_max_sharpe(1 / n, 141)
    assert raw.dsr > 0.9
    assert got == pytest.approx(selection_stats.probabilistic_sharpe_ratio(raw.sr_daily, sr0, n, raw.skew, raw.kurt))
    assert got == pytest.approx(0.21, abs=0.03)


def test_the_number_of_sharpes_has_no_default() -> None:
    with pytest.raises(TypeError):
        wf.evaluate_blocks(lambda c: steady(), [wf.Block("b", "2020-01", "2020-06")], start_balance=1000.0, n_trials=141)  # type: ignore[call-arg]
    with pytest.raises(ValueError):
        wf.evaluate_blocks(lambda c: steady(), [wf.Block("b", "2020-01", "2020-06")], start_balance=1000.0, n_trials=141, n_sharpes=1)


def test_a_halt_at_cost_x125_fails_the_gate() -> None:
    r = wf.evaluate_blocks(lambda c: steady(halted=c == 1.25), [wf.Block("b", "2020-01", "2020-06")], start_balance=1000.0,
                           n_trials=141, n_sharpes=2, trial_sharpes=[0.1, 0.0])
    assert failed(wf.demo_gate(r)) == ["cost_x1.25_not_halted"]


def test_an_intraday_drawdown_is_measured_from_the_peak_of_an_earlier_period() -> None:
    """Auditor: -12 % at the end of the first period, then 12 % down inside a day of the second = 22.56 % from the peak."""
    def fn(first: str, last: str) -> wf.TrialRun:
        t, g = wf.span_ms(first, last)[0] + 10 * DAY, RiskGuard(100.0)
        assert g.admit(t, "x", 1.0).ok
        if first == "2020-01":
            g.close(t + 1, "x", 88.0)
            net = -12.0
        else:
            g.mark(t + 1, 88.0)
            g.close(t + 2, "x", 101.0)
            net = 1.0
        g.finish()
        return wf.TrialRun.from_guard([{"entry_ms": t, "exit_ms": t + 2, "net_usd": net, "exit_reason": "TP"}], g)

    r = wf.evaluate_blocks(lambda c: fn, [wf.Block("a", "2020-01", "2020-01"), wf.Block("b", "2020-02", "2020-02")],
                           start_balance=100.0, n_trials=141, n_sharpes=2)
    assert [p.max_dd for p in r.base.periods] == [pytest.approx(0.12), pytest.approx(0.12)]
    assert r.base.max_dd == pytest.approx(1 - 0.88 * 0.88)


def test_one_continuous_run_is_judged_as_a_whole_and_cut_into_periods_for_the_report() -> None:
    def fn(first: str, last: str) -> list[dict[str, object]]:
        assert (first, last) == ("2020-01", "2020-03")
        return [trade("2020-01-10", 20.0), trade("2020-02-10", -12.0), trade("2020-03-10", 6.0), trade("2020-03-11", -3.0)]

    r = wf.evaluate_blocks(lambda c: fn, [wf.Block("OOS", "2020-01", "2020-03")], start_balance=100.0, n_trials=141, n_sharpes=2)
    cut = wf.by_period(r.base, [wf.Block("jan-feb", "2020-01", "2020-02"), wf.Block("mar", "2020-03", "2020-03")])
    assert [(p.label, p.trades, p.net_usd, p.profit_factor) for p in cut] == [("jan-feb", 2, 8.0, 20 / 12), ("mar", 2, 3.0, 2.0)]
    assert [p.max_dd for p in cut] == [pytest.approx(0.10), pytest.approx(3 / 114)]
    assert r.base.max_dd == pytest.approx(0.10)
    with pytest.raises(ValueError, match="cover"):
        wf.by_period(r.base, [wf.Block("jan", "2020-01", "2020-01")])


def test_ruin_inside_a_block_is_a_full_drawdown_not_a_sign_flip() -> None:
    r = wf.evaluate_blocks(lambda c: lambda a, z: [trade("2020-01-10", -150.0), trade("2020-01-12", 500.0)],
                           [wf.Block("b", "2020-01", "2020-01")], start_balance=100.0, n_trials=141, n_sharpes=2)
    assert r.base.max_dd == 1.0 and r.base.daily_equity[-1][1] == 0.0


def test_no_loss_and_no_trade() -> None:
    b = [wf.Block("b", "2020-01", "2020-01")]
    one = wf.evaluate_blocks(lambda c: lambda a, z: [trade("2020-01-10", 1.0)], b, start_balance=100.0, n_trials=141, n_sharpes=2)
    assert one.base.profit_factor == math.inf
    none = wf.evaluate_blocks(lambda c: lambda a, z: [], b, start_balance=100.0, n_trials=141, n_sharpes=2)
    assert none.base.profit_factor is None and not wf.demo_gate(none)["ok"]


def test_blocks_must_be_in_order_and_disjoint_and_may_use_dates() -> None:
    assert wf.span_ms("2020-01-15", "2020-01-16") == (ms("2020-01-15"), ms("2020-01-17"))
    with pytest.raises(ValueError, match="order"):
        wf.evaluate_blocks(lambda c: lambda a, z: [], [wf.Block("a", "2020-01", "2020-02"), wf.Block("b", "2020-02", "2020-03")],
                           start_balance=100.0, n_trials=141, n_sharpes=2)
