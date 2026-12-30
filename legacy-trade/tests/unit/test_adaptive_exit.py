from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from scalp.brokers.base import OrderSide, Position
from scalp.config.models import AdaptiveExitConfig
from scalp.core.events import Bar, Timeframe
from scalp.execution.adaptive_exit import (
    AdaptiveExitEngine,
    ExitAction,
    PositionContext,
)
from scalp.strategy.ict.htf_liquidity import HTFLevel, HTFLevelKind
from scalp.strategy.ict.killzones import KillzoneStatus
from scalp.strategy.order_flow import OrderFlowSnapshot


def _bar(t: datetime, o: float, h: float, lo: float, c: float, vol: int = 100) -> Bar:
    return Bar(time=t, open=o, high=h, low=lo, close=c, tick_volume=vol)


def _position(side: OrderSide, entry: float, sl: float, tp: float) -> Position:
    return Position(
        ticket=1,
        symbol="XAUUSDm",
        side=side,
        volume=1.0,
        price_open=entry,
        sl=sl,
        tp=tp,
        profit=0.0,
        swap=0.0,
        commission=0.0,
        magic=1150,
        comment="test",
        time_open=datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc),
    )


def _ctx(
    pos: Position,
    current_price: float,
    mfe: float = 0.0,
    origin_tf: Timeframe = Timeframe.M5,
) -> PositionContext:
    return PositionContext(
        position=pos,
        tier_index=0,
        origin_tf=origin_tf,
        current_price=current_price,
        entry_time=pos.time_open,
        initial_sl=pos.sl or 0.0,
        mfe_pct=mfe,
        mae_pct=0.0,
    )


def _kz(in_any: bool = True) -> KillzoneStatus:
    return KillzoneStatus(
        in_any=in_any,
        in_primary=in_any,
        in_overlap_highest=False,
        in_silver_bullet=False,
        active_zone_name="london_open" if in_any else None,
    )


def test_hold_when_no_signal() -> None:
    engine = AdaptiveExitEngine(AdaptiveExitConfig())
    pos = _position(OrderSide.BUY, 2450, 2447, 2455)
    decision = engine.decide(
        ctx=_ctx(pos, 2450.5),
        now_utc=pos.time_open + timedelta(minutes=1),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.HOLD


def test_be_move_when_mfe_threshold_hit() -> None:
    engine = AdaptiveExitEngine(AdaptiveExitConfig(be_move_at_r_multiple=0.5))
    pos = _position(OrderSide.BUY, 2450, 2447, 2460)
    decision = engine.decide(
        ctx=_ctx(pos, 2452.0, mfe=0.8),
        now_utc=pos.time_open + timedelta(minutes=3),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action in (ExitAction.MOVE_SL_TO_BE, ExitAction.TRAIL_SL)
    assert decision.new_sl is not None
    assert decision.new_sl >= pos.price_open


def test_trail_after_mfe_1r() -> None:
    cfg = AdaptiveExitConfig(
        be_move_at_r_multiple=0.5, trail_after_mfe_r=1.0, trail_distance_atr_multiple=1.0
    )
    engine = AdaptiveExitEngine(cfg)
    pos = _position(OrderSide.BUY, 2450, 2450.1, 2470)
    t0 = pos.time_open
    m5_bars = [_bar(t0 + timedelta(minutes=i), 2450, 2452, 2449, 2451) for i in range(20)]
    decision = engine.decide(
        ctx=_ctx(pos, 2456.0, mfe=2.0),
        now_utc=t0 + timedelta(minutes=10),
        m1_bars=[],
        m5_bars=m5_bars,
    )
    assert decision.action in (ExitAction.TRAIL_SL, ExitAction.MOVE_SL_TO_BE)


def test_adaptive_hold_limit_m5() -> None:
    cfg = AdaptiveExitConfig(hold_minutes_by_tf={"M1": 5, "M5": 15, "M15": 60})
    engine = AdaptiveExitEngine(cfg)
    pos = _position(OrderSide.BUY, 2450, 2447, 2455)
    decision = engine.decide(
        ctx=_ctx(pos, 2450.5, origin_tf=Timeframe.M5),
        now_utc=pos.time_open + timedelta(minutes=20),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.FULL_CLOSE
    assert "hold limit" in decision.reason


def test_adaptive_hold_limit_m1_shorter() -> None:
    cfg = AdaptiveExitConfig(hold_minutes_by_tf={"M1": 5, "M5": 15, "M15": 60})
    engine = AdaptiveExitEngine(cfg)
    pos = _position(OrderSide.BUY, 2450, 2447, 2455)
    decision = engine.decide(
        ctx=_ctx(pos, 2450.5, origin_tf=Timeframe.M1),
        now_utc=pos.time_open + timedelta(minutes=8),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.FULL_CLOSE


def test_disabled_returns_hold() -> None:
    cfg = AdaptiveExitConfig(enabled=False)
    engine = AdaptiveExitEngine(cfg)
    pos = _position(OrderSide.BUY, 2450, 2447, 2455)
    decision = engine.decide(
        ctx=_ctx(pos, 2450.5),
        now_utc=pos.time_open + timedelta(hours=10),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.HOLD
