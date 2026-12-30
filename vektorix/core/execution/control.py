"""Human Override — the Core App-Layer command handler (E5 HO/TC).

Human commands (HALT / RESUME / FLATTEN) are authorized and executed HERE, in the
Core, not in the Telegram surface. The Telegram adapter merely parses a raw update
into a :class:`ControlCommand` and calls this service. Three E5 laws hold:

* **TC-1 admin gate on sender user-id** (NOT chat id) — closes the legacy gap where
  any member of an allowed chat could halt the system.
* **TC-6 server-minted single-use nonce** — every command carries a nonce recorded
  in the Account's durable command ledger; a replay (same nonce) is rejected.
* **HO-1 / HO-7** — HALT is a local kill-switch that blocks NEW entries and NEVER
  touches broker truth; RESUME clears ONLY the manual halt, not a tripped risk
  circuit.
"""

from __future__ import annotations

import enum
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from vektorix.core.capital import AccountRepository
from vektorix.ports.clock import ClockPort
from vektorix.ports.persistence import UnitOfWorkFactory


class CommandType(enum.Enum):
    HALT = "HALT"
    RESUME = "RESUME"
    FLATTEN = "FLATTEN"


@dataclass(frozen=True, slots=True)
class ControlCommand:
    command_type: CommandType
    sender_id: str
    nonce: str
    account_id: str
    reason: str = ""


class OverrideOutcome(enum.Enum):
    OK = "OK"
    UNAUTHORIZED = "UNAUTHORIZED"  # sender not an admin (TC-1)
    REPLAY_REJECTED = "REPLAY_REJECTED"  # nonce already used (TC-6)
    NO_ACCOUNT = "NO_ACCOUNT"


@dataclass(frozen=True, slots=True)
class AdminGate:
    """Authorizes by SENDER user-id only (TC-1) — chat id is never trusted."""

    allowed_user_ids: frozenset[str]

    def is_authorized(self, sender_id: str) -> bool:
        return sender_id in self.allowed_user_ids


def _uuid_hex() -> str:
    return uuid.uuid4().hex


class HumanOverrideService:
    """Executes an authorized human override against the Account (app-layer)."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        clock: ClockPort,
        admin_gate: AdminGate,
        event_id_factory: Callable[[], str] = _uuid_hex,
    ) -> None:
        self._factory = uow_factory
        self._clock = clock
        self._gate = admin_gate
        self._ids = event_id_factory

    def execute(self, command: ControlCommand) -> OverrideOutcome:
        if not self._gate.is_authorized(command.sender_id):
            return OverrideOutcome.UNAUTHORIZED
        with self._factory.begin(command.account_id) as uow:
            arepo = AccountRepository(uow, self._clock, self._ids)
            account = arepo.get(command.account_id)
            if account is None:
                return OverrideOutcome.NO_ACCOUNT
            if not account.register_command_nonce(command.nonce):
                return OverrideOutcome.REPLAY_REJECTED  # replay (TC-6)
            if command.command_type is CommandType.HALT:
                account.halt_by_human(command.reason or "human halt")
            elif command.command_type is CommandType.RESUME:
                account.resume_by_human()
            else:  # FLATTEN — halt new entries; closing is orchestrated by execution
                account.halt_by_human(command.reason or "human flatten")
            arepo.save(account)
            uow.commit()
            return OverrideOutcome.OK
