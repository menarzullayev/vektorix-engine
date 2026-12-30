"""SimBrokerAdapter — an in-memory BrokerPort for backtest, paper, and CI (A-006).

The SAME port the MT5 adapter implements, so the whole Core is exercised offline
without MT5 (legacy E-008 closed at build time). Crucially it is a SPECIFICATION
of broker semantics, not a happy-path stub: it can inject the failure modes the
failure-path tests need (VEK-7 §1.4) — UNKNOWN outcomes, a silently-executed order
(ack lost but the broker DID fill), duplicate fills (one key → N positions), and
unreachable reads (None ≠ flat).

BT-1 extensions (backward-compatible, default=None):
  ``clock`` — optional ClockPort injected by BacktestRunner so deal timestamps
    match MockClock / bar time instead of wall-clock UTC.  Without this, a
    ``get_deals(ServerTimeWindow)`` query over a historical window returns empty
    because all deals have real-UTC timestamps (BT-1 Finding F1 — CRITICAL).
  ``set_fill_price(instrument, price)`` — sets the fill price for the next submit,
    enabling realistic price simulation during bar replay.

BT1-02 extension (backward-compatible):
  ``update_equity(balance, equity)`` — called by BacktestRunner after each trade
    close so get_account() returns current P&L-adjusted capital.  Without this,
    reconciliation always sees the initial equity and the drawdown circuit (ADR-006)
    cannot fire during replay.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from vektorix.core.shared_kernel import (
    BrokerDealId,
    BrokerOrderId,
    BrokerPositionId,
    Instrument,
    Money,
    Price,
    Timestamp,
)
from vektorix.ports.broker import (
    AccountState,
    BrokerDeal,
    BrokerOrder,
    BrokerPosition,
    BrokerReadResult,
    CheckResult,
    FillingMode,
    OrderRequest,
    ServerTimeWindow,
    SubmitResult,
    SymbolSpec,
)
from vektorix.ports.connection import ConnectionResult, Reachability
from vektorix.ports.market_data import Tick

if TYPE_CHECKING:
    from vektorix.ports.clock import ClockPort


class SimBrokerAdapter:
    """In-memory BrokerPort. Deterministic; failure modes are injected explicitly."""

    def __init__(self, account: AccountState, clock: ClockPort | None = None) -> None:
        self._account = account  # mutable: replaced by update_equity() (BT1-02)
        self._clock_port = clock  # BT-1 F1 fix: use MockClock so deal.time = bar.time
        self._positions: dict[str, BrokerPosition] = {}
        self._deals: list[BrokerDeal] = []
        self._ticket_seq = 0
        self._unreachable = False
        self._queued_result: SubmitResult | None = None
        self._reject_check = False
        self._fill_prices: dict[str, Price] = {}  # instrument.symbol → fill price

    # ── test/injection hooks (VEK-7 §1.4 + BT-1) ───────────────────────────
    def set_unreachable(self, value: bool) -> None:
        self._unreachable = value

    def set_fill_price(self, instrument: Instrument, price: Decimal) -> None:
        """Set the fill price for the next submit on this instrument (BT-1 replay)."""
        self._fill_prices[instrument.symbol] = Price(price)

    def update_equity(self, balance: Money, equity: Money) -> None:
        """Update tracked balance+equity after a trade close (BT1-02).

        Called by BacktestRunner so the next reconciliation sees current P&L-adjusted
        capital, enabling the drawdown circuit (ADR-006) to fire during replay.
        """
        self._account = AccountState(
            balance=balance,
            equity=equity,
            margin=self._account.margin,
            free_margin=equity,
            currency=self._account.currency,
            server_time=self._account.server_time,
            margin_level=self._account.margin_level,
        )

    def fail_next_submit(self, result: SubmitResult) -> None:
        """The next ``submit`` returns this result WITHOUT executing (REJECTED/UNKNOWN)."""
        self._queued_result = result

    def reject_next_check(self) -> None:
        self._reject_check = True

    def execute_silently(self, request: OrderRequest) -> BrokerPositionId:
        """Broker executes but the client never learns (ack lost) — the dangerous
        UNKNOWN case reconciliation must catch."""
        return self._open_position(request)

    # ── internal ────────────────────────────────────────────────────────────
    def _next_ticket(self) -> str:
        self._ticket_seq += 1
        return str(self._ticket_seq)

    def _now(self) -> Timestamp:
        if self._clock_port is not None:
            return self._clock_port.now()
        return Timestamp(datetime.now(UTC))

    def _open_position(self, request: OrderRequest) -> BrokerPositionId:
        pid = BrokerPositionId(self._next_ticket())
        # Use injected fill price (BT-1 bar-close fill) or limit_price or default.
        injected = self._fill_prices.pop(request.instrument.symbol, None)
        price = injected or request.limit_price or Price(Decimal("1900.00"))
        position = BrokerPosition(
            position_id=pid,
            instrument=request.instrument,
            side=request.side,
            volume=request.volume,
            entry_price=price,
            magic=request.idempotency_tag.magic,
            comment=request.idempotency_tag.comment_tag,
            client_key=request.client_key,
            broker_time=self._now(),
        )
        self._positions[pid] = position
        self._deals.append(
            BrokerDeal(
                deal_ticket=BrokerDealId(self._next_ticket()),
                instrument=request.instrument,
                side=request.side,
                volume=request.volume,
                price=price,
                time=self._now(),
                position_id=pid,
                client_key=request.client_key,
                magic=request.idempotency_tag.magic,
                comment=request.idempotency_tag.comment_tag,
            )
        )
        return pid

    # ── connection ──────────────────────────────────────────────────────────
    def connect(self) -> ConnectionResult:
        return ConnectionResult(Reachability.CONNECTED, self._now())

    def disconnect(self) -> None:
        return None

    def is_reachable(self) -> bool:
        return not self._unreachable

    def heartbeat(self) -> ConnectionResult:
        reach = Reachability.UNREACHABLE if self._unreachable else Reachability.CONNECTED
        return ConnectionResult(reach, self._now())

    # ── reads (None ≠ flat) ─────────────────────────────────────────────────
    def get_account(self) -> AccountState | None:
        return None if self._unreachable else self._account

    def list_positions(self) -> BrokerReadResult[BrokerPosition]:
        if self._unreachable:
            return BrokerReadResult.unreachable()
        return BrokerReadResult.reached(list(self._positions.values()))

    def list_orders(self) -> BrokerReadResult[BrokerOrder]:
        if self._unreachable:
            return BrokerReadResult.unreachable()
        return BrokerReadResult.reached([])

    def get_deals(
        self,
        window: ServerTimeWindow,
        magic: int | None = None,
        comment_tag: str | None = None,
    ) -> BrokerReadResult[BrokerDeal]:
        if self._unreachable:
            return BrokerReadResult.unreachable()
        deals = [
            d
            for d in self._deals
            if window.start.value <= d.time.value <= window.end.value
            and (magic is None or d.magic == magic)
            and (comment_tag is None or d.comment == comment_tag)
        ]
        return BrokerReadResult.reached(deals)

    def get_deals_by_ticket(
        self,
        *,
        order_ticket: BrokerOrderId | None = None,
        position_id: BrokerPositionId | None = None,
    ) -> BrokerReadResult[BrokerDeal]:
        if self._unreachable:
            return BrokerReadResult.unreachable()
        deals = [d for d in self._deals if position_id is None or d.position_id == position_id]
        return BrokerReadResult.reached(deals)

    # ── pre-validation + writes ─────────────────────────────────────────────
    def check_order(self, request: OrderRequest) -> CheckResult:
        if self._reject_check:
            self._reject_check = False
            from vektorix.ports.broker import RejectReason

            return CheckResult(rejected=True, reason=RejectReason.NO_MONEY)
        return CheckResult(rejected=False)

    def submit(self, request: OrderRequest) -> SubmitResult:
        if self._queued_result is not None:
            result = self._queued_result
            self._queued_result = None
            return result  # injected REJECTED/UNKNOWN — no state mutation
        pid = self._open_position(request)
        deal = self._deals[-1]
        return SubmitResult.accepted(
            client_key=request.client_key,
            order_ticket=BrokerOrderId(self._next_ticket()),
            deal_ticket=deal.deal_ticket,
            position_id=pid,
            broker_time=self._now(),
        )

    def modify(
        self,
        position_id: BrokerPositionId,
        stop_loss: Price | None,
        take_profit: Price | None,
    ) -> SubmitResult:
        return SubmitResult.accepted(order_ticket=BrokerOrderId(self._next_ticket()))

    def cancel(self, order_ticket: BrokerOrderId) -> SubmitResult:
        return SubmitResult.accepted(order_ticket=order_ticket)

    # ── symbol / market ─────────────────────────────────────────────────────
    def get_symbol_spec(self, instrument: Instrument) -> SymbolSpec | None:
        if self._unreachable:
            return None
        return SymbolSpec(
            symbol=instrument.symbol,
            filling_modes=frozenset({FillingMode.IOC, FillingMode.FOK}),
            digits=2,
            volume_min=Decimal("0.01"),
            volume_step=Decimal("0.01"),
        )

    def get_tick(self, instrument: Instrument) -> Tick | None:
        if self._unreachable:
            return None
        return Tick(
            instrument=instrument,
            timestamp=self._now(),
            bid=Price(Decimal("1899.95")),
            ask=Price(Decimal("1900.05")),
        )

    def close_position(self, position_id: BrokerPositionId) -> None:
        """Close a broker position AND record the closing deal (so reconciliation's
        Case-B history gate can confirm the close — RC-1)."""
        pos = self._positions.pop(position_id, None)
        if pos is None:
            return
        self._deals.append(
            BrokerDeal(
                deal_ticket=BrokerDealId(self._next_ticket()),
                instrument=pos.instrument,
                side=pos.side.opposite,  # a close trades the opposite side
                volume=pos.volume,
                price=pos.entry_price,
                time=self._now(),
                position_id=position_id,
                client_key=pos.client_key,
                is_close=True,  # a position-closing deal (DEAL_ENTRY_OUT)
            )
        )

    def open_count(self) -> int:
        return len(self._positions)

    def all_positions(self) -> Sequence[BrokerPosition]:
        return list(self._positions.values())
