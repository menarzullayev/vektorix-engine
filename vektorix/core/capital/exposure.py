"""Exposure ledger — reserve / commit / release (E3 EM, I-008/I-012/I-013).

Account-owned state tracking how much capital is committed to open risk. Two
phases per order:

* **reserve** — set aside exposure for an in-flight order (RESERVED). The atomic
  cap check (I-008/I-013) happens here: a reservation that would push total
  exposure past the cap is refused.
* **commit** — the order filled; RESERVED → COMMITTED.
* **release** — the order was rejected/expired, or the position closed; the entry
  is removed and the budget freed.

Total exposure = Σ reserved + Σ committed across ALL strategy instances on the
Account (I-012); the cap is per-Account, not per-strategy. This is a pure value
object: every mutation returns a NEW ledger (the Account swaps it in).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import Enum

from vektorix.core.shared_kernel import Currency, Money, StrategyInstanceId

from .errors import ExposureCapExceeded


class ExposureState(Enum):
    RESERVED = "RESERVED"
    COMMITTED = "COMMITTED"


@dataclass(frozen=True, slots=True)
class ExposureEntry:
    """One unit of reserved/committed exposure, keyed by idempotency key."""

    key: str
    strategy_instance_id: StrategyInstanceId
    amount: Money
    state: ExposureState


@dataclass(frozen=True, slots=True)
class ExposureLedger:
    """Immutable ledger of exposure entries for one Account (single currency)."""

    currency: Currency
    entries: Mapping[str, ExposureEntry] = field(default_factory=dict)

    def total_exposure(self) -> Money:
        total = Money.zero(self.currency)
        for entry in self.entries.values():
            total = total + entry.amount
        return total

    def reserved(self) -> Money:
        return self._sum(ExposureState.RESERVED)

    def committed(self) -> Money:
        return self._sum(ExposureState.COMMITTED)

    def _sum(self, state: ExposureState) -> Money:
        total = Money.zero(self.currency)
        for entry in self.entries.values():
            if entry.state is state:
                total = total + entry.amount
        return total

    def reserve(
        self,
        key: str,
        strategy_instance_id: StrategyInstanceId,
        amount: Money,
        cap: Money,
    ) -> ExposureLedger:
        """Atomically reserve exposure if it stays within ``cap`` (I-008/I-013)."""
        if amount.currency != self.currency:
            raise ValueError(f"exposure currency {amount.currency} != ledger {self.currency}")
        if key in self.entries:
            # Idempotent: re-reserving the same key is a no-op (duplicate-safe).
            return self
        projected = self.total_exposure() + amount
        if projected > cap:
            raise ExposureCapExceeded(
                f"reservation {amount} would make total {projected} exceed cap {cap}"
            )
        entry = ExposureEntry(key, strategy_instance_id, amount, ExposureState.RESERVED)
        return replace(self, entries={**self.entries, key: entry})

    def commit(self, key: str) -> ExposureLedger:
        entry = self.entries.get(key)
        if entry is None:
            # Idempotent: nothing reserved under this key (symmetric with release) —
            # a reconcile must never abort over a single bookkeeping gap (EXP-3).
            return self
        committed = replace(entry, state=ExposureState.COMMITTED)
        return replace(self, entries={**self.entries, key: committed})

    def adopt_committed(
        self, key: str, strategy_instance_id: StrategyInstanceId, amount: Money
    ) -> ExposureLedger:
        """Record a COMMITTED entry for a broker-confirmed position with no prior
        reservation (reconcile adoption / dedup) — bypasses the cap check because it
        adopts existing broker truth, it does not open new risk."""
        if amount.currency != self.currency:
            raise ValueError(f"exposure currency {amount.currency} != ledger {self.currency}")
        entry = ExposureEntry(key, strategy_instance_id, amount, ExposureState.COMMITTED)
        return replace(self, entries={**self.entries, key: entry})

    def release(self, key: str) -> ExposureLedger:
        if key not in self.entries:
            # Idempotent release (already gone) — safe.
            return self
        remaining = {k: v for k, v in self.entries.items() if k != key}
        return replace(self, entries=remaining)

    # ── serialization (state-based snapshot) ────────────────────────────────
    def to_state(self) -> Mapping[str, object]:
        return {
            "currency": self.currency.code,
            "entries": [
                {
                    "key": e.key,
                    "strategy_instance_id": str(e.strategy_instance_id),
                    "amount": e.amount.amount,
                    "state": e.state.value,
                }
                for e in self.entries.values()
            ],
        }

    @classmethod
    def from_state(cls, state: Mapping[str, object]) -> ExposureLedger:
        currency = Currency(str(state["currency"]))
        raw_entries = state.get("entries", [])
        assert isinstance(raw_entries, list)
        entries: dict[str, ExposureEntry] = {}
        for raw in raw_entries:
            assert isinstance(raw, Mapping)
            key = str(raw["key"])
            amount = raw["amount"]
            assert isinstance(amount, Decimal)
            entries[key] = ExposureEntry(
                key=key,
                strategy_instance_id=StrategyInstanceId(str(raw["strategy_instance_id"])),
                amount=Money(amount, currency),
                state=ExposureState(str(raw["state"])),
            )
        return cls(currency=currency, entries=entries)
