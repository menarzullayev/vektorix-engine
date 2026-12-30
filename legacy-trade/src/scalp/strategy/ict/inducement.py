from __future__ import annotations

from dataclasses import dataclass

from scalp.strategy.ict.structure import StructurePoint, Swing


@dataclass(frozen=True, slots=True)
class InducementCheck:
    is_inducement: bool
    reason: str
    micro_swing_magnitude: float


def check_inducement(
    swings: list[Swing],
    atr: float,
    inducement_max_magnitude_atr: float = 0.5,
    lookback_swings: int = 5,
) -> InducementCheck:
    if len(swings) < 3:
        return InducementCheck(False, "insufficient swings", 0.0)

    recent = swings[-lookback_swings:]
    if len(recent) < 3:
        return InducementCheck(False, "insufficient recent swings", 0.0)

    last = recent[-1]
    prev = recent[-2]
    magnitude = abs(last.price - prev.price)

    if atr <= 0:
        return InducementCheck(False, "no ATR", magnitude)

    threshold = inducement_max_magnitude_atr * atr
    if magnitude < threshold:
        next_to_last = recent[-3] if len(recent) >= 3 else None
        if next_to_last is None:
            return InducementCheck(False, "no anchor", magnitude)

        if last.kind == StructurePoint.SWING_HIGH and prev.kind == StructurePoint.SWING_LOW:
            anchor_high_exceeded = any(
                s.kind == StructurePoint.SWING_HIGH and s.price > last.price
                for s in recent[:-1]
            )
            if not anchor_high_exceeded:
                return InducementCheck(
                    True,
                    f"micro swing high (${magnitude:.2f} < {threshold:.2f}) — likely inducement",
                    magnitude,
                )

        if last.kind == StructurePoint.SWING_LOW and prev.kind == StructurePoint.SWING_HIGH:
            anchor_low_undercut = any(
                s.kind == StructurePoint.SWING_LOW and s.price < last.price
                for s in recent[:-1]
            )
            if not anchor_low_undercut:
                return InducementCheck(
                    True,
                    f"micro swing low (${magnitude:.2f} < {threshold:.2f}) — likely inducement",
                    magnitude,
                )

    return InducementCheck(False, "structure clean", magnitude)
