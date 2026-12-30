"""Unit tests: crypto cost / funding / lot / liquidation arithmetic (hand-computed values)."""

from __future__ import annotations

import pytest

from vektorix.backtest.crypto_costs import CryptoCosts, funding_payment, risk_flags

C = CryptoCosts.for_symbol("BTCUSDT")


def test_round_qty_floors_and_rejects_below_minimum() -> None:
    assert C.round_qty(0.0019, 100_000) == 0.001  # floored to step, notional 100 >= 100
    assert C.round_qty(0.0009, 100_000) == 0.0  # below min_qty
    assert C.round_qty(0.001, 40_000) == 0.0  # notional 40 < 50
    assert C.min_order_qty(40_000) == 0.002  # ceil(50/40000/0.001) = 2 steps
    eth = CryptoCosts.for_symbol("ETHUSDT")
    assert eth.min_order_qty(3_000) == 0.007  # ceil(20/3000/0.001) = 7 steps


def test_fill_price_is_against_the_trade() -> None:
    assert C.fill_price(+1, 100_000) == pytest.approx(100_020)
    assert C.fill_price(-1, 100_000) == pytest.approx(99_980)


def test_round_trip_cost_hand_value() -> None:
    # qty 0.01, 100000 -> 99000: fees 0.0005*(1000+990)=0.995, slip 0.01*(199000)*2e-4=0.398
    assert C.round_trip_cost(0.01, 100_000, 99_000) == pytest.approx(0.995 + 0.398)


def test_liquidation_price_both_sides() -> None:
    assert C.liquidation_price(+1, 100_000, 10) == pytest.approx(100_000 * (1 - (0.1 - 0.004)))
    assert C.liquidation_price(-1, 100_000, 10) == pytest.approx(100_000 * (1 + (0.1 - 0.004)))


def test_funding_only_counts_instants_inside_open_close() -> None:
    ts = [1000, 2000, 3000]
    rate = [0.0001, -0.0002, 0.0003]
    mark = lambda t: 100.0  # noqa: E731
    # open==1000 excluded (open < t), close==3000 included -> 2000 and 3000
    long_pay = funding_payment(+1, 2.0, 1000, 3000, ts, rate, mark)
    assert long_pay == pytest.approx(2 * 100 * (-0.0002 + 0.0003))
    assert funding_payment(-1, 2.0, 1000, 3000, ts, rate, mark) == pytest.approx(-long_pay)
    assert funding_payment(+1, 2.0, 3000, 4000, ts, rate, mark) == 0.0


def test_risk_flags_small_account_forced_min_lot() -> None:
    f = risk_flags(C, equity=50.0, price=100_000, stop_dist_frac=0.01, risk_frac=0.01, leverage=10)
    assert f["forced_to_min_lot"] is True
    assert f["qty"] == 0.001
    assert f["loss_at_sl_pct_equity"] == pytest.approx(2.0)  # 0.001*100000*0.01 = 1.0 of 50
    assert f["margin_exceeds_equity"] is False  # margin 10 <= 50
    assert f["stop_beyond_safe_liq_distance"] is False
