"""Account — Aggregate Root (= a Broker Account).

The Account is broker-truth *projection* plus durable local-authoritative state:
capital scalars (balance/equity/margin) reconciled from the broker, the
ConnectionState trust machine (E1), and the exposure ledger (E3). It enforces the
Capital invariants:

* **I-008/I-013** — a new exposure reservation is refused if it would exceed the
  per-Account cap (atomic, single-writer).
* **I-009** — margin-floor check for new exposure.
* **I-010/I-011/CS-1** — broker truth is only trusted when CONNECTED; you cannot
  reach CONNECTED without passing through RECONCILING (anti-phantom-closure).
* **I-015** — bound to exactly one provider (immutable).
* **I-017** — a trading snapshot is minted only while CONNECTED.

State changes record audit events (CS-4); the repository materializes and
co-commits them to the outbox. This is state-based: the Account is restored from
its current-state snapshot, never replayed from events.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal

from vektorix.core.shared_kernel import (
    AccountId,
    AccountSnapshot,
    ConnectionState,
    Currency,
    DomainEventType,
    Money,
    PendingEvent,
    ProviderId,
    StrategyInstanceId,
    TenantId,
    Timestamp,
)
from vektorix.ports.broker import AccountState

from . import connection as conn
from .errors import ConnectionNotReady, InvalidConnectionTransition
from .exposure import ExposureLedger
from .positions import LocalPosition


class Account:
    """Aggregate Root: one broker account's capital + connection + exposure state."""

    __aggregate_root__ = True

    def __init__(
        self,
        *,
        account_id: AccountId,
        tenant_id: TenantId,
        provider: ProviderId,
        currency: Currency,
        balance: Money,
        equity: Money,
        margin: Money,
        connection_state: ConnectionState,
        exposure: ExposureLedger,
        margin_level: Decimal | None = None,
        peak_equity: Money | None = None,
        drawdown_circuit_open: bool = False,
        daily_loss_circuit_open: bool = False,
        positions: dict[str, LocalPosition] | None = None,
        manual_halt: bool = False,
        command_nonces: set[str] | None = None,
        exposure_over_cap: bool = False,
        version: int = 0,
    ) -> None:
        self._id = account_id
        self._tenant_id = tenant_id
        self._provider = provider  # I-015: exactly one provider, immutable
        self._currency = currency
        self._balance = balance
        self._equity = equity
        self._margin = margin
        self._margin_level = margin_level
        self._connection_state = connection_state
        self._exposure = exposure
        # ADR-006 Class-2 durable HWM: monotone, restart = max(persisted, equity).
        base_peak = equity if peak_equity is None else peak_equity
        self._peak_equity = base_peak if base_peak >= equity else equity
        self._drawdown_circuit_open = drawdown_circuit_open
        self._daily_loss_circuit_open = daily_loss_circuit_open
        self._positions: dict[str, LocalPosition] = positions if positions is not None else {}
        self._manual_halt = manual_halt
        # Command Ledger (TC-6): processed override nonces — durable replay guard.
        self._command_nonces: set[str] = command_nonces if command_nonces is not None else set()
        self._exposure_over_cap = exposure_over_cap
        self._version = version
        self._pending: list[PendingEvent] = []

    # ── construction ────────────────────────────────────────────────────────
    @classmethod
    def open(
        cls,
        account_id: AccountId,
        tenant_id: TenantId,
        provider: ProviderId,
        currency: Currency,
    ) -> Account:
        """A fresh Account starts DISCONNECTED (must reconnect+reconcile to trade)."""
        zero = Money.zero(currency)
        return cls(
            account_id=account_id,
            tenant_id=tenant_id,
            provider=provider,
            currency=currency,
            balance=zero,
            equity=zero,
            margin=zero,
            connection_state=ConnectionState.DISCONNECTED,
            exposure=ExposureLedger(currency=currency),
        )

    # ── identity / read accessors ───────────────────────────────────────────
    @property
    def id(self) -> AccountId:
        return self._id

    @property
    def version(self) -> int:
        return self._version

    @property
    def connection_state(self) -> ConnectionState:
        return self._connection_state

    @property
    def exposure(self) -> ExposureLedger:
        return self._exposure

    @property
    def balance(self) -> Money:
        return self._balance

    @property
    def equity(self) -> Money:
        return self._equity

    # ── connection state machine (E1) ───────────────────────────────────────
    def transition_to(self, target: ConnectionState) -> None:
        """Apply an E1 ConnectionState transition; forbidden ones raise (CS-1)."""
        if target is self._connection_state:
            return
        if not conn.can_transition(self._connection_state, target):
            raise InvalidConnectionTransition(
                f"{self._connection_state.value} → {target.value} is not allowed "
                "(you cannot reach CONNECTED without RECONCILING — anti-phantom-closure)"
            )
        frm = self._connection_state
        self._connection_state = target
        event_type = conn.transition_event(frm, target)
        if event_type is not None:
            self._record(
                event_type,
                {"account_id": str(self._id), "from": frm.value, "to": target.value},
            )

    def begin_reconnect(self) -> None:
        self.transition_to(ConnectionState.RECONNECTING)

    def transport_restored(self) -> None:
        self.transition_to(ConnectionState.RECONCILING)

    def mark_reconciled(self) -> None:
        """RECONCILING → CONNECTED — only legal once the projection is verified."""
        self.transition_to(ConnectionState.CONNECTED)

    def degrade(self) -> None:
        self.transition_to(ConnectionState.DEGRADED)

    def recover_from_degraded(self) -> None:
        self.transition_to(ConnectionState.CONNECTED)

    def give_up_reconnect(self) -> None:
        self.transition_to(ConnectionState.DISCONNECTED)

    @property
    def is_trading_halted(self) -> bool:
        return conn.is_trading_halted(self._connection_state)

    @property
    def can_open_new_entry(self) -> bool:
        # A human kill-switch (HALT) blocks new entries on top of the connection gate.
        return conn.is_new_entry_allowed(self._connection_state) and not self._manual_halt

    @property
    def is_manually_halted(self) -> bool:
        return self._manual_halt

    # ── human override (E5 HO-1..7) ─────────────────────────────────────────
    def halt_by_human(self, reason: str) -> None:
        """Manual kill-switch: blocks NEW entries. Does NOT touch broker truth or
        open positions (HO-1) — flattening is a separate explicit command."""
        if self._manual_halt:
            return
        self._manual_halt = True
        self._record(
            DomainEventType.KILL_SWITCH_TOGGLED,
            {"account_id": str(self._id), "halted": True, "reason": reason},
        )

    def resume_by_human(self) -> None:
        """Clears ONLY the manual kill-switch. Risk circuits are NOT cleared here
        (a tripped drawdown/daily-loss circuit needs its own reset, HO-7)."""
        if not self._manual_halt:
            return
        self._manual_halt = False
        self._record(
            DomainEventType.KILL_SWITCH_TOGGLED,
            {"account_id": str(self._id), "halted": False},
        )

    def register_command_nonce(self, nonce: str) -> bool:
        """Record a single-use override nonce. Returns False if it is a replay (TC-6)."""
        if nonce in self._command_nonces:
            return False
        self._command_nonces.add(nonce)
        return True

    # ── capital projection (broker truth) ───────────────────────────────────
    def apply_broker_account(self, state: AccountState) -> None:
        """Record reconciled broker capital scalars (broker = source of truth)."""
        if state.currency != self._currency:
            raise ValueError(
                f"broker account currency {state.currency} != account {self._currency}"
            )
        self._balance = state.balance
        self._equity = state.equity
        self._margin = state.margin
        self._margin_level = state.margin_level
        # ADR-006 source gate: only ratchet the HWM from CONNECTED + reconciled
        # equity (a stale/degraded read must NOT ratchet the peak, rule 3).
        if self._connection_state is ConnectionState.CONNECTED and state.equity > self._peak_equity:
            self._peak_equity = state.equity

    @property
    def peak_equity(self) -> Money:
        return self._peak_equity

    @property
    def drawdown_circuit_open(self) -> bool:
        return self._drawdown_circuit_open

    @property
    def daily_loss_circuit_open(self) -> bool:
        return self._daily_loss_circuit_open

    def drawdown_ratio(self) -> Decimal:
        """Current drawdown as a fraction of the durable peak (0 if no peak)."""
        if self._peak_equity.amount <= 0:
            return Decimal(0)
        return (self._peak_equity.amount - self._equity.amount) / self._peak_equity.amount

    def refresh_drawdown_circuit(self, limit: Decimal) -> None:
        """ADR-006: open the drawdown circuit when drawdown ≥ limit. LATCHING —
        once open it stays open until a human reset (capital-preservation, DL-006).
        Emits the transition event ONLY on the open edge (MT-8, not per-signal)."""
        if not self._drawdown_circuit_open and self.drawdown_ratio() >= limit:
            self._drawdown_circuit_open = True
            self._record(
                DomainEventType.DRAWDOWN_CIRCUIT_OPENED,
                {
                    "account_id": str(self._id),
                    "drawdown": str(self.drawdown_ratio()),
                    "limit": str(limit),
                },
            )

    def reset_drawdown_circuit(self) -> None:
        """Human-override reset of the latched drawdown circuit (P9)."""
        if self._drawdown_circuit_open:
            self._drawdown_circuit_open = False
            self._record(DomainEventType.DRAWDOWN_CIRCUIT_CLOSED, {"account_id": str(self._id)})

    def refresh_daily_loss_circuit(self, limit: Money, realized_loss_today: Money) -> None:
        """Open the daily-loss circuit when realized loss ≥ limit (DL). LATCHING:
        once open it stays open until an explicit day-boundary/human reset — it must
        NOT auto-close just because a caller passes a smaller (or zero) loss, which
        would silently re-arm the circuit (the same class as the drawdown bug)."""
        if not self._daily_loss_circuit_open and realized_loss_today >= limit:
            self._daily_loss_circuit_open = True
            self._record(
                DomainEventType.DAILY_LOSS_CIRCUIT_OPENED,
                {"account_id": str(self._id), "loss": str(realized_loss_today.amount)},
            )

    def reset_daily_loss_circuit(self) -> None:
        """Day-boundary / human reset of the latched daily-loss circuit."""
        if self._daily_loss_circuit_open:
            self._daily_loss_circuit_open = False
            self._record(DomainEventType.DAILY_LOSS_CIRCUIT_CLOSED, {"account_id": str(self._id)})

    def is_margin_above_floor(self, floor: Decimal) -> bool:
        """I-009: margin level must stay at/above the floor for new exposure."""
        if self._margin_level is None:
            return True  # no positions ⇒ no margin constraint
        return self._margin_level >= floor

    # ── exposure ledger (I-008/I-012/I-013) ─────────────────────────────────
    def reserve_exposure(
        self,
        key: str,
        strategy_instance_id: StrategyInstanceId,
        amount: Money,
        cap: Money,
    ) -> None:
        """Atomically reserve exposure for a new order (CONNECTED only, CS-2)."""
        if not self.can_open_new_entry:
            raise ConnectionNotReady(
                f"cannot open new exposure while {self._connection_state.value} (CS-2)"
            )
        self._exposure = self._exposure.reserve(key, strategy_instance_id, amount, cap)

    def commit_exposure(self, key: str) -> None:
        self._exposure = self._exposure.commit(key)

    def release_exposure(self, key: str) -> None:
        self._exposure = self._exposure.release(key)

    # ── position projection / reconciliation (I-010/I-011, E1 Story 2) ──────
    @property
    def positions(self) -> Sequence[LocalPosition]:
        return list(self._positions.values())

    def reconcile_positions(
        self,
        broker_truth: Sequence[LocalPosition],
        confirmed_closed_ids: frozenset[str] = frozenset(),
    ) -> None:
        """Reconcile the local projection to broker truth (Case A/B/C/D, RC-1).

        MUST only be called with a RELIABLE (reachable) snapshot. A local position
        is closed ONLY if it is in ``confirmed_closed_ids`` — i.e. the broker's deal
        history has a close deal for it (RC-1 second gate). A position that is merely
        ABSENT from the reachable read but NOT history-confirmed-closed is RETAINED
        (the ReconciliationService raises ANOMALY for it) — never silently closed.
        """
        new = {str(p.position_id): p for p in broker_truth}
        for pid, pos in new.items():
            if pid not in self._positions:  # Case A: adopt broker-only position
                self._record(
                    DomainEventType.POSITION_OPENED,
                    {"account_id": str(self._id), "position_id": pid},
                )
                if pos.strategy_instance_id is None:  # UNLINKED orphan → anomaly (RC-1)
                    self._record(
                        DomainEventType.RECONCILIATION_ANOMALY,
                        {"account_id": str(self._id), "position_id": pid, "reason": "unlinked"},
                    )
        result = dict(new)  # Case C/D: broker truth wins on any difference
        for pid, pos in self._positions.items():
            if pid in new:
                continue
            if pid in confirmed_closed_ids:  # Case B: broker-confirmed close → safe
                self._record(
                    DomainEventType.POSITION_CLOSED,
                    {"account_id": str(self._id), "position_id": pid},
                )
                if pos.client_key is not None:  # free the committed exposure (EXP-1)
                    self._exposure = self._exposure.release(pos.client_key.value)
            else:  # absent but NOT confirmed closed → retain (no phantom close)
                result[pid] = pos
        self._positions = result

    def adopt_committed_exposure(
        self, key: str, strategy_instance_id: StrategyInstanceId, amount: Money
    ) -> None:
        """Record committed exposure for a broker-confirmed position with no prior
        reservation (reconcile adoption) — adopts broker truth, no cap/connection gate."""
        self._exposure = self._exposure.adopt_committed(key, strategy_instance_id, amount)

    def recheck_committed_against_cap(self, cap: Money) -> None:
        """EM-7/RP-8: after a reconcile, if committed exposure exceeds the cap (a
        broker-side volume increase / adopted position), latch OVER_CAP (reduce-only)."""
        over = self._exposure.committed() > cap
        if over and not self._exposure_over_cap:
            self._exposure_over_cap = True
            self._record(
                DomainEventType.RECONCILIATION_ANOMALY,
                {"account_id": str(self._id), "reason": "committed exposure over cap (EM-7)"},
            )
        elif not over and self._exposure_over_cap:
            self._exposure_over_cap = False

    @property
    def exposure_over_cap(self) -> bool:
        return self._exposure_over_cap

    # ── trading snapshot (I-017) ────────────────────────────────────────────
    def trading_snapshot(self, as_of: Timestamp) -> AccountSnapshot:
        """Mint a risk-decision snapshot — only valid while CONNECTED (I-017)."""
        if self._connection_state is not ConnectionState.CONNECTED:
            raise ConnectionNotReady(
                f"no trading snapshot while {self._connection_state.value} (I-017)"
            )
        return AccountSnapshot(
            account_id=self._id,
            balance=self._balance,
            equity=self._equity,
            margin=self._margin,
            total_exposure=self._exposure.total_exposure(),
            connection_state=self._connection_state,
            as_of=as_of,
            margin_level=self._margin_level,
            peak_equity=self._peak_equity,
            drawdown_circuit_open=self._drawdown_circuit_open,
            daily_loss_circuit_open=self._daily_loss_circuit_open,
            manual_halt=self._manual_halt,
            exposure_over_cap=self._exposure_over_cap,
        )

    # ── events (audit; materialized by the repository) ──────────────────────
    def _record(self, event_type: DomainEventType, payload: Mapping[str, object]) -> None:
        self._pending.append(PendingEvent(event_type, payload))

    def pull_pending_events(self) -> list[PendingEvent]:
        events = list(self._pending)
        self._pending.clear()
        return events

    def set_version(self, version: int) -> None:
        """Used by the repository after a successful save."""
        self._version = version

    # ── serialization (state-based snapshot) ────────────────────────────────
    def to_state(self) -> Mapping[str, object]:
        return {
            "id": str(self._id),
            "tenant_id": str(self._tenant_id),
            "provider": str(self._provider),
            "currency": self._currency.code,
            "balance": self._balance.amount,
            "equity": self._equity.amount,
            "margin": self._margin.amount,
            "margin_level": self._margin_level,
            "connection_state": self._connection_state.value,
            "exposure": self._exposure.to_state(),
            "peak_equity": self._peak_equity.amount,
            "drawdown_circuit_open": self._drawdown_circuit_open,
            "daily_loss_circuit_open": self._daily_loss_circuit_open,
            "positions": [p.to_state() for p in self._positions.values()],
            "manual_halt": self._manual_halt,
            "command_nonces": sorted(self._command_nonces),
            "exposure_over_cap": self._exposure_over_cap,
        }

    @classmethod
    def from_state(cls, state: Mapping[str, object], version: int) -> Account:
        currency = Currency(str(state["currency"]))

        def money(key: str) -> Money:
            amount = state[key]
            assert isinstance(amount, Decimal)
            return Money(amount, currency)

        margin_level = state.get("margin_level")
        assert margin_level is None or isinstance(margin_level, Decimal)
        exposure_state = state["exposure"]
        assert isinstance(exposure_state, Mapping)
        # peak_equity is additive (P5): older snapshots default it to equity.
        raw_peak = state.get("peak_equity")
        peak = money("peak_equity") if isinstance(raw_peak, Decimal) else money("equity")
        raw_positions = state.get("positions", [])
        assert isinstance(raw_positions, list)
        positions = {}
        for raw in raw_positions:
            assert isinstance(raw, Mapping)
            lp = LocalPosition.from_state(raw)
            positions[str(lp.position_id)] = lp
        raw_nonces = state.get("command_nonces", [])
        assert isinstance(raw_nonces, list)
        return cls(
            account_id=AccountId(str(state["id"])),
            tenant_id=TenantId(str(state["tenant_id"])),
            provider=ProviderId(str(state["provider"])),
            currency=currency,
            balance=money("balance"),
            equity=money("equity"),
            margin=money("margin"),
            margin_level=margin_level,
            connection_state=ConnectionState(str(state["connection_state"])),
            exposure=ExposureLedger.from_state(exposure_state),
            peak_equity=peak,
            drawdown_circuit_open=bool(state.get("drawdown_circuit_open", False)),
            daily_loss_circuit_open=bool(state.get("daily_loss_circuit_open", False)),
            positions=positions,
            manual_halt=bool(state.get("manual_halt", False)),
            command_nonces={str(n) for n in raw_nonces},
            exposure_over_cap=bool(state.get("exposure_over_cap", False)),
            version=version,
        )
