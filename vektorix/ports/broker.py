"""BrokerPort — the Core's single boundary to any broker (ADR-001/004), plus its
published-language read models and result taxonomies.

Design laws encoded here (all frozen by the P0 BrokerPort validation, VEK-2):

* **Broker = authoritative truth; local = projection** (ADR-004). Every read
  returns broker-truth read models (``Broker*`` DTOs), never domain entities.
* **flat ≠ unreachable** (BP-1, I-010/I-011). List reads return
  :class:`BrokerReadResult`, which makes "broker reachable & flat" and "broker
  unreachable" *type-distinct and impossible to collapse* — this is the
  type-level fix for the legacy phantom-closure class. (Single-object reads use
  ``| None`` since an account has no "flat" state; ``None`` there strictly means
  unreachable.)
* **UNKNOWN is explicit, never hidden** (BP-2). ``submit`` returns a modeled
  :class:`SubmitResult`; an ``UNKNOWN`` outcome ALWAYS carries an
  :class:`UnknownReason` and NEVER fabricates broker ids.
* **position_id is the durable join key** (BP-5, F-D); order tickets are never
  treated as positions.
* **idempotency is app-side** (BP-4); the broker does not dedup.

The adapters (SimBroker, MT5) implement this Protocol; the Core depends only on it
(hexagonal: ``core`` never imports ``adapters``).
"""

from __future__ import annotations

import enum
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Generic, Protocol, TypeVar, runtime_checkable

from vektorix.core.shared_kernel import (
    BrokerDealId,
    BrokerOrderId,
    BrokerPositionId,
    ContractError,
    Currency,
    IdempotencyKey,
    IdempotencyTag,
    Instrument,
    Money,
    Price,
    Quantity,
    Side,
    Timestamp,
)
from vektorix.ports.connection import ConnectionResult
from vektorix.ports.market_data import Tick

T = TypeVar("T")


# ─────────────────────────────── errors ─────────────────────────────────────
class BrokerUnreachableError(RuntimeError):
    """Raised when items are read from an UNREACHABLE :class:`BrokerReadResult`.

    Forcing this error (instead of returning ``[]``) is exactly what stops a
    caller from treating "broker unreachable" as "broker flat".
    """


# ─────────────────────────────── enums ──────────────────────────────────────
class SubmitOutcome(enum.Enum):
    """Outcome of a write (submit/modify/cancel). VEK-2 frozen taxonomy.

    ``ACCEPTED`` covers both a completed fill (broker DONE) and a placed working
    order (broker PLACED); the fill-vs-working distinction is then read back via
    ``list_positions`` / ``list_orders`` / ``get_deals``.
    """

    ACCEPTED = "ACCEPTED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    REJECTED = "REJECTED"
    UNKNOWN = "UNKNOWN"


class UnknownReason(enum.Enum):
    """Why a submit outcome is irreducibly UNKNOWN (BP-2, VEK-1 F-A).

    Duplicate-submit risk differs per reason: ``NO_DISPATCH`` (order_send returned
    None — almost certainly never reached the server, low duplicate risk) is kept
    distinct from ``TIMEOUT`` / ``CONNECTION_LOST`` (reached the server, answer
    lost — high duplicate risk; resolve only by reconciliation lookup, never
    resubmit).
    """

    NO_DISPATCH = "NO_DISPATCH"
    TIMEOUT = "TIMEOUT"
    CONNECTION_LOST = "CONNECTION_LOST"
    CRASH_MID_SUBMIT = "CRASH_MID_SUBMIT"


class RejectReason(enum.Enum):
    """Structured cause for a definite REJECTED (no position created)."""

    NO_MONEY = "NO_MONEY"
    INVALID_VOLUME = "INVALID_VOLUME"
    INVALID_PRICE = "INVALID_PRICE"
    INVALID_FILL = "INVALID_FILL"
    PRICE_OFF = "PRICE_OFF"
    REQUOTE = "REQUOTE"
    REJECT = "REJECT"  # broker-side generic rejection (10006)
    MARKET_CLOSED = "MARKET_CLOSED"
    TRADE_DISABLED = "TRADE_DISABLED"
    INVALID_PARAMS = "INVALID_PARAMS"
    AUTOTRADING_DISABLED = "AUTOTRADING_DISABLED"  # terminal "Algo Trading" off (10027)
    AUTOTRADING_DISABLED_SERVER = "AUTOTRADING_DISABLED_SERVER"  # broker-side (10026)
    OTHER = "OTHER"


