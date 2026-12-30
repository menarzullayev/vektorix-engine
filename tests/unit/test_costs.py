"""Cost arithmetic of COST_MODEL_SPEC v1.0: scenarios, spread stress, slippage, commission, swap rollovers."""

from datetime import UTC, datetime

import numpy as np
import pytest

from vektorix.backtest import costs as c


def ms(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp()) * 1000


def test_scenario_table_matches_the_cost_model() -> None:
    base = c.scenario("BASE", "SWAP0", "EURUSD")
    assert (base.spread_mult, base.slip_points, base.slip_spread_mult, base.commission_per_lot, base.swap_long, base.swap_short) == (1.0, 0, 0.0, 0.0, 0.0, 0.0)
    a = c.scenario("SS06A", "SWAPCUR", "EURUSD")
    assert (a.spread_mult, a.slip_points, a.slip_spread_mult, a.commission_per_lot, a.swap_long, a.swap_short) == (1.5, 10, 0.0, 0.0, -5.6, 0.0)
    b = c.scenario("SS06B", "SWAP2X", "GBPUSD")
    assert (b.spread_mult, b.slip_points, b.commission_per_lot, b.swap_long, b.swap_short) == (1.5, 10, 7.0, -2.6, -2.8)
    gold = c.scenario("SS06A", "SWAPCUR", "XAUUSD")
    assert (gold.slip_points, gold.slip_spread_mult, gold.swap_long, gold.swap_short) == (0, 0.5, -471.7, 0.0)
    assert c.scenario("SS06A", "SWAPCUR", "XAUUSD", gold_heavy_slippage=True).slip_spread_mult == 1.5
    assert c.scenario("BASE", "SWAPCUR", "XAUUSD").slip_spread_mult == 0.0, "no slippage in the base scenario"
    with pytest.raises(ValueError):
        c.scenario("SS06C", "SWAP0", "EURUSD")
    with pytest.raises(ValueError):
        c.scenario("BASE", "SWAP3X", "EURUSD")


def test_twice_the_swap_is_always_against_the_trader() -> None:
    two = c.scenario("BASE", "SWAP2X", "EURUSD")
    assert two.swap_long == -11.2 and two.swap_short == 0.0  # twice a zero rate stays zero
    assert c.scenario("BASE", "SWAP2X", "XAUUSD").swap_long == -943.4


def test_spread_stress_is_symmetric_and_keeps_integers() -> None:
    bid = np.array([110_000, 110_000, 110_000, 110_000], dtype=np.int64)
    ask = bid + np.array([8, 7, 1, 0])
    b, a = c.stress_ticks(bid, ask, 1.5)
    assert (a - b).tolist() == [12, 11, 2, 0], "8 -> 12, 7 -> 10.5 -> 11, 1 -> 1.5 -> 2, 0 stays 0"
    assert (bid - b).tolist() == [2, 2, 0, 0] and (a - ask).tolist() == [2, 2, 1, 0], "the odd point goes to the ask"
    assert ((b + a) - (bid + ask)).tolist() == [0, 0, 1, 0]
    same_b, same_a = c.stress_ticks(bid, ask, 1.0)
    assert same_b is bid and same_a is ask


def test_slippage_books_every_execution_against_the_trade() -> None:
    fx = c.Costs(c.scenario("SS06A", "SWAP0", "EURUSD"))
    assert fx.exec_price(110_000, buy=True, spread=8) == 110_010 and fx.exec_price(110_000, buy=False, spread=8) == 109_990
    gold = c.Costs(c.scenario("SS06A", "SWAP0", "XAUUSD"))
    assert gold.slip(170) == 85 and gold.slip(171) == 86 and gold.slip(1) == 1, "half a spread, rounded half up"
    assert gold.exec_price(1_500_000, True, 170) == 1_500_085
    assert c.ZERO.exec_price(110_000, True, 8) == 110_000 and c.ZERO.exec_price(110_000, False, 8) == 110_000


def test_commission_is_proportional_and_charged_once() -> None:
    k = c.Costs(c.scenario("SS06B", "SWAP0", "EURUSD"))
    assert k.commission_usd(10, 0.01) == pytest.approx(0.70), "0.10 lot -> 0.70 USD"
    assert k.commission_usd(100, 0.01) == pytest.approx(7.0)
    assert c.Costs(c.scenario("SS06A", "SWAP0", "EURUSD")).commission_usd(100, 0.01) == 0.0


def test_rollovers_follow_new_york_five_pm_through_both_clock_changes() -> None:
    times, weights = c.rollovers(ms("2019-10-28T00:00:00"), ms("2019-11-09T00:00:00"))
    got = [(datetime.fromtimestamp(t / 1000, UTC).strftime("%a %d %H:%M"), w) for t, w in zip(times, weights, strict=True)]
    assert got == [("Mon 28 21:00", 1), ("Tue 29 21:00", 1), ("Wed 30 21:00", 3), ("Thu 31 21:00", 1), ("Fri 01 21:00", 1),
                   ("Mon 04 22:00", 1), ("Tue 05 22:00", 1), ("Wed 06 22:00", 3), ("Thu 07 22:00", 1), ("Fri 08 22:00", 1)], \
        "21:00 UTC while the US is on summer time, 22:00 UTC after 2019-11-03; no Saturday or Sunday"
    assert sum(weights) == 14, "seven per week"


