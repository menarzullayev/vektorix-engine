"""ExecutionService — the entry execution app layer (E4, ADR-004/007).

Turns an approved trade into a broker order with the write-ahead + idempotency
guarantees. The flow is deliberately THREE phases around the single dangerous
external call (``broker.submit``):

  Phase 1 (Unit of Work #1): reserve exposure + create the OrderIntent in
    SUBMIT_ATTEMPTED, then COMMIT — the write-ahead marker is durable BEFORE any
    order_send (OL-1'/PER-1). Idempotency is checked here: if an intent for this
    key already exists and is terminal or UNKNOWN, we DO NOT resubmit (ADR-004).

  Phase 2 (no transaction): order_check, then submit. A lost ack returns UNKNOWN —
    never assumed filled or failed.

  Phase 3 (Unit of Work #2): apply the result to the intent and settle exposure —
    FILLED commits it, REJECTED/EXPIRED releases it, UNKNOWN holds it (reconcile
    resolves later).

Everything is serialized on the Account's single-writer Unit of Work.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable

from vektorix.core.capital import (
    Account,
    AccountRepository,
    OrderIntent,
    OrderIntentRepository,
    OrderLifecycleState,
)
from vektorix.core.shared_kernel import IdempotencyKey, IdempotencyTag, Money, Quantity, Signal
from vektorix.ports.broker import (
    BrokerPort,
    OrderRequest,
    OrderType,
    SubmitResult,
)
from vektorix.ports.clock import ClockPort
from vektorix.ports.persistence import UnitOfWorkFactory

from .errors import ExecutionError


def _uuid_hex() -> str:
    return uuid.uuid4().hex


class ExecutionService:
    """Executes an approved entry with write-ahead durability + idempotency."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        broker: BrokerPort,
        clock: ClockPort,
        event_id_factory: Callable[[], str] = _uuid_hex,
    ) -> None:
        self._factory = uow_factory
        self._broker = broker
        self._clock = clock
        self._ids = event_id_factory

    def execute_entry(
        self,
        *,
        account_id: str,
        client_key: IdempotencyKey,
        signal: Signal,
        sizing: Quantity,
        idempotency_tag: IdempotencyTag,
        intended_exposure: Money,
        exposure_cap: Money,
    ) -> OrderLifecycleState:
        # ── Phase 1: write-ahead (durable BEFORE order_send) ────────────────
        with self._factory.begin(account_id) as uow:
            arepo = AccountRepository(uow, self._clock, self._ids)
            irepo = OrderIntentRepository(uow, self._clock, self._ids)
            existing = irepo.get(client_key.value)
            if existing is not None and existing.state is not OrderLifecycleState.APPROVED:
                # idempotent: an intent for this key already left APPROVED — terminal,
                # UNKNOWN, or in-flight (SUBMIT_ATTEMPTED/WORKING/PARTIALLY_FILLED).
                # NEVER resubmit the same key — that risks double-execution (ADR-004).
                return existing.state
            account = arepo.get(account_id)
            if account is None:
                raise ExecutionError(f"unknown account {account_id}")
            account.reserve_exposure(
                client_key.value, signal.strategy_instance_id, intended_exposure, exposure_cap
            )
            intent = OrderIntent.create(client_key, account.id, signal.strategy_instance_id)
            intent.mark_submit_attempted()
            arepo.save(account)
            irepo.save(intent)
            uow.commit()

        # ── Phase 2: the external call (no transaction held) ────────────────
        request = OrderRequest(
            instrument=signal.instrument,
            side=signal.side,
            order_type=OrderType.MARKET,
            volume=sizing,
            client_key=client_key,
            idempotency_tag=idempotency_tag,
        )
        check = self._broker.check_order(request)
        if check.rejected:
            assert check.reason is not None
            result = SubmitResult.rejected(check.reason, client_key=client_key)
        else:
            result = self._broker.submit(request)

        # ── Phase 3: apply result + settle exposure ─────────────────────────
        with self._factory.begin(account_id) as uow:
            arepo = AccountRepository(uow, self._clock, self._ids)
            irepo = OrderIntentRepository(uow, self._clock, self._ids)
            saved_intent = irepo.get(client_key.value)
            saved_account = arepo.get(account_id)
            if saved_intent is None or saved_account is None:
                raise ExecutionError("write-ahead state vanished — reconcile required")
            if saved_intent.state is not OrderLifecycleState.SUBMIT_ATTEMPTED:
                # A concurrent reconcile already resolved this intent between phases —
                # treat as idempotent success; the durable state is authoritative (UNK-2).
                return saved_intent.state
            saved_intent.apply_submit_result(result)
            self._settle_exposure(saved_account, saved_intent, client_key.value)
            arepo.save(saved_account)
            irepo.save(saved_intent)
            uow.commit()
            return saved_intent.state

    @staticmethod
    def _settle_exposure(account: Account, intent: OrderIntent, key: str) -> None:
        state = intent.state
        if state is OrderLifecycleState.FILLED:
            account.commit_exposure(key)
        elif state in (OrderLifecycleState.REJECTED, OrderLifecycleState.EXPIRED):
            account.release_exposure(key)
        # WORKING / PARTIALLY_FILLED / UNKNOWN → exposure stays RESERVED (held)
