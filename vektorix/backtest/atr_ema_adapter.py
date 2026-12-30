"""ATREMAAdapter — ATR/EMA State Machine strategy for VektoriX BT-4 Phase 2.

State machine (SCANNING → ARMED → signal):
  SCANNING: watch EMA alignment each bar.
    EMA14 > EMA18 > EMA24  →  ARMED (bullish)
    EMA14 < EMA18 < EMA24  →  ARMED (bearish)
  ARMED: alignment held, watch for ATR expansion.
    ATR > avg_ATR × expansion_ratio  →  emit signal, reset to SCANNING
    EMA alignment breaks              →  reset to SCANNING

EMAs: standard exponential (α = 2/(period+1)).
ATR: Wilder smoothing.
ATR average: rolling mean of last `atr_avg_bars` smoothed ATR values.
SL/TP: ATR-based passed via Signal.sl_price / Signal.tp_price.
"""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from enum import Enum, auto

from vektorix.core.shared_kernel import (
    Instrument,
    Quantity,
    Side,
    Signal,
    StrategyInstanceId,
)
from vektorix.ports.market_data import Bar as VktBar


class _State(Enum):
    SCANNING = auto()
    ARMED    = auto()


class ATREMAAdapter:
    """StrategyProtocol: ATR/EMA State Machine with ATR-based SL/TP."""

    def __init__(
        self,
        instrument: Instrument,
        strategy_id: StrategyInstanceId,
        *,
        lot_size: Quantity | None = None,
        ema_fast: int = 14,
        ema_mid: int = 18,
        ema_slow: int = 24,
        atr_period: int = 14,
        atr_avg_bars: int = 20,
        expansion_ratio: float = 1.5,
        stop_atr_mult: float = 2.0,
        rr_ratio: float = 1.5,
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
        self._expansion_ratio = expansion_ratio
        self._stop_atr_mult = Decimal(str(stop_atr_mult))
        self._rr_ratio = Decimal(str(rr_ratio))

        # EMA alphas
        self._a1 = 2.0 / (ema_fast + 1)
        self._a2 = 2.0 / (ema_mid  + 1)
        self._a3 = 2.0 / (ema_slow + 1)
        self._n_atr = atr_period

        # EMA state
        self._ema1: float | None = None
        self._ema2: float | None = None
        self._ema3: float | None = None

        # ATR (Wilder) + rolling average
        self._prev_close: float | None = None
        self._atr_w: float | None = None
        self._atr_hist: deque[float] = deque(maxlen=atr_avg_bars)

        # State machine
        self._state = _State.SCANNING
        self._armed_side: Side | None = None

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

        # EMAs
        self._ema1 = self._ema(self._ema1, close, self._a1)
        self._ema2 = self._ema(self._ema2, close, self._a2)
        self._ema3 = self._ema(self._ema3, close, self._a3)

        # ATR (Wilder)
        if self._prev_close is None:
            tr = high - low
        else:
            tr = max(high - low, abs(high - self._prev_close), abs(low - self._prev_close))
        self._prev_close = close
        self._atr_w = self._wilder(self._atr_w, tr)
        if self._atr_w is not None:
            self._atr_hist.append(self._atr_w)

        # Warmup gate
        if self._bar_count < self._warmup or self._atr_w is None:
            return None

        # Session filter
        if not (self._session_start <= bar.timestamp.value.hour < self._session_end):
            return None

        e1, e2, e3 = self._ema1, self._ema2, self._ema3
        assert e1 is not None and e2 is not None and e3 is not None

        bull_aligned = e1 > e2 > e3
        bear_aligned = e1 < e2 < e3

        atr = self._atr_w
        avg_atr = sum(self._atr_hist) / len(self._atr_hist) if self._atr_hist else atr

        if self._state is _State.SCANNING:
            if bull_aligned:
                self._state = _State.ARMED
                self._armed_side = Side.BUY
            elif bear_aligned:
                self._state = _State.ARMED
                self._armed_side = Side.SELL
            return None

        # ARMED state
        assert self._armed_side is not None

        # Check alignment still holds
        if self._armed_side is Side.BUY and not bull_aligned:
            self._state = _State.SCANNING
            self._armed_side = None
            return None
        if self._armed_side is Side.SELL and not bear_aligned:
            self._state = _State.SCANNING
            self._armed_side = None
            return None

        # ATR expansion check
        if atr < avg_atr * self._expansion_ratio:
            return None  # stay ARMED, no spike yet

        # Spike detected — emit signal, reset state
        side = self._armed_side
        self._state = _State.SCANNING
        self._armed_side = None

        # Same-side suppression
        if side == self._last_side:
            return None

        # SL/TP from ATR
        close_d = bar.close.value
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
