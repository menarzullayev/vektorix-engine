"""Status projection — the read model Monitoring builds from Domain Events (E5).

Monitoring is a SUPPORTING context: projection-only, NO write path back into the
Core (ADR-001). It subscribes to the event stream (the transactional outbox) and
maintains a read model of each Account's connection + circuit state and each
strategy's lifecycle state. Two E5 laws are central:

* **MT-1/MT-9 (never hide uncertainty)** — every row is freshness-stamped; a row
  older than the staleness window is reported UNVERIFIED, and an UNVERIFIED status
  blocks-by-default (it is never silently shown as "fine").
* **MT-8 (no silent circuit)** — ``halt_decomposition`` reports WHY trading is
  blocked, broken down by cause (connection / drawdown circuit / daily-loss
  circuit / stale), so a tripped circuit can never hide behind a bare "halted".
"""

from __future__ import annotations

from dataclasses import dataclass, field

from vektorix.core.shared_kernel import DomainEvent, DomainEventType, Duration, Timestamp


@dataclass
class AccountStatusView:
    account_id: str
    connection_state: str = "DISCONNECTED"
    drawdown_circuit_open: bool = False
    daily_loss_circuit_open: bool = False
    last_updated: Timestamp | None = None


@dataclass(frozen=True, slots=True)
class HaltStatus:
    """The decomposed-by-cause view of why trading is (not) allowed (MT-8)."""

    account_id: str
    reasons: tuple[str, ...]
    is_trading_blocked: bool
    is_stale: bool


@dataclass
class StatusProjection:
    """An in-memory read model updated by ``apply(event)``."""

    _accounts: dict[str, AccountStatusView] = field(default_factory=dict)
    _strategies: dict[str, str] = field(default_factory=dict)

    def _account(self, account_id: str) -> AccountStatusView:
        return self._accounts.setdefault(account_id, AccountStatusView(account_id))

    def apply(self, event: DomainEvent) -> None:
        et = event.event_type
        payload = event.payload
        if et in _CONNECTION_EVENTS:
            acc = self._account(str(payload.get("account_id", "")))
            to = payload.get("to")
            if isinstance(to, str):
                acc.connection_state = to
            acc.last_updated = event.occurred_at
        elif et is DomainEventType.DRAWDOWN_CIRCUIT_OPENED:
            acc = self._account(str(payload.get("account_id", "")))
            acc.drawdown_circuit_open = True
            acc.last_updated = event.occurred_at
        elif et is DomainEventType.DRAWDOWN_CIRCUIT_CLOSED:
            acc = self._account(str(payload.get("account_id", "")))
            acc.drawdown_circuit_open = False
            acc.last_updated = event.occurred_at
        elif et is DomainEventType.DAILY_LOSS_CIRCUIT_OPENED:
            acc = self._account(str(payload.get("account_id", "")))
            acc.daily_loss_circuit_open = True
            acc.last_updated = event.occurred_at
        elif et is DomainEventType.DAILY_LOSS_CIRCUIT_CLOSED:
            acc = self._account(str(payload.get("account_id", "")))
            acc.daily_loss_circuit_open = False
            acc.last_updated = event.occurred_at
        elif et is DomainEventType.STRATEGY_STATE_CHANGED:
            sid = payload.get("strategy_instance_id")
            to = payload.get("to")
            if isinstance(sid, str) and isinstance(to, str):
                self._strategies[sid] = to

    def account_status(self, account_id: str) -> AccountStatusView | None:
        return self._accounts.get(account_id)

    def strategy_state(self, strategy_instance_id: str) -> str | None:
        return self._strategies.get(strategy_instance_id)

    def halt_decomposition(
        self, account_id: str, now: Timestamp, stale_after: Duration
    ) -> HaltStatus:
        """Why is trading blocked? Decomposed by cause (MT-8); UNVERIFIED blocks."""
        acc = self._accounts.get(account_id)
        if acc is None or acc.last_updated is None:
            return HaltStatus(account_id, ("status unknown (no data)",), True, True)
        reasons: list[str] = []
        is_stale = (now.value - acc.last_updated.value) > stale_after.value
        if is_stale:
            reasons.append("status UNVERIFIED (stale) — blocking by default (MT-1)")
        if acc.connection_state != "CONNECTED":
            reasons.append(f"connection: {acc.connection_state}")
        if acc.drawdown_circuit_open:
            reasons.append("drawdown circuit OPEN (ADR-006)")
        if acc.daily_loss_circuit_open:
            reasons.append("daily-loss circuit OPEN")
        return HaltStatus(account_id, tuple(reasons), bool(reasons), is_stale)


_CONNECTION_EVENTS = frozenset(
    {
        DomainEventType.CONNECTION_LOST,
        DomainEventType.CONNECTION_RESTORED,
        DomainEventType.CONNECTION_DEGRADED,
    }
)
