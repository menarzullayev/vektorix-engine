"""ReconciliationService — broker↔local reconciliation (E1 Story 2, RC-1..7).

The integration point of the Broker Truth Boundary. It is the place broker truth
lands, so it does ALL of:

* **Phantom-closure prevention (RC-1, two gates).** If ``list_positions`` /
  ``get_account`` is UNREACHABLE it returns immediately and touches nothing (None ≠
  flat, I-010/I-011). A local position absent from the reachable read is closed
  ONLY if the broker's deal history has a close deal for it (gate 2); absent without
  a close deal → ANOMALY, position retained (never silently closed).
* **Arms the risk circuits (ADR-006/E3).** It applies broker capital (equity →
  peak ratchet) and recomputes the drawdown circuit, so the protective state is
  live, not dead. It re-checks committed exposure against the cap (EM-7/RP-8 →
  OVER_CAP reduce-only).
* **Resolves OrderIntents (Case E / ADR-007).** UNKNOWN/SUBMIT_ATTEMPTED/WORKING
  intents are matched against broker truth by client_key: found once → FILLED, N
  times → FILLED_DEDUPED, never → EXPIRED; exposure settled accordingly. A
  duplicate that lands AFTER the first ack (intent already FILLED) is still caught
  over broker truth → FILLED_DEDUPED + anomaly.

Everything runs in ONE atomic Unit of Work (RC-7).
"""

from __future__ import annotations

import enum
import uuid
from collections.abc import Callable

from vektorix.core.capital import (
    AccountRepository,
    DiscoveredTickets,
    LocalPosition,
    OrderIntentRepository,
    OrderLifecycleState,
)
from vektorix.core.risk import RiskParameters
from vektorix.core.shared_kernel import (
    ConnectionState,
    DomainEvent,
    DomainEventType,
    EventId,
    StrategyInstanceId,
)
from vektorix.ports.broker import BrokerPort, BrokerPosition
from vektorix.ports.clock import ClockPort
from vektorix.ports.persistence import UnitOfWork, UnitOfWorkFactory

from .errors import ExecutionError


class ReconcileOutcome(enum.Enum):
    CONSISTENT = "CONSISTENT"
    UNREACHABLE = "UNREACHABLE"  # broker unreachable — nothing touched (anti-phantom)
    ANOMALY = "ANOMALY"  # unresolvable mismatch — stays HALTED, human alerted


def _uuid_hex() -> str:
    return uuid.uuid4().hex


