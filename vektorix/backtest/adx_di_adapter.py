"""ADXDiAdapter — ADX+DI Crossover strategy for VektoriX BT-4.

Entry rule:
  DI+ crosses above DI- AND ADX > threshold  →  BUY
  DI- crosses above DI+ AND ADX > threshold  →  SELL

Exit (via BacktestRunner SL/TP):
  SL = entry ± ATR × stop_atr_mult
  TP = entry ∓ ATR × stop_atr_mult × rr_ratio

Session filter: session_start_utc ≤ bar.hour < session_end_utc (UTC).
Warmup: warmup_bars minimum before any signal fires (Wilder convergence).
All indicator math is inline; no external TA library required.
"""

from __future__ import annotations

from decimal import Decimal

from vektorix.core.shared_kernel import (
    Instrument,
    Quantity,
    Side,
    Signal,
    StrategyInstanceId,
)
from vektorix.ports.market_data import Bar as VktBar


class ADXDiAdapter:
    """StrategyProtocol: Wilder ADX + DI Crossover with ATR-based SL/TP."""

    def __init__(
        self,
        instrument: Instrument,
        strategy_id: StrategyInstanceId,
        *,
        lot_size: Quantity | None = None,
        adx_period: int = 14,
        adx_threshold: float = 25.0,
        stop_atr_mult: float = 2.0,
        rr_ratio: float = 2.0,
        session_start_utc: int = 7,
        session_end_utc: int = 16,
        warmup_bars: int = 50,
    ) -> None:
        self._instrument = instrument
        self._sid = strategy_id
        self._lot_size = lot_size or Quantity(Decimal("0.01"))
        self._n = adx_period
        self._adx_threshold = adx_threshold
        self._stop_atr_mult = Decimal(str(stop_atr_mult))
        self._rr_ratio = Decimal(str(rr_ratio))
        self._session_start = session_start_utc
        self._session_end = session_end_utc
        self._warmup = warmup_bars

        self._prev: VktBar | None = None
        self._bar_count = 0

        # Wilder smoothing accumulators
        self._atr_w: float | None = None
        self._pdm_w: float | None = None
        self._ndm_w: float | None = None
        self._adx_w: float | None = None

        # Previous DI values for crossover detection
        self._prev_dip: float | None = None
        self._prev_dim: float | None = None

        self._last_side: Side | None = None

    def _ws(self, prev: float | None, val: float) -> float:
        """One Wilder-smooth step: prev*(n-1)/n + val/n."""
        return val if prev is None else prev * (self._n - 1) / self._n + val / self._n

    def on_bar(self, bar: VktBar) -> Signal | None:
        self._bar_count += 1

        if self._prev is None:
            self._prev = bar
            return None

        prev = self._prev
        self._prev = bar

        h  = float(bar.high.value)
        l  = float(bar.low.value)
        ph = float(prev.high.value)
        pl = float(prev.low.value)
        pc = float(prev.close.value)

        tr  = max(h - l, abs(h - pc), abs(l - pc))
        up  = h - ph
        dn  = pl - l
        pdm = up if (up > 0 and up > dn) else 0.0
        ndm = dn if (dn > 0 and dn > up) else 0.0

        self._atr_w = self._ws(self._atr_w, tr)
        self._pdm_w = self._ws(self._pdm_w, pdm)
        self._ndm_w = self._ws(self._ndm_w, ndm)

        atr = self._atr_w
        if atr is None or atr < 1e-10:
            return None

        dip = 100.0 * (self._pdm_w / atr)  # type: ignore[operator]
        dim = 100.0 * (self._ndm_w / atr)  # type: ignore[operator]
        di_sum = dip + dim
        dx = 100.0 * abs(dip - dim) / di_sum if di_sum > 1e-10 else 0.0
        self._adx_w = self._ws(self._adx_w, dx)
        adx = self._adx_w if self._adx_w is not None else 0.0

        prev_dip, prev_dim = self._prev_dip, self._prev_dim
        self._prev_dip, self._prev_dim = dip, dim

        # Warmup gate
        if self._bar_count < self._warmup:
            return None

        # Session filter
        if not (self._session_start <= bar.timestamp.value.hour < self._session_end):
            return None

        # ADX strength filter
        if adx < self._adx_threshold:
            return None

        # Need previous DI for crossover
        if prev_dip is None or prev_dim is None:
            return None

        # Crossover detection
        side: Side | None = None
        if prev_dip <= prev_dim and dip > dim:
            side = Side.BUY
        elif prev_dip >= prev_dim and dip < dim:
            side = Side.SELL

        if side is None:
            return None

        # Same-side suppression
        if side == self._last_side:
            return None

        # ATR-based SL/TP
        close = bar.close.value
        atr_d = Decimal(str(round(atr, 5)))
        sl_dist = atr_d * self._stop_atr_mult
        tp_dist = sl_dist * self._rr_ratio
        if side == Side.BUY:
            sl_price = close - sl_dist
            tp_price = close + tp_dist
        else:
            sl_price = close + sl_dist
            tp_price = close - tp_dist

        self._last_side = side
        return Signal(
            instrument=self._instrument,
            side=side,
            strategy_instance_id=self._sid,
            timestamp=bar.timestamp,
            requested_size=self._lot_size,
            sl_price=sl_price,
            tp_price=tp_price,
        )
