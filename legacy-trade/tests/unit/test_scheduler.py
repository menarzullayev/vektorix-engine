from __future__ import annotations

from datetime import datetime, timezone

from scalp.core.clock import Clock
from scalp.core.events import Timeframe
from scalp.core.scheduler import BarCloseScheduler, PeriodicScheduler


def test_bar_close_scheduler_first_call_no_close() -> None:
    sched = BarCloseScheduler(Clock(), [Timeframe.M1, Timeframe.M5])
    now = datetime(2026, 5, 15, 12, 0, 30, tzinfo=timezone.utc)
    assert sched.newly_closed(now) == []


def test_bar_close_scheduler_detects_new_bar() -> None:
    sched = BarCloseScheduler(Clock(), [Timeframe.M1, Timeframe.M5])
    t0 = datetime(2026, 5, 15, 12, 0, 30, tzinfo=timezone.utc)
    sched.newly_closed(t0)
    t1 = datetime(2026, 5, 15, 12, 1, 5, tzinfo=timezone.utc)
    closed = sched.newly_closed(t1)
    assert Timeframe.M1 in closed
    assert Timeframe.M5 not in closed


def test_bar_close_scheduler_detects_m5() -> None:
    sched = BarCloseScheduler(Clock(), [Timeframe.M5])
    t0 = datetime(2026, 5, 15, 12, 2, 0, tzinfo=timezone.utc)
    sched.newly_closed(t0)
    t1 = datetime(2026, 5, 15, 12, 5, 30, tzinfo=timezone.utc)
    closed = sched.newly_closed(t1)
    assert closed == [Timeframe.M5]


def test_periodic_scheduler() -> None:
    sched = PeriodicScheduler(Clock())
    sched.add("heartbeat", interval_seconds=10.0)
    now = datetime(2026, 5, 15, 12, 0, 0, tzinfo=timezone.utc)
    assert sched.due(now) == []
    later = datetime(2026, 5, 15, 12, 0, 15, tzinfo=timezone.utc)
    assert sched.due(later) == ["heartbeat"]
    immediately_after = datetime(2026, 5, 15, 12, 0, 16, tzinfo=timezone.utc)
    assert sched.due(immediately_after) == []
