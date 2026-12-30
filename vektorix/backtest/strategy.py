"""Strategy Protocol + SimpleMAStrategy (BT-1 signal generator).

SimpleMAStrategy is the ONLY signal generator needed for BT-1.  Its sole purpose
is to exercise the full pipeline (Signal → Risk → Execution → Reconciliation) under
historical replay — NOT to be profitable or accurate.

MA Crossover logic:
  * Fast SMA (default 5 periods) crossing above Slow SMA (default 20) → BUY signal.
  * Fast SMA crossing below Slow SMA → SELL (closes existing BUY, opens a SHORT is
    NOT done in this MVP — the strategy only goes flat when a reversal signal fires,
    then re-enters on the next cross).
  * No position tracking inside the strategy — the BacktestRunner handles that
    through Account state.  The strategy emits a SIGNAL; the risk/execution layer
    decides if and how to act.
"""

from __future__ import annotations

from collections import deque
from decimal import Decimal
from typing import Protocol, runtime_checkable

from vektorix.core.shared_kernel import (
    Instrument,
    Quantity,
    Side,
    Signal,
    StrategyInstanceId,
)
from vektorix.ports.market_data import Bar


@runtime_checkable
class StrategyProtocol(Protocol):
    """Minimal interface every BT-1 compatible strategy must satisfy."""

    def on_bar(self, bar: Bar) -> Signal | None:
        """Process one closed bar; return a Signal or None."""
        ...


class SimpleMAStrategy:
    """Two-SMA crossover — pure signal generator, no order management."""

    def __init__(
        self,
        instrument: Instrument,
        strategy_id: StrategyInstanceId,
        *,
        fast: int = 5,
        slow: int = 20,
        lot_size: Decimal = Decimal("0.01"),
    ) -> None:
        if fast >= slow:
            raise ValueError(f"fast ({fast}) must be < slow ({slow})")
        self._instrument = instrument
        self._strategy_id = strategy_id
        self._fast = fast
        self._slow = slow
        self._size = Quantity(lot_size)
        self._closes: deque[Decimal] = deque(maxlen=slow)
        self._last_cross: Side | None = None

    def _sma(self, period: int) -> Decimal | None:
        if len(self._closes) < period:
            return None
        window = list(self._closes)[-period:]
        return sum(window, Decimal(0)) / Decimal(period)

    def on_bar(self, bar: Bar) -> Signal | None:
        self._closes.append(bar.close.value)
        fast_ma = self._sma(self._fast)
        slow_ma = self._sma(self._slow)
        if fast_ma is None or slow_ma is None:
            return None  # warmup period

        cross: Side | None = None
        if fast_ma > slow_ma:
            cross = Side.BUY
        elif fast_ma < slow_ma:
            cross = Side.SELL

        if cross is None or cross == self._last_cross:
            return None  # no new crossover

        self._last_cross = cross
        return Signal(
            instrument=self._instrument,
            side=cross,
            strategy_instance_id=self._strategy_id,
            timestamp=bar.timestamp,
            requested_size=self._size,
        )
