"""EMAMomentumAdapter — EMA Crossover + Momentum filter for VektoriX BT-4 Phase 3.

Entry rule:
  EMA_fast crosses above EMA_slow AND 20-bar ROC > roc_threshold  →  BUY
  EMA_fast crosses below EMA_slow AND 20-bar ROC < -roc_threshold →  SELL

ROC = (close - close[n]) / close[n] × 100  (rate-of-change %)
SL/TP: ATR-based via Signal.sl_price / Signal.tp_price.
"""

from __future__ import annotations

from collections import deque
from decimal import Decimal

from vektorix.core.shared_kernel import (
    Instrument,
    Quantity,
    Side,
    Signal,
    StrategyInstanceId,
)
from vektorix.ports.market_data import Bar as VktBar


class EMAMomentumAdapter:
    """StrategyProtocol: EMA crossover + momentum filter with ATR SL/TP."""

    def __init__(
        self,
        instrument: Instrument,
        strategy_id: StrategyInstanceId,
        *,
        lot_size: Quantity | None = None,
        ema_fast: int = 9,
        ema_slow: int = 21,
        atr_period: int = 14,
        roc_period: int = 20,
        roc_threshold: float = 0.5,
        stop_atr_mult: float = 1.5,
        rr_ratio: float = 2.0,
        session_start_utc: int = 7,
        session_end_utc: int = 16,
        warmup_bars: int = 60,
    ) -> None:
        self._instrument = instrument
        self._sid = strategy_id
        self._lot_size = lot_size or Quantity(Decimal("0.01"))
        self._session_start = session_start_utc
        self._session_end = session_end_utc
        self._warmup = warmup_bars
        self._roc_threshold = roc_threshold
        self._stop_atr_mult = Decimal(str(stop_atr_mult))
        self._rr_ratio = Decimal(str(rr_ratio))
        self._roc_period = roc_period

        self._af = 2.0 / (ema_fast + 1)
        self._as_ = 2.0 / (ema_slow + 1)
        self._n_atr = atr_period

        # EMA state
        self._ema_f: float | None = None
        self._ema_s: float | None = None

        # Previous EMA values for crossover
        self._prev_ef: float | None = None
        self._prev_es: float | None = None

        # ATR (Wilder)
        self._prev_close: float | None = None
        self._atr_w: float | None = None

        # Close history for ROC
        self._close_hist: deque[float] = deque(maxlen=roc_period + 1)

        self._bar_count = 0
        self._last_side: Side | None = None

    def _ema(self, prev: float | None, price: float, alpha: float) -> float:
        return price if prev is None else alpha * price + (1 - alpha) * prev

    def _wilder(self, prev: float | None, val: float) -> float:
        n = self._n_atr
        return val if prev is None else prev * (n - 1) / n + val / n

    def on_bar(self, bar: VktBar) -> Signal | None:
        self._bar_count += 1
        close = float(bar.close.value)
        high  = float(bar.high.value)
        low   = float(bar.low.value)

        self._close_hist.append(close)

        # EMAs
        prev_ef, prev_es = self._ema_f, self._ema_s
        self._ema_f = self._ema(self._ema_f, close, self._af)
        self._ema_s = self._ema(self._ema_s, close, self._as_)

        # ATR
        if self._prev_close is None:
            tr = high - low
        else:
            tr = max(high - low, abs(high - self._prev_close), abs(low - self._prev_close))
        self._prev_close = close
        self._atr_w = self._wilder(self._atr_w, tr)

        # Warmup gate
        if self._bar_count < self._warmup or self._atr_w is None:
            return None
        if len(self._close_hist) < self._roc_period + 1:
            return None
        if prev_ef is None or prev_es is None:
            return None

        ef, es = self._ema_f, self._ema_s
        assert ef is not None and es is not None

        # Session filter
        if not (self._session_start <= bar.timestamp.value.hour < self._session_end):
            return None

        # ROC
        oldest = list(self._close_hist)[0]
        roc = (close - oldest) / oldest * 100 if oldest > 0 else 0.0

        # Crossover detection
        side: Side | None = None
        if prev_ef <= prev_es and ef > es and roc > self._roc_threshold:
            side = Side.BUY
        elif prev_ef >= prev_es and ef < es and roc < -self._roc_threshold:
            side = Side.SELL

        if side is None:
            return None

        # Same-side suppression
        if side == self._last_side:
            return None

        # SL/TP from ATR
        close_d = bar.close.value
        atr = self._atr_w
        atr_d = Decimal(str(round(atr, 5)))
        sl_dist = atr_d * self._stop_atr_mult
        tp_dist = sl_dist * self._rr_ratio
        if side is Side.BUY:
            sl_price = close_d - sl_dist
            tp_price = close_d + tp_dist
        else:
            sl_price = close_d + sl_dist
            tp_price = close_d - tp_dist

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
