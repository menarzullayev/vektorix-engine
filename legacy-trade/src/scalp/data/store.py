from __future__ import annotations

from collections import deque
from collections.abc import Iterable

from scalp.config.models import StoreCapacityConfig
from scalp.core.events import ALL_TIMEFRAMES, Bar, Timeframe


class _RingBuffer:
    __slots__ = ("_buf",)

    def __init__(self, capacity: int) -> None:
        self._buf: deque[Bar] = deque(maxlen=capacity)

    def append(self, bar: Bar) -> None:
        self._buf.append(bar)

    def extend(self, bars: Iterable[Bar]) -> None:
        self._buf.extend(bars)

    def replace(self, bars: Iterable[Bar]) -> None:
        self._buf.clear()
        self._buf.extend(bars)

    def get(self, n: int | None = None) -> list[Bar]:
        if n is None:
            return list(self._buf)
        if n <= 0:
            return []
        return list(self._buf)[-n:]

    def last(self) -> Bar | None:
        return self._buf[-1] if self._buf else None

    def size(self) -> int:
        return len(self._buf)

    def capacity(self) -> int:
        return self._buf.maxlen or 0


class MultiTimeframeStore:
    def __init__(self, capacity: StoreCapacityConfig) -> None:
        self._buffers: dict[Timeframe, _RingBuffer] = {
            tf: _RingBuffer(getattr(capacity, tf.value)) for tf in ALL_TIMEFRAMES
        }

    def append(self, tf: Timeframe, bar: Bar) -> None:
        self._buffers[tf].append(bar)

    def replace(self, tf: Timeframe, bars: Iterable[Bar]) -> None:
        self._buffers[tf].replace(bars)

    def get(self, tf: Timeframe, n: int | None = None) -> list[Bar]:
        return self._buffers[tf].get(n)

    def last(self, tf: Timeframe) -> Bar | None:
        return self._buffers[tf].last()

    def size(self, tf: Timeframe) -> int:
        return self._buffers[tf].size()

    def is_warm(self, tf: Timeframe, min_bars: int) -> bool:
        return self._buffers[tf].size() >= min_bars

    def all_warm(self, min_bars: dict[Timeframe, int] | int) -> bool:
        if isinstance(min_bars, int):
            return all(self.is_warm(tf, min_bars) for tf in self._buffers)
        return all(self.is_warm(tf, n) for tf, n in min_bars.items())
