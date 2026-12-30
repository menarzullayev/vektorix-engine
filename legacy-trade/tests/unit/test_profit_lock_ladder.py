from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from scalp.brokers.base import OrderSide, Position
from scalp.config.models import AdaptiveExitConfig, ProfitLockLevel
from scalp.core.events import Timeframe
from scalp.execution.adaptive_exit import (
    AdaptiveExitEngine,
    ExitAction,
    PositionContext,
)
from scalp.strategy.ict.killzones import KillzoneStatus


def _pos(side: OrderSide, entry: float, sl: float, tp: float) -> Position:
    return Position(
        ticket=1,
        symbol="XAUUSD",
        side=side,
        volume=1.0,
        price_open=entry,
        sl=sl,
        tp=tp,
        profit=0.0,
        swap=0.0,
        commission=0.0,
        magic=1150,
        comment="",
        time_open=datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc),
    )


def _ctx(pos: Position, current_price: float, mfe: float) -> PositionContext:
    return PositionContext(
        position=pos,
        tier_index=0,
        origin_tf=Timeframe.M5,
        current_price=current_price,
        entry_time=pos.time_open,
        initial_sl=pos.sl or 0.0,
        mfe_pct=mfe,
        mae_pct=0.0,
    )


def _kz_active() -> KillzoneStatus:
    return KillzoneStatus(
        in_any=True,
        in_primary=True,
        in_overlap_highest=False,
        in_silver_bullet=False,
        active_zone_name="london_open",
    )


@pytest.fixture
def cfg() -> AdaptiveExitConfig:
    return AdaptiveExitConfig(
        profit_lock_ladder=[
            ProfitLockLevel(mfe_r=0.5, lock_r=0.0),
            ProfitLockLevel(mfe_r=1.0, lock_r=0.3),
            ProfitLockLevel(mfe_r=1.5, lock_r=0.7),
            ProfitLockLevel(mfe_r=2.0, lock_r=1.2),
        ],
        trail_after_mfe_r=2.5,
    )


def test_ladder_level_0_5R_long_moves_to_BE(cfg: AdaptiveExitConfig) -> None:
    engine = AdaptiveExitEngine(cfg)
    pos = _pos(OrderSide.BUY, entry=2450, sl=2445, tp=2460)
    decision = engine.decide(
        ctx=_ctx(pos, current_price=2452.5, mfe=0.5),
        now_utc=pos.time_open + timedelta(minutes=2),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.TRAIL_SL
    assert decision.new_sl == pytest.approx(2450.0, abs=0.01)


def test_ladder_level_1R_long_locks_0_3R(cfg: AdaptiveExitConfig) -> None:
    engine = AdaptiveExitEngine(cfg)
    pos = _pos(OrderSide.BUY, entry=2450, sl=2445, tp=2460)
    decision = engine.decide(
        ctx=_ctx(pos, current_price=2455.0, mfe=1.0),
        now_utc=pos.time_open + timedelta(minutes=2),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.TRAIL_SL
    assert decision.new_sl == pytest.approx(2451.5, abs=0.01)


def test_ladder_level_2R_long_locks_1_2R(cfg: AdaptiveExitConfig) -> None:
    engine = AdaptiveExitEngine(cfg)
    pos = _pos(OrderSide.BUY, entry=2450, sl=2445, tp=2460)
    decision = engine.decide(
        ctx=_ctx(pos, current_price=2460.0, mfe=2.0),
        now_utc=pos.time_open + timedelta(minutes=2),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.TRAIL_SL
    assert decision.new_sl == pytest.approx(2456.0, abs=0.01)


def test_ladder_short_position_locks_correctly(cfg: AdaptiveExitConfig) -> None:
    engine = AdaptiveExitEngine(cfg)
    pos = _pos(OrderSide.SELL, entry=2450, sl=2455, tp=2440)
    decision = engine.decide(
        ctx=_ctx(pos, current_price=2447.5, mfe=0.5),
        now_utc=pos.time_open + timedelta(minutes=2),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.TRAIL_SL
    assert decision.new_sl == pytest.approx(2450.0, abs=0.01)


def test_ladder_no_decision_below_first_threshold(cfg: AdaptiveExitConfig) -> None:
    engine = AdaptiveExitEngine(cfg)
    pos = _pos(OrderSide.BUY, entry=2450, sl=2445, tp=2460)
    decision = engine.decide(
        ctx=_ctx(pos, current_price=2451.0, mfe=0.2),
        now_utc=pos.time_open + timedelta(minutes=2),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.HOLD


def test_ladder_does_not_regress_sl(cfg: AdaptiveExitConfig) -> None:
    engine = AdaptiveExitEngine(cfg)
    pos = _pos(OrderSide.BUY, entry=2450, sl=2451.5, tp=2460)
    decision = engine.decide(
        ctx=_ctx(pos, current_price=2452.5, mfe=0.5),
        now_utc=pos.time_open + timedelta(minutes=2),
        m1_bars=[],
        m5_bars=[],
    )
    assert decision.action == ExitAction.HOLD
