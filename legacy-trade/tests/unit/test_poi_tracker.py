from __future__ import annotations

from datetime import datetime, timedelta, timezone

from scalp.core.events import Timeframe
from scalp.strategy.ict.fvg import FVG, FVGKind
from scalp.strategy.ict.order_blocks import OBKind, OrderBlock
from scalp.strategy.poi_tracker import POIKind, POITracker
from scalp.strategy.signal import SignalDirection


def _ob(idx: int, kind: OBKind, zlow: float, zhigh: float, mitigated: bool = False) -> OrderBlock:
    return OrderBlock(
        kind=kind,
        origin_index=idx,
        origin_time=datetime(2026, 5, 15, 10 + idx, 0, tzinfo=timezone.utc),
        zone_low=zlow,
        zone_high=zhigh,
        displacement_body=1.0,
        has_fvg=True,
        mitigated=mitigated,
        midpoint=(zlow + zhigh) / 2,
    )


def _fvg(idx: int, kind: FVGKind, zlow: float, zhigh: float, filled: bool = False) -> FVG:
    return FVG(
        kind=kind,
        origin_index=idx,
        origin_time=datetime(2026, 5, 15, 10 + idx, 0, tzinfo=timezone.utc),
        zone_low=zlow,
        zone_high=zhigh,
        size=zhigh - zlow,
        filled=filled,
        midpoint=(zlow + zhigh) / 2,
    )


def test_tracker_adds_obs() -> None:
    tracker = POITracker()
    tracker.refresh_from_obs(
        [_ob(0, OBKind.BULLISH, 2440, 2445), _ob(1, OBKind.BEARISH, 2460, 2465)],
        Timeframe.M15,
        2450.0,
    )
    stats = tracker.stats()
    assert stats["total"] == 2
    assert stats["active_long"] == 1
    assert stats["active_short"] == 1


def test_tracker_marks_mitigated_on_refresh() -> None:
    tracker = POITracker()
    ob = _ob(0, OBKind.BULLISH, 2440, 2445, mitigated=False)
    tracker.refresh_from_obs([ob], Timeframe.M15, 2450.0)
    assert tracker.stats()["active"] == 1
    ob_mitigated = _ob(0, OBKind.BULLISH, 2440, 2445, mitigated=True)
    tracker.refresh_from_obs([ob_mitigated], Timeframe.M15, 2450.0)
    assert tracker.stats()["mitigated"] == 1
    assert tracker.stats()["active"] == 0


def test_check_taps_returns_only_in_zone() -> None:
    tracker = POITracker()
    tracker.refresh_from_obs(
        [
            _ob(0, OBKind.BULLISH, 2440, 2445),
            _ob(1, OBKind.BULLISH, 2430, 2435),
            _ob(2, OBKind.BEARISH, 2470, 2475),
        ],
        Timeframe.M15,
        2442.0,
    )
    now = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    taps = tracker.check_taps(current_price=2442.0, now_utc=now)
    assert len(taps) == 1
    assert taps[0].zone_low == 2440


def test_per_poi_cooldown() -> None:
    tracker = POITracker(per_poi_cooldown_minutes=30)
    tracker.refresh_from_obs(
        [_ob(0, OBKind.BULLISH, 2440, 2445)], Timeframe.M15, 2442.0
    )
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    taps = tracker.check_taps(2442.0, t0)
    assert len(taps) == 1
    tracker.mark_fired(taps[0].poi_id, t0)
    t1 = t0 + timedelta(minutes=10)
    assert tracker.check_taps(2442.0, t1) == []
    t2 = t0 + timedelta(minutes=31)
    assert len(tracker.check_taps(2442.0, t2)) == 1


def test_active_filtered_by_direction() -> None:
    tracker = POITracker()
    tracker.refresh_from_obs(
        [
            _ob(0, OBKind.BULLISH, 2440, 2445),
            _ob(1, OBKind.BEARISH, 2470, 2475),
        ],
        Timeframe.M15,
        2450.0,
    )
    longs = tracker.active_pois(SignalDirection.LONG)
    shorts = tracker.active_pois(SignalDirection.SHORT)
    assert len(longs) == 1
    assert len(shorts) == 1


def test_fvg_added_as_poi() -> None:
    tracker = POITracker()
    tracker.refresh_from_fvgs(
        [_fvg(5, FVGKind.BULLISH, 2438, 2441)], Timeframe.M15
    )
    assert tracker.stats()["active"] == 1
    actives = tracker.active_pois(SignalDirection.LONG)
    assert actives[0].kind == POIKind.FVG


def test_check_taps_filters_mitigated() -> None:
    tracker = POITracker()
    tracker.refresh_from_obs(
        [_ob(0, OBKind.BULLISH, 2440, 2445, mitigated=True)],
        Timeframe.M15,
        2442.0,
    )
    now = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    assert tracker.check_taps(2442.0, now) == []
