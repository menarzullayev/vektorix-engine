from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from scalp.brokers.base import OrderSide, Position
from scalp.config.models import AdaptiveExitConfig
from scalp.core.events import Bar, Timeframe
from scalp.strategy.ict.structure import (
    StructurePoint,
    atr_simple,
    find_swings,
)


class ExitAction(str, Enum):
    HOLD = "hold"
    MOVE_SL_TO_BE = "move_sl_to_be"
    TRAIL_SL = "trail_sl"
    PARTIAL_CLOSE = "partial_close"
    FULL_CLOSE = "full_close"


@dataclass(frozen=True, slots=True)
class ExitDecision:
    action: ExitAction
    reason: str
    new_sl: float | None = None
    close_volume_pct: float | None = None


@dataclass(frozen=True, slots=True)
class PositionContext:
    position: Position
    tier_index: int
    origin_tf: Timeframe
    current_price: float
    entry_time: datetime
    initial_sl: float
    mfe_pct: float
    mae_pct: float


class AdaptiveExitEngine:
    def __init__(self, cfg: AdaptiveExitConfig) -> None:
        self._cfg = cfg

    def decide(
        self,
        ctx: PositionContext,
        now_utc: datetime,
        m1_bars: list[Bar],
        m5_bars: list[Bar],
    ) -> ExitDecision:
        if not self._cfg.enabled:
            return ExitDecision(ExitAction.HOLD, "adaptive_exit disabled")

        pos = ctx.position
        side_is_long = pos.side == OrderSide.BUY

        unrealized_r = self._unrealized_r(ctx)
        peak_r = max(ctx.mfe_pct, unrealized_r) if ctx.mfe_pct >= 0 else unrealized_r

        structure_trail = self._structure_trail_decision(ctx, m1_bars, m5_bars)
        ladder_decision = self._profit_lock_ladder_decision(ctx, peak_r)

        if structure_trail is not None and ladder_decision is not None:
            if self._sl_better(
                pos, structure_trail.new_sl, ladder_decision.new_sl
            ):
                return structure_trail
            return ladder_decision
        if structure_trail is not None:
            return structure_trail
        if ladder_decision is not None:
            return ladder_decision

        if peak_r >= self._cfg.trail_after_mfe_r:
            m5_atr = atr_simple(m5_bars, period=14) if m5_bars else 0.0
            if m5_atr > 0:
                trail_distance = self._cfg.trail_distance_atr_multiple * m5_atr
                new_sl = (
                    ctx.current_price - trail_distance
                    if side_is_long
                    else ctx.current_price + trail_distance
                )
                if self._sl_improved(pos, new_sl):
                    return ExitDecision(
                        action=ExitAction.TRAIL_SL,
                        reason=f"ATR trail at MFE {peak_r:.2f}R (dist={trail_distance:.2f})",
                        new_sl=new_sl,
                    )

        hold_limit = self._adaptive_hold_minutes(ctx.origin_tf)
        time_in_trade_min = (now_utc - ctx.entry_time).total_seconds() / 60
        if time_in_trade_min >= hold_limit:
            return ExitDecision(
                action=ExitAction.FULL_CLOSE,
                reason=f"hold limit {hold_limit}min reached (origin {ctx.origin_tf.value})",
            )

        return ExitDecision(ExitAction.HOLD, "no exit signal")

    def _structure_trail_decision(
        self,
        ctx: PositionContext,
        m1_bars: list[Bar],
        m5_bars: list[Bar],
    ) -> ExitDecision | None:
        pos = ctx.position
        if pos.sl is None:
            return None

        m1_swings = find_swings(m1_bars[-100:], n=2) if len(m1_bars) >= 50 else []
        m5_swings = find_swings(m5_bars[-60:], n=2) if len(m5_bars) >= 30 else []

        buffer = 0.20

        if pos.side == OrderSide.BUY:
            candidate_lows: list[float] = []
            for s in m1_swings:
                if (
                    s.kind == StructurePoint.SWING_LOW
                    and s.time > pos.time_open
                    and s.price < ctx.current_price
                    and s.price > pos.price_open - 0.01
                ):
                    candidate_lows.append(s.price)
            for s in m5_swings:
                if (
                    s.kind == StructurePoint.SWING_LOW
                    and s.time > pos.time_open
                    and s.price < ctx.current_price
                    and s.price > pos.price_open - 0.01
                ):
                    candidate_lows.append(s.price)
            if not candidate_lows:
                return None
            best_low = max(candidate_lows)
            new_sl = best_low - buffer
            if not self._sl_improved(pos, new_sl):
                return None
            return ExitDecision(
                action=ExitAction.TRAIL_SL,
                reason=f"structure trail @ swing_low {best_low:.2f} (SL={new_sl:.2f})",
                new_sl=new_sl,
            )
        else:
            candidate_highs: list[float] = []
            for s in m1_swings:
                if (
                    s.kind == StructurePoint.SWING_HIGH
                    and s.time > pos.time_open
                    and s.price > ctx.current_price
                    and s.price < pos.price_open + 0.01
                ):
                    candidate_highs.append(s.price)
            for s in m5_swings:
                if (
                    s.kind == StructurePoint.SWING_HIGH
                    and s.time > pos.time_open
                    and s.price > ctx.current_price
                    and s.price < pos.price_open + 0.01
                ):
                    candidate_highs.append(s.price)
            if not candidate_highs:
                return None
            best_high = min(candidate_highs)
            new_sl = best_high + buffer
            if not self._sl_improved(pos, new_sl):
                return None
            return ExitDecision(
                action=ExitAction.TRAIL_SL,
                reason=f"structure trail @ swing_high {best_high:.2f} (SL={new_sl:.2f})",
                new_sl=new_sl,
            )

    def _sl_better(
        self, pos: Position, sl_a: float | None, sl_b: float | None
    ) -> bool:
        if sl_a is None:
            return False
        if sl_b is None:
            return True
        if pos.side == OrderSide.BUY:
            return sl_a > sl_b
        return sl_a < sl_b

    def _profit_lock_ladder_decision(
        self, ctx: PositionContext, peak_r: float
    ) -> ExitDecision | None:
        pos = ctx.position
        if pos.sl is None:
            return None
        if pos.side == OrderSide.BUY:
            risk_distance = pos.price_open - ctx.initial_sl
        else:
            risk_distance = ctx.initial_sl - pos.price_open
        if risk_distance <= 0:
            return None

        applicable_lock: float | None = None
        applicable_threshold: float | None = None
        for level in sorted(self._cfg.profit_lock_ladder, key=lambda lv: lv.mfe_r):
            if peak_r >= level.mfe_r:
                applicable_lock = level.lock_r
                applicable_threshold = level.mfe_r

        if applicable_lock is None or applicable_threshold is None:
            return None

        if pos.side == OrderSide.BUY:
            target_sl = pos.price_open + applicable_lock * risk_distance
        else:
            target_sl = pos.price_open - applicable_lock * risk_distance

        if not self._sl_improved(pos, target_sl):
            return None

        return ExitDecision(
            action=ExitAction.TRAIL_SL,
            reason=(
                f"profit-lock ladder: MFE {peak_r:.2f}R >= {applicable_threshold}R "
                f"-> SL @ +{applicable_lock}R"
            ),
            new_sl=target_sl,
        )

    def _unrealized_r(self, ctx: PositionContext) -> float:
        pos = ctx.position
        if pos.sl is None:
            return 0.0
        if pos.side == OrderSide.BUY:
            risk = pos.price_open - pos.sl
            return (ctx.current_price - pos.price_open) / risk if risk > 0 else 0.0
        risk = pos.sl - pos.price_open
        return (pos.price_open - ctx.current_price) / risk if risk > 0 else 0.0

    def _sl_at_or_better_than_be(self, pos: Position) -> bool:
        if pos.sl is None:
            return False
        if pos.side == OrderSide.BUY:
            return pos.sl >= pos.price_open
        return pos.sl <= pos.price_open

    def _compute_be_sl(self, pos: Position) -> float:
        offset = 0.01
        if pos.side == OrderSide.BUY:
            return pos.price_open + offset
        return pos.price_open - offset

    def _sl_improved(self, pos: Position, new_sl: float) -> bool:
        if pos.sl is None:
            return True
        if pos.side == OrderSide.BUY:
            return new_sl > pos.sl
        return new_sl < pos.sl

    def _adaptive_hold_minutes(self, origin_tf: Timeframe) -> int:
        mapping = self._cfg.hold_minutes_by_tf
        return mapping.get(origin_tf.value, 30)