class OrderType(enum.Enum):
    """Order pricing/trigger type. MVP entry = MARKET."""

    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"


class FillingMode(enum.Enum):
    """Filling policy — negotiated from ``SymbolSpec.filling_modes`` (BP-7, F-F)."""

    FOK = "FOK"
    IOC = "IOC"
    RETURN = "RETURN"


class TimeInForce(enum.Enum):
    """Lifetime of a pending order (ignored for MARKET+IOC)."""

    GTC = "GTC"
    DAY = "DAY"
    GTD = "GTD"


class BrokerOrderState(enum.Enum):
    """The broker's OWN reported state of an order in a read (NOT a domain state)."""

    WORKING = "WORKING"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    EXPIRED = "EXPIRED"


# ──────────────────────── source-of-truth read wrapper ──────────────────────
@dataclass(frozen=True, slots=True)
class BrokerReadResult(Generic[T]):
    """A broker list read that keeps FLAT and UNREACHABLE type-distinct (BP-1).

    Construct via :meth:`reached` (reachable; items may be empty = flat) or
    :meth:`unreachable`. There is no representation in which "unreachable" looks
    like an empty list — ``items()`` raises rather than yielding ``[]``.
    """

    reachable: bool
    _items: tuple[T, ...] | None

    def __post_init__(self) -> None:
        if self.reachable and self._items is None:
            raise ContractError(
                "BrokerReadResult: reachable result must carry items (use reached())"
            )
        if not self.reachable and self._items is not None:
            raise ContractError("BrokerReadResult: unreachable result must not carry items")

    @classmethod
    def reached(cls, items: Sequence[T]) -> BrokerReadResult[T]:
        return cls(reachable=True, _items=tuple(items))

    @classmethod
    def unreachable(cls) -> BrokerReadResult[T]:
        return cls(reachable=False, _items=None)

    @property
    def is_unreachable(self) -> bool:
        return not self.reachable

    @property
    def is_flat(self) -> bool:
        """True only when the broker is REACHABLE and reports zero rows."""
        return self.reachable and self._items is not None and len(self._items) == 0

    def items(self) -> tuple[T, ...]:
        """The rows. Raises :class:`BrokerUnreachableError` if unreachable."""
        if not self.reachable or self._items is None:
            raise BrokerUnreachableError("cannot read items from an unreachable broker result")
        return self._items


# ─────────────────────────── broker read models ─────────────────────────────
@dataclass(frozen=True, slots=True)
class AccountState:
    """Broker-truth account financials returned by ``get_account`` (a projection).

    Named ``AccountState`` (not ``AccountSnapshot``) to distinguish this raw
    broker read from the richer Account-aggregate snapshot — adding exposure,
    peak_equity and connection_state — that the Risk Policy consumes (built in
    P3/P5).
    """

    balance: Money
    equity: Money
    margin: Money
    free_margin: Money
    currency: Currency
    server_time: Timestamp
    margin_level: Decimal | None = None

    def __post_init__(self) -> None:
        for name in ("balance", "equity", "margin", "free_margin"):
            money: Money = getattr(self, name)
            if money.currency != self.currency:
                raise ContractError(
                    f"AccountState.{name} currency {money.currency} != account currency "
                    f"{self.currency}"
                )


@dataclass(frozen=True, slots=True)
class BrokerPosition:
    """Broker-truth read model of one open position (element of list_positions)."""

    position_id: BrokerPositionId
    instrument: Instrument
    side: Side
    volume: Quantity
    entry_price: Price
    stop_loss: Price | None = None
    take_profit: Price | None = None
    magic: int | None = None
    comment: str | None = None
    client_key: IdempotencyKey | None = None
    broker_time: Timestamp | None = None


