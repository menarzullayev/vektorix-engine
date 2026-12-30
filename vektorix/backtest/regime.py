"""Regime classifiers and filters for BT-7 Phase C.

ADXCalculator: Wilder-smoothed 14-period ADX.
RegimeFilter: wraps any StrategyProtocol, suppresses signals in non-trending regime.
"""

from __future__ import annotations

from vektorix.ports.market_data import Bar


class ADXCalculator:
    """Wilder-smoothed ADX (J. Welles Wilder, 1978).

    Returns None until the warmup window is filled.
    """

    def __init__(self, period: int = 14) -> None:
        self._n = period
        self._prev_high: float | None = None
        self._prev_low:  float | None = None
        self._prev_close: float | None = None
        self._atr_w:  float | None = None
        self._dm_plus_w:  float | None = None
        self._dm_minus_w: float | None = None
        self._adx_w: float | None = None
        self._bar_count = 0

    def _w(self, prev: float | None, val: float) -> float:
        n = self._n
        return val if prev is None else prev * (n - 1) / n + val / n

    def update(self, bar: Bar) -> float | None:
        self._bar_count += 1
        high  = float(bar.high.value)
        low   = float(bar.low.value)
        close = float(bar.close.value)

        if self._prev_close is None:
            self._prev_high  = high
            self._prev_low   = low
            self._prev_close = close
            return None

        # True Range
        tr = max(
            high - low,
            abs(high - self._prev_close),
            abs(low  - self._prev_close),
        )

        # Directional movement
        up   = high - self._prev_high
        down = self._prev_low - low
        dm_plus  = max(up,   0.0) if up   > down else 0.0
        dm_minus = max(down, 0.0) if down > up   else 0.0

        # Wilder smoothing
        self._atr_w      = self._w(self._atr_w,      tr)
        self._dm_plus_w  = self._w(self._dm_plus_w,  dm_plus)
        self._dm_minus_w = self._w(self._dm_minus_w, dm_minus)

        self._prev_high  = high
        self._prev_low   = low
        self._prev_close = close

        if self._atr_w == 0:
            return None

        di_plus  = 100.0 * self._dm_plus_w  / self._atr_w
        di_minus = 100.0 * self._dm_minus_w / self._atr_w
        denom = di_plus + di_minus
        dx = abs(di_plus - di_minus) / denom * 100.0 if denom != 0 else 0.0

        self._adx_w = self._w(self._adx_w, dx)

        # Need at least 2×period bars for ADX to stabilise
        if self._bar_count < 2 * self._n:
            return None

        return self._adx_w


class RegimeFilter:
    """StrategyProtocol wrapper that suppresses signals when ADX < threshold.

    The inner strategy is always called on every bar so its internal state
    (EMA, ATR, warmup) evolves correctly — only the signal output is gated.
    """

    def __init__(
        self,
        strategy,
        adx_period: int = 14,
        adx_threshold: float = 25.0,
    ) -> None:
        self._strategy  = strategy
        self._adx       = ADXCalculator(adx_period)
        self._threshold = adx_threshold

    def on_bar(self, bar: Bar):
        adx_val  = self._adx.update(bar)
        signal   = self._strategy.on_bar(bar)
        if signal is None:
            return None
        if adx_val is None or adx_val < self._threshold:
            return None  # suppress: regime not trending
        return signal
