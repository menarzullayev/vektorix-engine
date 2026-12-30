"""BarReplayEngine — deterministic bar-by-bar historical replay (BT-1).

On each bar:
1. Advance MockClock to bar.timestamp (keeping all Core time sources in sync).
2. Invoke the registered ``on_bar`` callback (strategy + runner logic).

Pause/resume: the engine exposes an iterator interface — callers can advance one
bar at a time, inspect state, then continue.  ``run()`` is the full-replay
convenience wrapper.

IMPORTANT: the engine ONLY drives time and dispatches bars.  Execution, risk,
and reconciliation remain in their own services — no shortcuts.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence

from vektorix.ports.market_data import Bar

from .clock import MockClock


class BarReplayEngine:
    """Replays a fixed bar sequence through MockClock, calling ``on_bar`` per step."""

    def __init__(self, clock: MockClock, bars: Sequence[Bar]) -> None:
        if not bars:
            raise ValueError("BarReplayEngine requires at least one bar")
        self._clock = clock
        self._bars = list(bars)
        self._index = 0

    @property
    def total(self) -> int:
        return len(self._bars)

    @property
    def position(self) -> int:
        return self._index

    @property
    def done(self) -> bool:
        return self._index >= len(self._bars)

    def step(self) -> Bar | None:
        """Advance one bar: update clock + return the bar (or None if done)."""
        if self.done:
            return None
        bar = self._bars[self._index]
        self._clock.advance(bar.timestamp)
        self._index += 1
        return bar

    def __iter__(self) -> Iterator[Bar]:
        while not self.done:
            bar = self.step()
            if bar is not None:
                yield bar

    def run(self, on_bar: Callable[[Bar], None]) -> None:
        """Full replay: advance clock + call ``on_bar`` for every bar."""
        for bar in self:
            on_bar(bar)
