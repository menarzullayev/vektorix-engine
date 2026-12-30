"""Liveness + readiness (E5 MT-10, VEK-7 BD-F7).

Two distinct signals that must NOT be conflated:

* **Liveness** — a Core-anchored dead-man's-switch. The Core loop beats it; it is
  independent of the alert/Telegram channel, so if monitoring/alerting dies, Core
  enforcement (risk gates, reconciliation) keeps running and liveness keeps
  reflecting that (MT-10). A naive design that anchors liveness in the alert
  channel would falsely report "dead" when only alerting failed.
* **Readiness** — trading-ready, which is STRICTER than alive: the process can be
  alive yet not trading-ready (RECONCILING, or a circuit open). A deploy/readiness
  probe must read this, not mere liveness, or it re-opens the phantom-closure class
  (BD-F7).
"""

from __future__ import annotations

from dataclasses import dataclass

from vektorix.core.shared_kernel import Duration, Timestamp


class Liveness:
    """Core-anchored dead-man's-switch — beaten by the Core loop (MT-10)."""

    def __init__(self) -> None:
        self._last_beat: Timestamp | None = None

    def beat(self, now: Timestamp) -> None:
        self._last_beat = now

    def is_alive(self, now: Timestamp, threshold: Duration) -> bool:
        if self._last_beat is None:
            return False
        return (now.value - self._last_beat.value) <= threshold.value


@dataclass(frozen=True, slots=True)
class Readiness:
    """Trading-readiness: alive AND connected/reconciled AND no circuit open."""

    process_alive: bool
    connection_state: str
    any_circuit_open: bool

    @property
    def is_trading_ready(self) -> bool:
        return (
            self.process_alive
            and self.connection_state == "CONNECTED"
            and not self.any_circuit_open
        )
