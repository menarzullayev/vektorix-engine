"""AccountSnapshot — the immutable capital read-model the Risk seam consumes.

Produced by the Account aggregate and passed into ``RiskPolicy.evaluate`` (P5).
It is richer than the broker's raw ``AccountState`` read: it adds the aggregated
``total_exposure`` (Σ over all strategy instances, I-012), the durable
``peak_equity`` high-water-mark (ADR-006, optional until P5 wires it), and the
``connection_state``.

Per I-017 a snapshot is only valid for a trading decision when
``connection_state == CONNECTED``; the Account only mints one under that
condition. The VO itself can carry any state so Monitoring can display it.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .connection import ConnectionState
from .identifiers import AccountId
from .money import Money
from .time import Timestamp


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    """Immutable point-in-time capital state for a risk decision."""

    account_id: AccountId
    balance: Money
    equity: Money
    margin: Money
    total_exposure: Money
    connection_state: ConnectionState
    as_of: Timestamp
    margin_level: Decimal | None = None
    peak_equity: Money | None = None
    drawdown_circuit_open: bool = False
    daily_loss_circuit_open: bool = False
    manual_halt: bool = False
    exposure_over_cap: bool = False

    @property
    def is_trading_ready(self) -> bool:
        """True only when reconciled & connected (I-017)."""
        return self.connection_state is ConnectionState.CONNECTED

    @property
    def any_circuit_open(self) -> bool:
        """A risk circuit (drawdown or daily-loss) has tripped."""
        return self.drawdown_circuit_open or self.daily_loss_circuit_open
