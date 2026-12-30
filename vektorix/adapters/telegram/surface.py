"""TelegramControlSurface — parses a raw update into a Core control command (P9).

Thin infra: it extracts the SENDER user-id (the only thing trusted for auth, TC-1
— the chat id is deliberately ignored) and the command verb, then delegates to the
Core's HumanOverrideService. It performs NO Core writes itself; the supporting
context never has a Core write-path (ADR-001).
"""

from __future__ import annotations

from vektorix.core.execution.control import (
    CommandType,
    ControlCommand,
    HumanOverrideService,
    OverrideOutcome,
)

_VERBS = {
    "/halt": CommandType.HALT,
    "/resume": CommandType.RESUME,
    "/flatten": CommandType.FLATTEN,
}


class TelegramControlSurface:
    def __init__(self, override_service: HumanOverrideService, account_id: str) -> None:
        self._service = override_service
        self._account_id = account_id

    def handle_command(self, *, sender_id: str, text: str, nonce: str) -> OverrideOutcome | None:
        """Route a /command. ``nonce`` is the single-use challenge token (TC-6).

        Returns the override outcome, or None for an unrecognized command. Auth is
        on ``sender_id`` ONLY; ``chat_id`` is intentionally not a parameter.
        """
        verb = text.strip().split()[0].lower() if text.strip() else ""
        command_type = _VERBS.get(verb)
        if command_type is None:
            return None
        return self._service.execute(
            ControlCommand(
                command_type=command_type,
                sender_id=sender_id,
                nonce=nonce,
                account_id=self._account_id,
            )
        )
