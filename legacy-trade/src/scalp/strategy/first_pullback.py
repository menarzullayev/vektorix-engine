from __future__ import annotations

from dataclasses import dataclass

from scalp.core.events import Bar
from scalp.strategy.ict.structure import atr_simple
from scalp.strategy.signal import SignalDirection


@dataclass(frozen=True, slots=True)
class PullbackCheck:
    has_displacement: bool
    is_pullback_now: bool
    confirmed: bool
    displacement_index: int
    displacement_body: float
    reason: str


def check_first_pullback(
    direction: SignalDirection,
    m1_bars: list[Bar],
    lookback: int = 8,
    displacement_atr_multiple: float = 1.2,
    pullback_max_atr_multiple: float = 0.7,
) -> PullbackCheck:
    if len(m1_bars) < lookback + 2:
        return PullbackCheck(False, False, False, -1, 0.0, "insufficient_m1_bars")

    recent = m1_bars[-(lookback + 1) :]
    atr = atr_simple(recent, period=lookback)
    if atr <= 0:
        return PullbackCheck(False, False, False, -1, 0.0, "atr_zero")

    displacement_min = displacement_atr_multiple * atr
    pullback_max = pullback_max_atr_multiple * atr

    displacement_idx = -1
    displacement_body = 0.0
    for i in range(len(recent) - 2, -1, -1):
        b = recent[i]
        body = abs(b.close - b.open)
        if body < displacement_min:
            continue
        if direction == SignalDirection.LONG and b.close > b.open:
            displacement_idx = i
            displacement_body = body
            break
        if direction == SignalDirection.SHORT and b.close < b.open:
            displacement_idx = i
            displacement_body = body
            break

    if displacement_idx == -1:
        return PullbackCheck(False, False, False, -1, 0.0, "no_displacement_in_window")

    current = recent[-1]
    current_body = abs(current.close - current.open)
    is_pullback_now = current_body <= pullback_max
    if not is_pullback_now:
        if direction == SignalDirection.LONG and current.close < current.open:
            is_pullback_now = True
        elif direction == SignalDirection.SHORT and current.close > current.open:
            is_pullback_now = True

    confirmed = displacement_idx != -1 and is_pullback_now

    return PullbackCheck(
        has_displacement=displacement_idx != -1,
        is_pullback_now=is_pullback_now,
        confirmed=confirmed,
        displacement_index=displacement_idx,
        displacement_body=displacement_body,
        reason="confirmed" if confirmed else "no_pullback_yet",
    )
