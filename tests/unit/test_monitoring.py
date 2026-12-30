"""Unit tests for the P6 Monitoring supporting context."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from vektorix.core.shared_kernel import (
    DomainEvent,
    DomainEventType,
    Duration,
    EventId,
    Timestamp,
)
from vektorix.monitoring import (
    Alert,
    AlertEngine,
    Liveness,
    Readiness,
    Severity,
    StatusProjection,
)

T0 = Timestamp(datetime(2026, 6, 20, 12, 0, tzinfo=UTC))


def _event(et: DomainEventType, payload: dict[str, object], at: Timestamp = T0) -> DomainEvent:
    return DomainEvent(event_id=EventId("e"), event_type=et, occurred_at=at, payload=payload)


def _at(seconds: int) -> Timestamp:
    return Timestamp(T0.value + timedelta(seconds=seconds))


# ── projection ───────────────────────────────────────────────────────────────
def test_projection_tracks_connection_and_circuits() -> None:
    p = StatusProjection()
    p.apply(_event(DomainEventType.CONNECTION_RESTORED, {"account_id": "a", "to": "CONNECTED"}))
    p.apply(_event(DomainEventType.DRAWDOWN_CIRCUIT_OPENED, {"account_id": "a"}))
    view = p.account_status("a")
    assert view is not None
    assert view.connection_state == "CONNECTED"
    assert view.drawdown_circuit_open is True


# ── MT-8: silent circuit is decomposed, never hidden ─────────────────────────
def test_halt_decomposition_names_the_cause() -> None:
    p = StatusProjection()
    p.apply(_event(DomainEventType.CONNECTION_RESTORED, {"account_id": "a", "to": "CONNECTED"}))
    p.apply(_event(DomainEventType.DRAWDOWN_CIRCUIT_OPENED, {"account_id": "a"}))
    halt = p.halt_decomposition("a", now=_at(1), stale_after=Duration.from_milliseconds(60000))
    assert halt.is_trading_blocked is True
    assert any("drawdown" in r.lower() for r in halt.reasons)


def test_stale_status_blocks_by_default() -> None:
    p = StatusProjection()
    p.apply(_event(DomainEventType.CONNECTION_RESTORED, {"account_id": "a", "to": "CONNECTED"}))
    halt = p.halt_decomposition("a", now=_at(3600), stale_after=Duration.from_milliseconds(1000))
    assert halt.is_stale is True
    assert halt.is_trading_blocked is True  # UNVERIFIED → blocked (MT-1)


# ── alert engine (AL-7) ──────────────────────────────────────────────────────
def test_noncritical_dedup_within_window() -> None:
    eng = AlertEngine(Duration.from_milliseconds(10_000))
    a1 = Alert("k", Severity.WARNING, "x", T0)
    a2 = Alert("k", Severity.WARNING, "x", _at(5))
    assert eng.emit(a1) is True
    assert eng.emit(a2) is False  # duplicate within window → suppressed


def test_critical_is_never_suppressed() -> None:
    eng = AlertEngine(Duration.from_milliseconds(10_000))
    c1 = Alert("k", Severity.CRITICAL, "x", T0)
    c2 = Alert("k", Severity.CRITICAL, "x", _at(1))
    assert eng.emit(c1) is True
    assert eng.emit(c2) is True  # AL-7: critical always passes


# ── liveness vs readiness (MT-10 / BD-F7) ────────────────────────────────────
def test_liveness_dead_mans_switch() -> None:
    live = Liveness()
    assert live.is_alive(T0, Duration.from_milliseconds(5000)) is False  # no beat yet
    live.beat(T0)
    assert live.is_alive(_at(2), Duration.from_milliseconds(5000)) is True
    assert live.is_alive(_at(10), Duration.from_milliseconds(5000)) is False  # stale


def test_health_is_not_trading_ready() -> None:
    # process alive but RECONCILING → NOT trading-ready (BD-F7)
    assert Readiness(True, "RECONCILING", False).is_trading_ready is False
    assert Readiness(True, "CONNECTED", True).is_trading_ready is False  # circuit open
    assert Readiness(True, "CONNECTED", False).is_trading_ready is True
