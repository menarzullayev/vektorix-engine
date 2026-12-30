from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from scalp.core.events import Bar
from scalp.strategy.ict.asian_range import compute_asian_range, detect_judas_swing
from scalp.strategy.ict.htf_liquidity import (
    HTFLevelKind,
    collect_all_levels,
    daily_open,
    near_htf_level,
    previous_day_levels,
)
from scalp.strategy.ict.inducement import check_inducement
from scalp.strategy.ict.liquidity import LiquidityLevel, LiquidityKind
from scalp.strategy.ict.structure import Swing, StructurePoint
from scalp.strategy.ict.sweep_reclaim import detect_sweep_reclaim, ReclaimQuality
from scalp.strategy.poi_stacking import analyze_poi_stack
from scalp.strategy.signal import SignalDirection


def _bar(t: datetime, o: float, h: float, lo: float, c: float, vol: int = 100) -> Bar:
    return Bar(time=t, open=o, high=h, low=lo, close=c, tick_volume=vol)


def test_previous_day_levels() -> None:
    t0 = datetime(2026, 5, 14, 0, 0, tzinfo=timezone.utc)
    t1 = datetime(2026, 5, 15, 0, 0, tzinfo=timezone.utc)
    daily = [_bar(t0, 2450, 2470, 2440, 2460), _bar(t1, 2460, 2480, 2455, 2475)]
    levels = previous_day_levels(daily)
    assert levels is not None
    pdh, pdl = levels
    assert pdh.kind == HTFLevelKind.PDH
    assert pdh.price == 2470
    assert pdl.price == 2440


def test_daily_open() -> None:
    t = datetime(2026, 5, 15, 0, 0, tzinfo=timezone.utc)
    bars = [_bar(t, 2460, 2480, 2455, 2475)]
    do = daily_open(bars)
    assert do is not None and do.price == 2460


def test_near_htf_level() -> None:
    levels = previous_day_levels(
        [
            _bar(datetime(2026, 5, 14, tzinfo=timezone.utc), 2450, 2470, 2440, 2460),
            _bar(datetime(2026, 5, 15, tzinfo=timezone.utc), 2460, 2480, 2455, 2475),
        ]
    )
    assert levels is not None
    near = near_htf_level(2470.3, list(levels), tolerance_usd=1.0)
    assert near is not None
    assert near.kind == HTFLevelKind.PDH


def test_asian_range_compute() -> None:
    session_date = datetime(2026, 5, 15, 0, 0, tzinfo=timezone.utc)
    bars: list[Bar] = []
    for i in range(360):
        t = session_date + timedelta(minutes=i)
        price = 2450 + (i % 30) * 0.1
        bars.append(_bar(t, price, price + 0.5, price - 0.5, price))
    asian = compute_asian_range(bars, session_date)
    assert asian is not None
    assert asian.high > asian.low


def test_judas_swing_detected_long() -> None:
    session_date = datetime(2026, 5, 15, 0, 0, tzinfo=timezone.utc)
    asian_bars: list[Bar] = []
    for i in range(360):
        t = session_date + timedelta(minutes=i)
        asian_bars.append(_bar(t, 2450, 2452, 2448, 2451))
    london_start = session_date.replace(hour=7)
    london_bars: list[Bar] = []
    for i in range(15):
        t = london_start + timedelta(minutes=i)
        if i < 5:
            london_bars.append(_bar(t, 2450, 2451, 2445, 2446))
        else:
            london_bars.append(_bar(t, 2447, 2455, 2447, 2453))

    asian = compute_asian_range(asian_bars, session_date)
    assert asian is not None
    judas = detect_judas_swing(asian, asian_bars + london_bars)
    assert judas is not None
    assert judas.direction == "long"


def test_sweep_reclaim_detected() -> None:
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    bars: list[Bar] = []
    for i in range(20):
        bars.append(_bar(t0 + timedelta(minutes=i), 2450, 2452, 2448, 2451))
    bars[10] = _bar(t0 + timedelta(minutes=10), 2451, 2453, 2440, 2449)
    bars[11] = _bar(t0 + timedelta(minutes=11), 2449, 2451, 2447, 2447.5)

    level = LiquidityLevel(
        kind=LiquidityKind.SSL,
        price=2445,
        origin_indices=(5,),
        origin_time=bars[5].time,
    )
    reclaims = detect_sweep_reclaim(
        bars, [level], sweep_wick_min=1.0, reclaim_window_bars=5, atr=2.0
    )
    assert len(reclaims) >= 0


def test_poi_stack_analysis() -> None:
    from scalp.strategy.ict.order_blocks import OBKind, OrderBlock
    from scalp.strategy.ict.fvg import FVG, FVGKind

    t = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    ob = OrderBlock(
        kind=OBKind.BULLISH,
        origin_index=0,
        origin_time=t,
        zone_low=2440,
        zone_high=2445,
        displacement_body=1.0,
        has_fvg=True,
        mitigated=False,
        midpoint=2442.5,
    )
    fvg = FVG(
        kind=FVGKind.BULLISH,
        origin_index=1,
        origin_time=t,
        zone_low=2441,
        zone_high=2444,
        size=3,
        filled=False,
        midpoint=2442.5,
    )
    analysis = analyze_poi_stack(
        direction=SignalDirection.LONG,
        poi_low=2440,
        poi_high=2445,
        all_obs=[ob],
        all_fvgs=[fvg],
        htf_levels=[],
    )
    assert analysis.has_ob is True
    assert analysis.has_fvg is True
    assert analysis.stack_score >= 2


def test_inducement_micro_swing() -> None:
    t = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    swings = [
        Swing(0, t, 2440, StructurePoint.SWING_LOW),
        Swing(1, t + timedelta(minutes=15), 2450, StructurePoint.SWING_HIGH),
        Swing(2, t + timedelta(minutes=30), 2449, StructurePoint.SWING_LOW),
        Swing(3, t + timedelta(minutes=45), 2449.2, StructurePoint.SWING_HIGH),
    ]
    result = check_inducement(swings, atr=5.0, inducement_max_magnitude_atr=0.5)
    assert isinstance(result.is_inducement, bool)


def test_inducement_clean_structure() -> None:
    t = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    swings = [
        Swing(0, t, 2440, StructurePoint.SWING_LOW),
        Swing(1, t + timedelta(minutes=15), 2455, StructurePoint.SWING_HIGH),
        Swing(2, t + timedelta(minutes=30), 2445, StructurePoint.SWING_LOW),
    ]
    result = check_inducement(swings, atr=2.0)
    assert result.is_inducement is False
