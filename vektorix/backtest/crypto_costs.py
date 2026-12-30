"""Crypto USDT-M perpetual cost, funding, lot and liquidation arithmetic (separate from ``costs.py``: that one is the MT5/FX model under audit).

Modelled:
* fee: ``fee_rate * notional`` on every fill (entry and exit), taker by default (stops and market orders are taker);
* slippage: fill moved AGAINST the trade by ``slip_bps`` of price, on every fill;
* funding: every funding instant ``t`` with ``open < t <= close`` pays ``side * qty * mark(t) * rate(t)``
  (a long pays when the rate is positive). ``mark`` is the close of the 1m bar that opens at ``t - 1 min`` (the last
  price known BEFORE the funding instant) so no future bar is used;
* lot rules: quantity is floored to ``step``; below ``min_qty`` or ``min_notional`` the order is unfillable (size 0);
* liquidation (isolated margin, one-way, fee-free approximation): long ``entry * (1 - 1/lev + mmr)``,
  short ``entry * (1 + 1/lev - mmr)``.

Numbers in ``BTCUSDT`` / ``ETHUSDT`` below are ASSUMPTIONS dated 2026-12-30: the official pages could not be read in this
session (see ``docs/crypto/CRYPTO_VOL_BREAKOUT_PREREG.md`` section 2). Replace after verification; nothing else changes.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class CryptoCosts:
    symbol: str
    taker_fee: float = 0.0005  # VIP0 taker, no BNB discount (assumption, 2026-12-30)
    maker_fee: float = 0.0002
    slip_bps: float = 2.0  # one-way, against the trade; market entry on a breakout bar (sensitivity 1 and 4 bps)
    step: float = 0.001  # quantity step (assumption)
    min_qty: float = 0.001
    min_notional: float = (
        50.0  # USDT; BTCUSDT 50 since 2026-04-14 (was 100), ETHUSDT 20: see for_symbol
    )
    mmr: float = 0.004  # maintenance margin rate, first bracket (UNVERIFIED assumption)
    liq_fee: float = 0.0125  # liquidation fee on notional (trading-rules page, 2026-12-30)

    @classmethod
    def for_symbol(cls, symbol: str, **kw: float) -> CryptoCosts:
        notional = {"BTCUSDT": 50.0, "ETHUSDT": 20.0}[
            symbol
        ]  # trading-rules page 2026-12-30, undated; applied to whole backtest
        return cls(symbol, min_notional=notional, **kw)

    def round_qty(self, qty: float, price: float) -> float:
        """Floor to step; 0.0 when the order would be rejected (min qty / min notional)."""
        q = math.floor(qty / self.step + 1e-9) * self.step
        if q < self.min_qty - 1e-12 or q * price < self.min_notional:
            return 0.0
        return round(q, 8)

    def min_order_qty(self, price: float) -> float:
        """Smallest accepted quantity at ``price``."""
        q = max(self.min_qty, math.ceil(self.min_notional / price / self.step - 1e-9) * self.step)
        return round(q, 8)

    def fill_price(self, side: int, price: float) -> float:
        """side +1 = buy fill (worse = higher), -1 = sell fill (worse = lower)."""
        return price * (1 + side * self.slip_bps / 1e4)

    def fee(self, qty: float, price: float, taker: bool = True) -> float:
        return qty * price * (self.taker_fee if taker else self.maker_fee)

    def round_trip_cost(self, qty: float, entry: float, exit_: float) -> float:
        """Fees + slippage (both fills, taker) in USDT; funding excluded."""
        slip = qty * (entry + exit_) * self.slip_bps / 1e4
        return self.fee(qty, entry) + self.fee(qty, exit_) + slip

    def liquidation_price(self, side: int, entry: float, leverage: float) -> float:
        return entry * (1 - side * (1 / leverage - self.mmr))

    def max_safe_stop_distance(self, entry: float, leverage: float, buffer: float = 0.5) -> float:
        """Largest SL distance (fraction of entry) that keeps SL at most ``buffer`` of the way to liquidation."""
        return buffer * max(1 / leverage - self.mmr, 0.0)


def funding_payment(
    side: int,
    qty: float,
    open_ms: int,
    close_ms: int,
    funding_ts_ms: list[int],
    funding_rate: list[float],
    mark_at: Callable[[int], float],
) -> float:
    """Funding paid (positive = cost) for a position open over ``(open_ms, close_ms]``. ``funding_ts_ms`` sorted."""
    lo = bisect_right(funding_ts_ms, open_ms)
    hi = bisect_right(funding_ts_ms, close_ms)
    return sum(side * qty * mark_at(funding_ts_ms[i]) * funding_rate[i] for i in range(lo, hi))


def risk_flags(
    costs: CryptoCosts,
    equity: float,
    price: float,
    stop_dist_frac: float,
    risk_frac: float,
    leverage: float,
) -> dict[str, object]:
    """Pre-registered $50-fit flags for one prospective trade (flag only, never a rejection)."""
    want_qty = equity * risk_frac / (price * stop_dist_frac)
    qty = costs.round_qty(want_qty, price)
    forced_min = qty == 0.0
    if forced_min:
        qty = costs.min_order_qty(price)
    loss_at_sl = qty * price * stop_dist_frac
    rt_cost = costs.round_trip_cost(qty, price, price * (1 - stop_dist_frac))
    margin = qty * price / leverage
    return {
        "qty": qty,
        "forced_to_min_lot": forced_min,
        "loss_at_sl_pct_equity": 100 * loss_at_sl / equity,
        "min_lot_loss_gt_2pct": 100 * loss_at_sl / equity > 2.0,
        "cost_gt_15pct_of_risk": rt_cost > 0.15 * loss_at_sl,
        "margin_exceeds_equity": margin > equity,
        "stop_beyond_safe_liq_distance": stop_dist_frac
        > costs.max_safe_stop_distance(price, leverage),
    }
