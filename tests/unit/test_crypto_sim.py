"""Unit tests: crypto 1m trade simulator on synthetic bars (hand-computed)."""

from __future__ import annotations

import numpy as np
import pytest

from vektorix.backtest.crypto_costs import CryptoCosts
from vektorix.backtest.crypto_sim import Bars, simulate_trade

T0 = 1_700_000_000_000 - (1_700_000_000_000 % 60_000)
FREE = CryptoCosts("BTCUSDT", taker_fee=0.0, slip_bps=0.0)


def mk(rows: list[tuple[float, float, float, float]]) -> Bars:
    a = np.array(rows, dtype=float)
    ts = T0 + 60_000 * np.arange(len(rows), dtype=np.int64)
    return Bars(ts, a[:, 0], a[:, 1], a[:, 2], a[:, 3])


def run(bars, side=1, sl=95.0, tp=110.0, costs=FREE, lev=5.0, f=None, **kw):
    fts, fr = f or ([], [])
    return simulate_trade(bars, 0, side, 1.0, sl, tp, costs, lev, fts, fr, **kw)


def test_sl_and_tp_in_same_bar_is_sl() -> None:
    t = run(mk([(100, 111, 94, 100)]))
    assert t.reason == "sl" and t.pnl == pytest.approx(-5.0)


def test_tp_hit_hand_value_with_costs() -> None:
    c = CryptoCosts("BTCUSDT", taker_fee=0.0005, slip_bps=2.0)
    t = run(mk([(100, 101, 99, 100), (100, 111, 99, 110)]), costs=c)
    en, ex = 100 * 1.0002, 110 * 0.9998
    assert t.reason == "tp"
    assert t.pnl == pytest.approx((ex - en) - 0.0005 * (en + ex))
    assert t.slippage == pytest.approx(100 * 2e-4 + 110 * 2e-4)


def test_gap_through_stop_fills_at_open() -> None:
    t = run(mk([(100, 101, 99, 100), (90, 91, 89, 90)]))
    assert t.reason == "sl_gap" and t.exit_px == 90 and t.pnl == pytest.approx(-10.0)


def test_short_side_mirror() -> None:
    t = run(mk([(100, 106, 99, 100)]), side=-1, sl=105.0, tp=90.0)
    assert t.reason == "sl" and t.pnl == pytest.approx(-5.0)


def test_funding_long_pays_short_receives() -> None:
    bars = mk([(100, 101, 99, 100)] * 4 + [(100, 111, 99, 110)])
    f = ([T0 + 2 * 60_000], [0.001])  # inside (entry, exit]
    assert run(bars, f=f).funding == pytest.approx(1.0 * 100 * 0.001)
    assert run(bars, side=-1, sl=105.0, tp=90.0, f=f).funding == pytest.approx(-0.1)
    assert run(bars, f=([T0], [0.001])).funding == 0.0  # instant at entry open is not paid


def test_funding_instant_after_in_bar_exit_not_paid() -> None:
    bars = mk([(100, 101, 99, 100), (100, 111, 99, 110)])
    assert run(bars, f=([T0 + 2 * 60_000], [0.001])).funding == 0.0


def test_liquidation_loses_margin_and_fee() -> None:
    c = CryptoCosts("BTCUSDT", taker_fee=0.0, slip_bps=0.0, mmr=0.004, liq_fee=0.0125)
    liq = c.liquidation_price(1, 100.0, 10)  # 90.4
    t = run(mk([(100, 101, 80, 85)]), sl=50.0, tp=None, costs=c, lev=10.0)
    assert t.reason == "liquidation" and t.exit_px == pytest.approx(liq)
    assert t.pnl == pytest.approx(-(100 / 10) - liq * 0.0125)


def test_sl_nearer_than_liquidation_is_sl() -> None:
    t = run(mk([(100, 101, 80, 85)]), sl=95.0, tp=None, lev=10.0)
    assert t.reason == "sl"


def test_time_exit_at_open_of_given_bar() -> None:
    t = run(mk([(100, 101, 99, 100), (100, 101, 99, 100), (103, 104, 102, 103)]), time_exit_i=2)
    assert t.reason == "time" and t.exit_px == 103 and t.pnl == pytest.approx(3.0)


def test_trailing_applies_next_bar_and_never_loosens() -> None:
    bars = mk([(100, 101, 99, 100), (100, 106, 99, 105), (105, 105, 96, 96)])
    seen: list[float] = []

    def upd(j: int, close: float, sl: float) -> float:
        seen.append(sl)
        return close - 3.0 if j == 1 else 50.0  # j=0 tries to loosen (ignored), j=1 tightens to 102

    t = run(bars, sl=95.0, tp=None, sl_updater=upd)
    assert seen[0] == 95.0 and seen[1] == 95.0  # j=0 attempt to loosen did not stick
    assert t.reason == "sl" and t.exit_px == 102.0 and t.exit_i == 2


def test_end_of_data_closes_at_last_close() -> None:
    t = run(mk([(100, 101, 99, 100), (100, 102, 99, 101)]), tp=None)
    assert t.reason == "end_of_data" and t.pnl == pytest.approx(1.0)
