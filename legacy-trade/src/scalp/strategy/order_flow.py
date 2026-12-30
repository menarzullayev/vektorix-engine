from __future__ import annotations

from dataclasses import dataclass

from scalp.core.events import Bar


@dataclass(frozen=True, slots=True)
class OrderFlowSnapshot:
    cumulative_delta: float
    bull_pressure_pct: float
    bear_pressure_pct: float
    aggression_score: float
    direction: str
    samples: int


def estimate_order_flow(bars: list[Bar], lookback: int = 20) -> OrderFlowSnapshot | None:
    if len(bars) < 3:
        return None
    recent = bars[-lookback:] if len(bars) >= lookback else bars
    total_volume = 0.0
    bull_volume = 0.0
    bear_volume = 0.0
    cumulative_delta = 0.0
    aggression = 0.0

    for b in recent:
        rng = b.high - b.low
        if rng <= 0:
            continue
        body = b.close - b.open
        body_pct = body / rng
        vol = float(max(1, b.tick_volume))
        if body > 0:
            bull_share = 0.5 + body_pct / 2.0
            bull_share = max(0.0, min(1.0, bull_share))
            bull_volume += vol * bull_share
            bear_volume += vol * (1 - bull_share)
            cumulative_delta += vol * body_pct
        elif body < 0:
            bear_share = 0.5 + abs(body_pct) / 2.0
            bear_share = max(0.0, min(1.0, bear_share))
            bear_volume += vol * bear_share
            bull_volume += vol * (1 - bear_share)
            cumulative_delta += vol * body_pct
        else:
            bull_volume += vol * 0.5
            bear_volume += vol * 0.5
        total_volume += vol
        aggression += abs(body_pct) * vol

    if total_volume == 0:
        return None
    bull_pct = bull_volume / total_volume
    bear_pct = bear_volume / total_volume
    aggression_score = aggression / total_volume
    direction = "bull" if bull_pct > 0.55 else ("bear" if bear_pct > 0.55 else "neutral")
    return OrderFlowSnapshot(
        cumulative_delta=cumulative_delta,
        bull_pressure_pct=bull_pct,
        bear_pressure_pct=bear_pct,
        aggression_score=aggression_score,
        direction=direction,
        samples=len(recent),
    )


def flow_aligned_with_direction(
    flow: OrderFlowSnapshot, target_direction: str, min_pressure: float = 0.55
) -> bool:
    if target_direction == "long":
        return flow.bull_pressure_pct >= min_pressure
    return flow.bear_pressure_pct >= min_pressure