class ReconciliationService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        broker: BrokerPort,
        clock: ClockPort,
        risk_params: RiskParameters,
        event_id_factory: Callable[[], str] = _uuid_hex,
        owned_magics: frozenset[int] | None = None,
    ) -> None:
        self._factory = uow_factory
        self._broker = broker
        self._clock = clock
        self._params = risk_params
        self._ids = event_id_factory
        # Ownership filter (F-B): None = VektoriX owns the whole account (Account
        # single-writer assumption). A set = ONLY positions stamped with these magics
        # are ours — required when a co-running EA shares the account (live: the demo
        # had MrCasino_v7_EA on XAUUSD). Without this, the EA's positions would be
        # adopted into our Account projection and a comment collision could mis-resolve
        # an intent. Filtered BEFORE projection/by_key so it covers every downstream use.
        self._owned_magics = owned_magics

    def reconcile(self, account_id: str) -> ReconcileOutcome:
        # Reliability gate (RC-1 gate 1): both reads must be reachable, else abort.
        acct_state = self._broker.get_account()
        positions_read = self._broker.list_positions()
        if positions_read.is_unreachable or acct_state is None:
            return ReconcileOutcome.UNREACHABLE
        broker_positions = list(positions_read.items())
        if self._owned_magics is not None:  # exclude co-running EAs' positions (F-B)
            broker_positions = [bp for bp in broker_positions if bp.magic in self._owned_magics]
        broker_pids = {str(bp.position_id) for bp in broker_positions}

        with self._factory.begin(account_id) as uow:  # RC-7: one atomic session
            arepo = AccountRepository(uow, self._clock, self._ids)
            irepo = OrderIntentRepository(uow, self._clock, self._ids)
            account = arepo.get(account_id)
            if account is None:
                raise ExecutionError(f"unknown account {account_id}")
            intents = irepo.list_unresolved(account_id)
            key_to_strategy = {i.key.value: i.strategy_instance_id for i in intents}
            anomalies: list[str] = []

            # Case-B gate 2 (RC-1): confirm each absent local position via deal history.
            confirmed_closed: set[str] = set()
            for local in account.positions:
                pid = str(local.position_id)
                if pid in broker_pids:
                    continue
                deals = self._broker.get_deals_by_ticket(position_id=local.position_id)
                if deals.is_unreachable:
                    return ReconcileOutcome.UNREACHABLE  # cannot confirm → touch nothing
                if any(d.is_close for d in deals.items()):  # broker-confirmed close (RC-1)
                    confirmed_closed.add(pid)
                else:
                    anomalies.append(f"position {pid} absent without a close deal")

            # Project broker truth (Case A/B/C/D); closes only confirmed, frees exposure.
            account.reconcile_positions(
                [self._to_local(bp, key_to_strategy) for bp in broker_positions],
                frozenset(confirmed_closed),
            )

            by_key: dict[str, list[BrokerPosition]] = {}
            for bp in broker_positions:
                if bp.client_key is not None:
                    by_key.setdefault(bp.client_key.value, []).append(bp)

            # Case E: resolve still-unresolved intents against broker truth.
            for intent in intents:
                if intent.state not in (
                    OrderLifecycleState.UNKNOWN,
                    OrderLifecycleState.SUBMIT_ATTEMPTED,
                    OrderLifecycleState.WORKING,
                ):
                    continue  # terminal / PARTIALLY_FILLED → not force-resolved here (EXP-2)
                if intent.state is not OrderLifecycleState.UNKNOWN:
                    intent.mark_unknown_for_recovery()
                key = intent.key.value
                matched = by_key.get(key, [])
                if len(matched) == 0:
                    intent.resolve_expired()
                    account.release_exposure(key)
                elif len(matched) == 1:
                    intent.resolve_filled(position_id=matched[0].position_id)
                    account.commit_exposure(key)
                else:
                    intent.resolve_duplicate(self._tickets(matched))
                    account.commit_exposure(key)
                    anomalies.append(f"duplicate fill on {key}")
                irepo.save(intent)

            # Post-ack duplicate: a key with N>1 broker positions whose intent is FILLED.
            for key, matched in by_key.items():
                if len(matched) <= 1:
                    continue
                already = irepo.get(key)
                if already is not None and already.state is OrderLifecycleState.FILLED:
                    already.resolve_duplicate(self._tickets(matched))
                    irepo.save(already)
                    anomalies.append(f"post-ack duplicate fill on {key}")

            if anomalies:
                # Unresolved mismatch — stay HALTED (do NOT reach CONNECTED) and do
                # NOT ratchet protective state off a snapshot we don't fully trust.
                self._audit_anomaly(uow, account_id, anomalies)
            else:
                # Consistent: reach CONNECTED, then arm protective state from fresh
                # broker truth (peak ratchets only once CONNECTED — ADR-006 rule 3).
                if account.connection_state is ConnectionState.RECONCILING:
                    account.mark_reconciled()
                account.apply_broker_account(acct_state)
                account.refresh_drawdown_circuit(self._params.drawdown_limit)
                account.recheck_committed_against_cap(self._params.total_exposure_cap)
            arepo.save(account)
            uow.commit()
            return ReconcileOutcome.ANOMALY if anomalies else ReconcileOutcome.CONSISTENT

    @staticmethod
    def _tickets(positions: list[BrokerPosition]) -> DiscoveredTickets:
        return DiscoveredTickets(tuple(str(bp.position_id) for bp in positions))

    def _audit_anomaly(self, uow: UnitOfWork, account_id: str, reasons: list[str]) -> None:
        uow.events.add(
            DomainEvent(
                EventId(self._ids()),
                DomainEventType.RECONCILIATION_ANOMALY,
                self._clock.now(),
                {"account_id": account_id, "reasons": ", ".join(reasons)},
            )
        )

    @staticmethod
    def _to_local(
        bp: BrokerPosition, key_to_strategy: dict[str, StrategyInstanceId]
    ) -> LocalPosition:
        strategy = key_to_strategy.get(bp.client_key.value) if bp.client_key is not None else None
        return LocalPosition(
            position_id=bp.position_id,
            symbol=bp.instrument.symbol,
            side=bp.side,
            volume=bp.volume,
            entry_price=bp.entry_price,
            strategy_instance_id=strategy,
            client_key=bp.client_key,
        )
