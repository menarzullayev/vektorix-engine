"""TelegramNotifier — NotificationPort delivery (safety-independent, MT-10/BD-4).

Formats a Domain Event and hands it to an injected transport (the real Telegram
send is wired at deploy). The critical property: a transport failure is SWALLOWED.
Alert delivery is best-effort; it must NEVER propagate into Core enforcement, so if
Telegram is down the Risk gates and reconciliation keep running unaffected. The
durable record is the audit outbox, not this channel (MT-11).
"""

from __future__ import annotations

from collections.abc import Callable

from vektorix.core.shared_kernel import DomainEvent


class TelegramNotifier:
    """A NotificationPort backed by an injected ``send(text)`` transport."""

    def __init__(self, send: Callable[[str], None]) -> None:
        self._send = send

    def notify(self, event: DomainEvent) -> None:
        try:
            self._send(self._format(event))
        except Exception:
            # best-effort: a dead alert channel must not break Core enforcement.
            return

    @staticmethod
    def _format(event: DomainEvent) -> str:
        return f"[{event.event_type.value}] {dict(event.payload)}"