@dataclass(frozen=True, slots=True)
class BrokerOrder:
    """Broker-truth read model of one working/pending order (element of list_orders)."""

    order_ticket: BrokerOrderId
    instrument: Instrument
    side: Side
    order_type: OrderType
    volume: Quantity
    broker_order_state: BrokerOrderState
    position_id: BrokerPositionId | None = None
    filled_volume: Decimal | None = None
    limit_price: Price | None = None
    stop_price: Price | None = None
    magic: int | None = None
    comment: str | None = None
    client_key: IdempotencyKey | None = None
    broker_time: Timestamp | None = None

    def __post_init__(self) -> None:
        if self.filled_volume is not None and self.filled_volume < 0:
            raise ContractError(f"BrokerOrder.filled_volume must be >= 0, got {self.filled_volume}")


@dataclass(frozen=True, slots=True)
class BrokerDeal:
    """Broker-truth read model of one executed deal/fill (reconciliation evidence)."""

    deal_ticket: BrokerDealId
    instrument: Instrument
    side: Side
    volume: Quantity
    price: Price
    time: Timestamp
    order_ticket: BrokerOrderId | None = None
    position_id: BrokerPositionId | None = None
    magic: int | None = None
    comment: str | None = None
    client_key: IdempotencyKey | None = None
    #: True for a position-CLOSING deal (MT5 DEAL_ENTRY_OUT). Reconciliation's
    #: Case-B gate confirms a close by the PRESENCE of a close deal, not a count.
    is_close: bool = False


@dataclass(frozen=True, slots=True)
class SymbolSpec:
    """Broker-truth symbol metadata; ``filling_modes`` drives filling negotiation."""

    symbol: str
    filling_modes: frozenset[FillingMode]
    contract_size: Decimal = Decimal("1")
    digits: int | None = None
    point: Decimal | None = None
    volume_min: Decimal | None = None
    volume_max: Decimal | None = None
    volume_step: Decimal | None = None

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise ContractError("SymbolSpec.symbol must be non-empty")
        if not self.filling_modes:
            raise ContractError("SymbolSpec.filling_modes must list at least one allowed mode")
        if self.contract_size <= 0:
            raise ContractError(
                f"SymbolSpec.contract_size must be > 0, got {self.contract_size}"
            )


@dataclass(frozen=True, slots=True)
class ServerTimeWindow:
    """A [start, end] window in BROKER SERVER TIME for windowed deal lookup (F-C).

    MT5 has no settling cursor; UNKNOWN resolution queries history over a window
    that brackets the submit time, in broker/terminal server time (never naive
    UTC). At P1 the bounds are Timestamps; the broker-time offset is applied by
    the Clock/reconciler in P8.
    """

    start: Timestamp
    end: Timestamp

    def __post_init__(self) -> None:
        if self.start > self.end:
            raise ContractError(
                f"ServerTimeWindow.start ({self.start}) must be <= end ({self.end})"
            )


