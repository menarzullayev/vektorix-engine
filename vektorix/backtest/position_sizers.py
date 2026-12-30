"""Position sizing models for BT-7.

All sizers share the callable signature:
    __call__(equity: Decimal, entry_price: Decimal, sl_price: Decimal) -> Decimal

Returns the lot size to use.  Minimum 0.01; rounded to 2 decimal places.
"""

from __future__ import annotations

import math
from decimal import ROUND_DOWN, Decimal

_MIN_LOT = Decimal("0.01")
_LOT_STEP = Decimal("0.01")


def _clamp(lot: Decimal, max_lot: Decimal) -> Decimal:
    lot = lot.quantize(_LOT_STEP, rounding=ROUND_DOWN)
    return max(_MIN_LOT, min(max_lot, lot))


class FixedLot:
    """Constant lot size — baseline reference."""

    def __init__(self, lot: Decimal, max_lot: Decimal = Decimal("10.0")) -> None:
        self._lot = lot
        self._max = max_lot

    def __call__(self, equity: Decimal, entry_price: Decimal, sl_price: Decimal) -> Decimal:
        return self._lot


class FixedFractional:
    """Risk a fixed percentage of current equity per trade.

    lot = (equity × risk_pct / 100) / (sl_distance × contract_size)

    SL distance is the absolute price difference between entry and stop.
    """

    def __init__(
        self,
        risk_pct: float,
        contract_size: Decimal,
        max_lot: Decimal = Decimal("5.0"),
    ) -> None:
        self._risk_pct = Decimal(str(risk_pct)) / 100
        self._cs = contract_size
        self._max = max_lot

    def __call__(self, equity: Decimal, entry_price: Decimal, sl_price: Decimal) -> Decimal:
        sl_dist = abs(entry_price - sl_price)
        if sl_dist <= 0:
            return _MIN_LOT
        risk_amt = equity * self._risk_pct
        lot = risk_amt / (sl_dist * self._cs)
        return _clamp(lot, self._max)


class VolatilityTarget:
    """Size positions to hit a target annualised portfolio volatility.

    Treats sl_distance as a proxy for the trade's daily price range.
    risk_pct_per_trade = annual_vol_pct / sqrt(252)
    """

    def __init__(
        self,
        annual_vol_pct: float,
        contract_size: Decimal,
        max_lot: Decimal = Decimal("5.0"),
    ) -> None:
        risk_pct = annual_vol_pct / math.sqrt(252)
        self._inner = FixedFractional(risk_pct, contract_size, max_lot)

    def __call__(self, equity: Decimal, entry_price: Decimal, sl_price: Decimal) -> Decimal:
        return self._inner(equity, entry_price, sl_price)


class KellyFraction:
    """Fractional Kelly criterion.

    Computes Kelly fraction from win_rate and avg_rr (avg_win / avg_loss),
    then scales by kelly_scale, capped at max_risk_pct of equity.

    kelly = win_rate - (1 - win_rate) / avg_rr
    risk_pct = min(kelly × kelly_scale, max_risk_pct) / 100
    lot = equity × risk_pct / (sl_dist × contract_size)
    """

    def __init__(
        self,
        win_rate: float,
        avg_rr: float,
        kelly_scale: float,
        contract_size: Decimal,
        max_risk_pct: float = 2.5,
        max_lot: Decimal = Decimal("5.0"),
    ) -> None:
        kelly = win_rate - (1.0 - win_rate) / avg_rr  # fraction 0-1
        kelly_frac = max(0.0, kelly * kelly_scale)       # scaled fraction
        kelly_frac = min(kelly_frac, max_risk_pct / 100.0)  # cap to max%
        self._inner = FixedFractional(kelly_frac * 100.0, contract_size, max_lot)
        self.effective_risk_pct = kelly_frac * 100.0  # in percent units

    def __call__(self, equity: Decimal, entry_price: Decimal, sl_price: Decimal) -> Decimal:
        return self._inner(equity, entry_price, sl_price)
