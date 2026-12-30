"""TradingSystem — the composition root + risk-gated application service (P10).

Wires the persistence, broker, clock and notification ADAPTERS to the Core
services. The SAME object graph drives backtest, paper and live — only the broker
adapter differs (SimBroker vs MT5), which is the A-006 "backtest = live" property
(AC-4). It also hosts the end-to-end entry flow Signal → Risk → OrderIntent →
Broker, with the Risk gate strictly BEFORE execution (AC-2): no signal can reach
the broker without a RiskPolicy approval, and the decision is audited.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from vektorix.core.capital import AccountRepository
from vektorix.core.execution import (
    AdminGate,
    CommandType,
    ControlCommand,
    ExecutionService,
    HumanOverrideService,
    OverrideOutcome,
    ReconcileOutcome,
    ReconciliationService,
)
from vektorix.core.risk import RiskDecision, RiskInputs, RiskParameters, RiskPolicy
from vektorix.core.shared_kernel import (
    DomainEvent,
    DomainEventType,
    EventId,
    IdempotencyKey,
    IdempotencyTag,
    Money,
    Quantity,
    Signal,
)
from vektorix.ports.broker import BrokerPort
from vektorix.ports.clock import ClockPort
from vektorix.ports.persistence import UnitOfWork, UnitOfWorkFactory


def _uuid_hex() -> str:
    return uuid.uuid4().hex


class TradingSystem:
    """The wired application: risk-gated entry, reconciliation, and human control."""

    def __init__(
        self,
        *,
        uow_factory: UnitOfWorkFactory,
        broker: BrokerPort,
        clock: ClockPort,
        risk_params: RiskParameters,
        admin_gate: AdminGate,
        event_id_factory: Callable[[], str] = _uuid_hex,
    ) -> None:
        self._factory = uow_factory
        self._broker = broker
        self._clock = clock
        self._params = risk_params
        self._ids = event_id_factory
        self._risk = RiskPolicy()
        self._execution = ExecutionService(uow_factory, broker, clock, event_id_factory)
        self._reconciliation = ReconciliationService(
            uow_factory, broker, clock, risk_params, event_id_factory
        )
        self._override = HumanOverrideService(uow_factory, clock, admin_gate, event_id_factory)

    # ── Signal → Risk → Execution (AC-2 / AC-6) ─────────────────────────────
    def submit_signal(
        self,
        *,
        account_id: str,
        signal: Signal,
        requested_size: Quantity,
        intended_exposure: Money,
        client_key: IdempotencyKey,
        idempotency_tag: IdempotencyTag,
        realized_loss_today: Money | None = None,
    ) -> RiskDecision:
        """Evaluate risk and, ONLY if approved, execute. Returns the RiskDecision.

        The decision (approve/reject/halt) is always audited; execution happens
        strictly after an approval (capital-preservation-first, AC-2).
        """
        loss = realized_loss_today or Money.zero(intended_exposure.currency)
        # Refresh durable risk circuits + mint the trading snapshot (CONNECTED only).
        with self._factory.begin(account_id) as uow:
            arepo = AccountRepository(uow, self._clock, self._ids)
            account = arepo.get(account_id)
            if account is None:
                raise ValueError(f"unknown account {account_id}")
            account.refresh_drawdown_circuit(self._params.drawdown_limit)
            account.refresh_daily_loss_circuit(self._params.daily_loss_limit, loss)
            snapshot = account.trading_snapshot(self._clock.now())
            arepo.save(account)
            self._audit(
                uow,
                DomainEventType.SIGNAL_GENERATED,
                {"strategy": str(signal.strategy_instance_id)},
            )
            uow.commit()

        decision = self._risk.evaluate(
            signal,
            snapshot,
            self._params,
            RiskInputs(requested_size, intended_exposure, loss),
        )
        self._audit_decision(account_id, decision)
        if not decision.is_approved:
            return decision  # AC-2: NOT executed

        assert decision.sizing is not None
        self._execution.execute_entry(
            account_id=account_id,
            client_key=client_key,
            signal=signal,
            sizing=decision.sizing,
            idempotency_tag=idempotency_tag,
            intended_exposure=intended_exposure,
            exposure_cap=self._params.total_exposure_cap,
        )
        return decision

    # ── reconciliation (AC-7) ───────────────────────────────────────────────
    def reconcile(self, account_id: str) -> ReconcileOutcome:
        return self._reconciliation.reconcile(account_id)

    # ── human control (AC-5) ────────────────────────────────────────────────
    def human_command(
        self, *, account_id: str, command: CommandType, sender_id: str, nonce: str
    ) -> OverrideOutcome:
        return self._override.execute(ControlCommand(command, sender_id, nonce, account_id))

    # ── audit helpers (AC-6) ────────────────────────────────────────────────
    def _audit(
        self, uow: UnitOfWork, event_type: DomainEventType, payload: dict[str, object]
    ) -> None:
        uow.events.add(DomainEvent(EventId(self._ids()), event_type, self._clock.now(), payload))

    def _audit_decision(self, account_id: str, decision: RiskDecision) -> None:
        event_type = {
            "APPROVED": DomainEventType.RISK_APPROVED,
            "CONDITIONAL": DomainEventType.RISK_CONDITIONAL,
            "REJECTED": DomainEventType.RISK_REJECTED,
            "HALTED": DomainEventType.RISK_HALTED,
        }[decision.outcome.value]
        with self._factory.begin(account_id) as uow:
            self._audit(
                uow, event_type, {"account_id": account_id, "reason": decision.reason or ""}
            )
            uow.commit()