# ───────────────────────────── write contracts ──────────────────────────────
@dataclass(frozen=True, slots=True)
class OrderRequest:
    """Broker-neutral description of a desired write (entry/exit).

    Not the Account-owned OrderIntent entity (that has identity + a 9-state
    lifecycle and is built in P7). ``client_key`` is the deterministic key
    persisted before submit (OL-1'); ``idempotency_tag`` is how it is stamped onto
    the broker order for recovery. ``filling_mode`` may be None — the adapter
    negotiates it from ``SymbolSpec.filling_modes`` (BP-7), it is not hardcoded.
    """

    instrument: Instrument
    side: Side
    order_type: OrderType
    volume: Quantity
    client_key: IdempotencyKey
    idempotency_tag: IdempotencyTag
    filling_mode: FillingMode | None = None
    limit_price: Price | None = None
    stop_price: Price | None = None
    time_in_force: TimeInForce | None = None
    stop_loss: Price | None = None
    take_profit: Price | None = None
    # Exit/close target. On a HEDGING account (margin_mode=RETAIL_HEDGING, confirmed
    # live) a market order that omits the position ticket OPENS a new opposite-side
    # position (a reversal that DOUBLES exposure) instead of closing. A close MUST
    # carry the specific position ticket so the adapter can set the MT5 `position`
    # field. None = an entry/open; set = close that exact position.
    close_position_id: BrokerPositionId | None = None

    def __post_init__(self) -> None:
        needs_limit = self.order_type in (OrderType.LIMIT, OrderType.STOP_LIMIT)
        needs_stop = self.order_type in (OrderType.STOP, OrderType.STOP_LIMIT)
        if needs_limit and self.limit_price is None:
            raise ContractError(f"{self.order_type.value} order requires limit_price")
        if not needs_limit and self.limit_price is not None:
            raise ContractError(f"{self.order_type.value} order must not carry limit_price")
        if needs_stop and self.stop_price is None:
            raise ContractError(f"{self.order_type.value} order requires stop_price")
        if not needs_stop and self.stop_price is not None:
            raise ContractError(f"{self.order_type.value} order must not carry stop_price")


@dataclass(frozen=True, slots=True)
class SubmitResult:
    """The modeled outcome of a write. UNKNOWN never collapses to success/failure.

    Use the classmethod constructors — they enforce the per-outcome invariants so
    an illegal result (e.g. UNKNOWN with a fabricated ticket, or UNKNOWN without a
    reason) cannot be built.
    """

    outcome: SubmitOutcome
    client_key: IdempotencyKey | None = None
    order_ticket: BrokerOrderId | None = None
    deal_ticket: BrokerDealId | None = None
    position_id: BrokerPositionId | None = None
    filled_volume: Quantity | None = None
    unknown_reason: UnknownReason | None = None
    reject_reason: RejectReason | None = None
    broker_time: Timestamp | None = None

    def __post_init__(self) -> None:
        o = self.outcome
        if o is SubmitOutcome.UNKNOWN:
            if self.unknown_reason is None:
                raise ContractError("UNKNOWN SubmitResult must carry an UnknownReason (BP-2)")
            if any(
                x is not None
                for x in (self.order_ticket, self.deal_ticket, self.position_id, self.filled_volume)
            ):
                raise ContractError("UNKNOWN SubmitResult must not fabricate broker ids/volumes")
        elif self.unknown_reason is not None:
            raise ContractError("unknown_reason is only valid when outcome is UNKNOWN")

        if o is SubmitOutcome.REJECTED:
            if self.reject_reason is None:
                raise ContractError("REJECTED SubmitResult must carry a RejectReason")
            if any(
                x is not None
                for x in (self.order_ticket, self.deal_ticket, self.position_id, self.filled_volume)
            ):
                raise ContractError("REJECTED SubmitResult must not carry broker ids or a fill")
        elif self.reject_reason is not None:
            raise ContractError("reject_reason is only valid when outcome is REJECTED")

        if (
            o in (SubmitOutcome.ACCEPTED, SubmitOutcome.PARTIALLY_FILLED)
            and self.order_ticket is None
        ):
            raise ContractError(f"{o.value} SubmitResult must carry an order_ticket")
        if o is SubmitOutcome.PARTIALLY_FILLED and self.filled_volume is None:
            raise ContractError("PARTIALLY_FILLED SubmitResult must carry filled_volume")

    # ── safe constructors ───────────────────────────────────────────────────
    @classmethod
    def accepted(
        cls,
        *,
        client_key: IdempotencyKey | None = None,
        order_ticket: BrokerOrderId,
        deal_ticket: BrokerDealId | None = None,
        position_id: BrokerPositionId | None = None,
        broker_time: Timestamp | None = None,
    ) -> SubmitResult:
        return cls(
            outcome=SubmitOutcome.ACCEPTED,
            client_key=client_key,
            order_ticket=order_ticket,
            deal_ticket=deal_ticket,
            position_id=position_id,
            broker_time=broker_time,
        )

    @classmethod
    def partially_filled(
        cls,
        *,
        client_key: IdempotencyKey | None = None,
        order_ticket: BrokerOrderId,
        filled_volume: Quantity,
        deal_ticket: BrokerDealId | None = None,
        position_id: BrokerPositionId | None = None,
        broker_time: Timestamp | None = None,
    ) -> SubmitResult:
        return cls(
            outcome=SubmitOutcome.PARTIALLY_FILLED,
            client_key=client_key,
            order_ticket=order_ticket,
            deal_ticket=deal_ticket,
            position_id=position_id,
            filled_volume=filled_volume,
            broker_time=broker_time,
        )

    @classmethod
    def rejected(
        cls, reason: RejectReason, *, client_key: IdempotencyKey | None = None
    ) -> SubmitResult:
        return cls(outcome=SubmitOutcome.REJECTED, client_key=client_key, reject_reason=reason)

    @classmethod
    def unknown(
        cls, reason: UnknownReason, *, client_key: IdempotencyKey | None = None
    ) -> SubmitResult:
        return cls(outcome=SubmitOutcome.UNKNOWN, client_key=client_key, unknown_reason=reason)