def test_swap_weight_counts_rollovers_the_position_was_open_across() -> None:
    times, weights = c.rollovers(ms("2019-11-04T00:00:00"), ms("2019-11-09T00:00:00"))
    k = c.Costs(c.scenario("BASE", "SWAPCUR", "EURUSD"), times, weights)
    mon = ms("2019-11-04T22:00:00")
    assert k.swap_weight(mon - 1, mon) == 1, "closed exactly at the rollover: charged"
    assert k.swap_weight(mon, mon + 1) == 0, "opened exactly at the rollover: not charged"
    assert k.swap_weight(mon - 1, mon - 1) == 0
    assert k.swap_weight(ms("2019-11-04T10:00:00"), ms("2019-11-07T10:00:00")) == 5, "Mon 1 + Tue 1 + Wed 3"
    assert k.swap_weight(ms("2019-11-08T10:00:00"), ms("2019-11-08T23:00:00")) == 1, "Friday's rollover is charged"
    assert c.ZERO.swap_weight(0, 10**15) == 0


def test_swap_money_uses_the_side_rate_and_the_point_value() -> None:
    times, weights = c.rollovers(ms("2019-11-04T00:00:00"), ms("2019-11-09T00:00:00"))
    step_value = 100_000.0 * 0.01 / 1e5  # USD per point for 0.01 lot of EURUSD
    k = c.Costs(c.scenario("BASE", "SWAPCUR", "EURUSD"), times, weights)
    assert k.swap_usd(side=1, weight=3, steps=100, step_value=step_value) == pytest.approx(-5.6 * 3 * 1.0), "1 lot long over Wednesday"
    assert k.swap_usd(side=-1, weight=3, steps=100, step_value=step_value) == 0.0
    gold_step = 100.0 * 0.01 / 1e3
    g = c.Costs(c.scenario("BASE", "SWAPCUR", "XAUUSD"), times, weights)
    assert g.swap_usd(1, 1, 100, gold_step) == pytest.approx(-47.17), "1 lot of gold, one night: 471.7 points x 0.10 USD"


def test_v2_cost_views_are_added_without_changing_the_first_wave_names() -> None:
    for sym in ("EURUSD", "GBPUSD", "XAUUSD"):
        s0 = c.scenario("V2S0", "SWAP0", sym)
        assert (s0.name, s0.spread_mult, s0.slip_points, s0.slip_spread_mult, s0.commission_per_lot) == ("V2S0-SWAP0", 1.5, 0, 0.0, 0.0)
        s1 = c.scenario("V2S1", "SWAP0", sym)
        assert (s1.name, s1.spread_mult, s1.slip_points, s1.slip_spread_mult, s1.commission_per_lot) == ("V2S1-SWAP0", 1.5, 0, 0.5, 0.0), \
            "S1: half the tick spread for ALL instruments, no fixed 10-point slippage"
    cur = c.scenario("V2S1", "SWAPCUR", "EURUSD")
    assert (cur.swap_long, cur.swap_short) == (-5.6, 0.0), "the swap column works as for the other views"
    with pytest.raises(ValueError):
        c.scenario("V2S1", "SWAP0", "XAUUSD", gold_heavy_slippage=True)
    with pytest.raises(ValueError):
        c.scenario("V2S2", "SWAP0", "EURUSD")


def test_v2s1_slippage_is_half_the_tick_spread_rounded_half_up() -> None:
    k = c.Costs(c.scenario("V2S1", "SWAP0", "EURUSD"))
    assert k.slip(12) == 6 and k.slip(11) == 6 and k.slip(1) == 1 and k.slip(0) == 0
    assert k.exec_price(110_000, buy=True, spread=11) == 110_006 and k.exec_price(110_000, buy=False, spread=11) == 109_994
    zero = c.Costs(c.scenario("V2S0", "SWAP0", "EURUSD"))
    assert zero.exec_price(110_000, True, 12) == 110_000, "S0: no slippage"


def test_first_wave_scenarios_are_unchanged_objects() -> None:
    """Frozen expectations of every existing name (``Scenario`` is a frozen dataclass: equality is field-wise)."""
    expect = {
        ("BASE", "SWAP0", "EURUSD"): c.Scenario("BASE-SWAP0", 1.0, 0, 0.0, 0.0, 0.0, 0.0),
        ("SS06A", "SWAPCUR", "EURUSD"): c.Scenario("SS06A-SWAPCUR", 1.5, 10, 0.0, 0.0, -5.6, 0.0),
        ("SS06B", "SWAP2X", "GBPUSD"): c.Scenario("SS06B-SWAP2X", 1.5, 10, 0.0, 7.0, -2.6, -2.8),
        ("SS06A", "SWAPCUR", "XAUUSD"): c.Scenario("SS06A-SWAPCUR", 1.5, 0, 0.5, 0.0, -471.7, 0.0),
    }
    for (cost, swap, sym), sc in expect.items():
        assert c.scenario(cost, swap, sym) == sc
    assert c.scenario("SS06A", "SWAP0", "XAUUSD", gold_heavy_slippage=True) == c.Scenario("SS06A-SWAP0-GOLDHEAVY", 1.5, 0, 1.5, 0.0, 0.0, 0.0)