@dataclass(frozen=True, slots=True)
class CheckResult:
    """Pre-validation verdict from ``check_order`` (order_check, F-E).

    WARNING — ``ok``/``rejected=False`` is NOT a guarantee that ``submit`` will
    succeed or that a position will be created. The broker's ``order_check`` is NOT
    trading-session aware: it returned 'Done' for XAUUSD while the market was CLOSED,
    and ``order_send`` then returned MARKET_CLOSED (confirmed live). ALWAYS call
    ``submit`` after a passing check and handle every SubmitResult outcome, including
    REJECTED and UNKNOWN. A passing check only means "parameters/margin look valid".
    """

    rejected: bool
    reason: RejectReason | None = None
    margin_required: Money | None = None

    def __post_init__(self) -> None:
        if self.rejected and self.reason is None:
            raise ContractError("a rejected CheckResult must carry a RejectReason")
        if not self.rejected and self.reason is not None:
            raise ContractError("an ok CheckResult must not carry a reject reason")

    @property
    def ok(self) -> bool:
        return not self.rejected


# ──────────────────────────────── the port ──────────────────────────────────
@runtime_checkable
class BrokerPort(Protocol):
    """The Core-defined broker boundary. Adapters implement; Core depends only here."""

    # connection lifecycle
    def connect(self) -> ConnectionResult: ...
    def disconnect(self) -> None: ...
    def is_reachable(self) -> bool: ...
    def heartbeat(self) -> ConnectionResult:
        """A richer probe (reachability + latency + auth) feeding the Account
        ConnectionState machine (P3). ``is_reachable`` is the coarse boolean."""
        ...

    # reads (broker truth). None on a single object == UNREACHABLE.
    def get_account(self) -> AccountState | None: ...
    def list_positions(self) -> BrokerReadResult[BrokerPosition]: ...
    def list_orders(self) -> BrokerReadResult[BrokerOrder]: ...
    def get_deals(
        self,
        window: ServerTimeWindow,
        magic: int | None = None,
        comment_tag: str | None = None,
    ) -> BrokerReadResult[BrokerDeal]: ...
    def get_deals_by_ticket(
        self,
        *,
        order_ticket: BrokerOrderId | None = None,
        position_id: BrokerPositionId | None = None,
    ) -> BrokerReadResult[BrokerDeal]:
        """Precise deal lookup by a known ticket (exactly one of the two)."""
        ...

    # pre-validation + writes
    def check_order(self, request: OrderRequest) -> CheckResult: ...
    def submit(self, request: OrderRequest) -> SubmitResult: ...
    def modify(
        self,
        position_id: BrokerPositionId,
        stop_loss: Price | None,
        take_profit: Price | None,
    ) -> SubmitResult: ...
    def cancel(self, order_ticket: BrokerOrderId) -> SubmitResult: ...

    # symbol / market
    def get_symbol_spec(self, instrument: Instrument) -> SymbolSpec | None: ...
    def get_tick(self, instrument: Instrument) -> Tick | None: ...
