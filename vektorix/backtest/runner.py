"""BacktestRunner + BacktestResult (BT-1).

Wires the full production TradingSystem (real Risk + Execution + Reconciliation)
against SimBroker + MockClock and drives it bar-by-bar.  NO shortcuts for ENTRY:
the same composition root used in live trading is used (Risk gate, write-ahead,
idempotency).  Close is executed via SimBroker.close_position directly — a noted
BT-1 simplification (the full ExitOrder lifecycle is BT-2 scope).

Architectural findings surfaced by BT-1:
  F1 (CRITICAL) — SimBroker wall-clock vs MockClock gap
      SimBroker._now() used datetime.now(UTC) before this PR. Deal timestamps
      were real-UTC (2026-xx) while MockClock is at historical bar time.
      ServerTimeWindow reconciliation queries then returned empty → ANOMALY on
      every bar.  FIX: SimBrokerAdapter now accepts optional ClockPort.
  F2 (MEDIUM) — contract_size gap [FIXED in BT1-01]
      SymbolSpec.contract_size added (default 1). TradeRecord.raw_pnl now uses
      price_diff x volume x contract_size. Pass contract_size to BacktestRunner
      (e.g. Decimal("100") for XAUUSD).
  F3 (LOW) — realized_loss_today ownership
      submit_signal takes realized_loss_today as caller-supplied parameter; no
      built-in daily accumulation.  BacktestRunner accumulates it from trade
      history (self._trades); live callers must do the same explicitly.
  F4 (MEDIUM) — SimBroker static account state [FIXED in BT1-02]
      SimBrokerAdapter.update_equity(balance, equity) added. BacktestRunner calls
      it after each trade close so reconciliation sees current P&L-adjusted capital
      and the drawdown circuit (ADR-006) can fire during replay.

Fills (engine audit 2026-12-30, F-1).  Bars are BID bars; the ask is bid + ``BarFills.spread``.
  * A signal of bar t is filled at the OPEN of bar t+1: buy at ask + slippage, sell at bid - slippage.
  * Stop: triggered by the bid (long) / ask (short) and filled at the stop, or at the open when the bar
    already opened beyond it, minus slippage.  Target: limit at its level, no slippage, no gap bonus.
    Both inside one bar -> the stop.  The entry bar is checked too.
  * An entry whose stop is already passed at the open is skipped (``entries_beyond_stop``); a signal on the
    side of the open position is ignored; a position open after the last bar is closed at its close.
  * With ``leverage`` an entry is rejected (``margin_rejects``) unless the margin stays covered at the stop.
  * Balance, daily loss and drawdown still move at trade closes only (no floating result).
``LEGACY_BT1_FILLS`` reproduces the results published before the audit (bt4..bt12): entry at the signal bar's
close, stops always at the stop price, no spread or slippage.  Optimistic: never use it to select a strategy.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from vektorix.adapters.persistence import Database
from vektorix.adapters.sim_broker import SimBrokerAdapter
from vektorix.app.composition import TradingSystem
from vektorix.core.capital import AccountRepository
from vektorix.core.capital.account import Account
from vektorix.core.execution import AdminGate, ReconcileOutcome
from vektorix.core.risk import RiskParameters, trading_day_start
from vektorix.core.shared_kernel import (
    AccountId,
    BrokerPositionId,
    Currency,
    IdempotencyKey,
    IdempotencyTag,
    Instrument,
    Money,
    ProviderId,
    Quantity,
    Side,
    Signal,
    TenantId,
    Timestamp,
)
from vektorix.ports.broker import AccountState
from vektorix.ports.market_data import Bar

from .clock import MockClock
from .engine import BarReplayEngine
from .strategy import StrategyProtocol

# ── Fill model ───────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class BarFills:
    """Execution costs in PRICE units: the full bid-ask spread, and the slippage of every market or stop fill."""

    spread: Decimal
    slippage: Decimal
    legacy: bool = False

    def __post_init__(self) -> None:
        if self.spread < 0 or self.slippage < 0:
            raise ValueError("spread and slippage must be >= 0")

    def price(self, bid: Decimal, side: Side) -> Decimal:
        """Fill of a market order of ``side`` when the bid is ``bid``."""
        return bid + self.spread + self.slippage if side is Side.BUY else bid - self.slippage


LEGACY_BT1_FILLS = BarFills(Decimal(0), Decimal(0), legacy=True)


# ── Result types ─────────────────────────────────────────────────────────────

@dataclass
class TradeRecord:
    """One completed round-trip (open + SimBroker close)."""

    side: Side
    entry_price: Decimal
    exit_price: Decimal
    volume: Decimal
    contract_size: Decimal
    open_ts: Timestamp
    close_ts: Timestamp
    transaction_cost: Decimal = Decimal("0")
    exit_reason: str = ""  # SL | TP | REVERSAL | END_OF_DATA; empty with LEGACY_BT1_FILLS

    @property
    def raw_pnl(self) -> Decimal:
        """P&L in account currency: price_diff × volume × contract_size − transaction_cost."""
        diff = self.exit_price - self.entry_price
        signed = diff if self.side is Side.BUY else -diff
        return signed * self.volume * self.contract_size - self.transaction_cost


@dataclass
class BacktestResult:
    """Aggregate statistics from a completed historical replay."""

    bars_processed: int
    signals_emitted: int
    trades: list[TradeRecord]
    reconcile_anomalies: int
    risk_halts: int
    risk_rejects: int
    initial_balance: Money
    margin_rejects: int = 0
    entries_beyond_stop: int = 0
    fills_note: str = ""

    # ── counts ───────────────────────────────────────────────────────────────

    @property
    def trade_count(self) -> int:
        return len(self.trades)

    @property
    def win_count(self) -> int:
        return sum(1 for t in self.trades if t.raw_pnl > 0)

    @property
    def loss_count(self) -> int:
        return sum(1 for t in self.trades if t.raw_pnl < 0)

    @property
    def win_rate(self) -> Decimal:
        if not self.trades:
            return Decimal(0)
        return Decimal(self.win_count) / Decimal(len(self.trades))

    # ── P&L ──────────────────────────────────────────────────────────────────

    @property
    def total_raw_pnl(self) -> Decimal:
        return sum((t.raw_pnl for t in self.trades), Decimal(0))

    @property
    def gross_profit(self) -> Decimal:
        return sum((t.raw_pnl for t in self.trades if t.raw_pnl > 0), Decimal(0))

    @property
    def gross_loss(self) -> Decimal:
        return sum((t.raw_pnl for t in self.trades if t.raw_pnl < 0), Decimal(0))

    @property
    def profit_factor(self) -> Decimal:
        """gross_profit / |gross_loss|. Returns Decimal("Inf") if no losses."""
        if self.gross_loss == 0:
            return Decimal("Inf") if self.gross_profit > 0 else Decimal(0)
        return self.gross_profit / abs(self.gross_loss)

    @property
    def final_equity(self) -> Money:
        return Money(self.initial_balance.amount + self.total_raw_pnl, self.initial_balance.currency)

    @property
    def return_pct(self) -> Decimal:
        """Total return as percentage of initial balance."""
        if self.initial_balance.amount == 0:
            return Decimal(0)
        return self.total_raw_pnl / self.initial_balance.amount * 100

    # ── drawdown ─────────────────────────────────────────────────────────────

    @property
    def max_drawdown_raw(self) -> Decimal:
        """Maximum drawdown in account currency from any equity peak."""
        if not self.trades:
            return Decimal(0)
        peak = Decimal(0)
        running = Decimal(0)
        max_dd = Decimal(0)
        for t in self.trades:
            running += t.raw_pnl
            if running > peak:
                peak = running
            dd = peak - running
            if dd > max_dd:
                max_dd = dd
        return max_dd

    @property
    def max_drawdown_pct(self) -> Decimal:
        """Maximum drawdown as percentage of initial balance."""
        if self.initial_balance.amount == 0:
            return Decimal(0)
        return self.max_drawdown_raw / self.initial_balance.amount * 100

    # ── time-series ───────────────────────────────────────────────────────────

    def equity_curve(self) -> list[tuple[datetime, Decimal]]:
        """Per-trade equity snapshots: (close_timestamp, cumulative_equity)."""
        curve: list[tuple[datetime, Decimal]] = []
        running = self.initial_balance.amount
        for t in self.trades:
            running += t.raw_pnl
            curve.append((t.close_ts.value, running))
        return curve

    def yearly_returns(self) -> dict[int, Decimal]:
        """Absolute P&L per calendar year (keyed by year int)."""
        by_year: dict[int, Decimal] = {}
        for t in self.trades:
            year = t.close_ts.value.year
            by_year[year] = by_year.get(year, Decimal(0)) + t.raw_pnl
        return dict(sorted(by_year.items()))

    # ── reporting ─────────────────────────────────────────────────────────────

    def summary(self) -> str:
        sep = "=" * 52
        pf = self.profit_factor
        pf_str = f"{pf:.2f}" if pf != Decimal("Inf") else "Inf"
        lines = [
            sep,
            f"bars_processed     : {self.bars_processed:,}",
            f"signals_emitted    : {self.signals_emitted:,}",
            f"trade_count        : {self.trade_count:,}  (W:{self.win_count} L:{self.loss_count})",
            f"win_rate           : {float(self.win_rate):.1%}",
            f"profit_factor      : {pf_str}",
            f"total_pnl          : ${self.total_raw_pnl:,.2f}  ({float(self.return_pct):+.1f}%)",
            f"initial_balance    : ${self.initial_balance.amount:,.2f}",
            f"final_equity       : ${self.final_equity.amount:,.2f}",
            f"max_drawdown       : ${self.max_drawdown_raw:,.2f}  ({float(self.max_drawdown_pct):.1f}%)",
            f"reconcile_anomalies: {self.reconcile_anomalies}",
            f"risk_halts         : {self.risk_halts}",
            f"risk_rejects       : {self.risk_rejects}",
        ]
        if self.fills_note:
            lines.append(f"fills              : {self.fills_note}")
        yr = self.yearly_returns()
        if yr:
            lines.append("--- Yearly Returns " + "-" * 33)
            for year, pnl in yr.items():
                if self.initial_balance.amount > 0:
                    yr_pct = float(pnl / self.initial_balance.amount * 100)
                    lines.append(f"  {year}  :  ${pnl:>+10,.2f}  ({yr_pct:+.1f}%)")
                else:
                    lines.append(f"  {year}  :  ${pnl:>+10,.2f}")
        lines.append(sep)
        return "\n".join(lines)


# ── Runner constants ──────────────────────────────────────────────────────────

_ACCOUNT_ID = "bt-account"
_MAGIC = 7
_COMMENT_TAG = "bt1"
_TAG = IdempotencyTag(magic=_MAGIC, comment_tag=_COMMENT_TAG)
_USD = Currency("USD")


class BacktestRunner:
    """Drives historical replay through the real TradingSystem composition root."""

    def __init__(
        self,
        *,
        db_path: Path,
        instrument: Instrument,
        risk_params: RiskParameters,
        initial_balance: Money,
        strategy: StrategyProtocol,
        bars: list[Bar],
        contract_size: Decimal = Decimal("1"),
        cost_per_trade: Decimal = Decimal("0"),
        position_sizer: Any = None,
        fills: BarFills = BarFills(Decimal(0), Decimal(0)),
        leverage: Decimal | None = None,
    ) -> None:
        if not bars:
            raise ValueError("BacktestRunner requires at least one bar")
        if leverage is not None and leverage <= 0:
            raise ValueError("leverage must be > 0")
        self._fills = fills
        self._leverage = leverage
        self._pending: Signal | None = None
        self._margin_rejects = 0
        self._beyond_stop = 0

        self._instrument = instrument
        self._strategy = strategy
        self._bars = bars
        self._contract_size = contract_size
        self._cost_per_trade = cost_per_trade
        self._initial_balance = initial_balance
        self._position_sizer = position_sizer  # Callable[[Decimal, Decimal, Decimal], Decimal] | None

        first_ts = bars[0].timestamp
        self._clock = MockClock(first_ts)

        # F1 fix: SimBroker uses MockClock so deal.time = bar.timestamp,
        # not wall-clock UTC.  Without this, ServerTimeWindow queries return
        # empty and reconciliation sees a spurious ANOMALY on every close.
        self._broker = SimBrokerAdapter(
            AccountState(
                balance=initial_balance,
                equity=initial_balance,
                margin=Money.zero(_USD),
                free_margin=initial_balance,
                currency=_USD,
                server_time=first_ts,
            ),
            clock=self._clock,
        )

        db = Database.open(db_path)
        self._uow_factory = db.unit_of_work_factory()

        # Seed the account into CONNECTED+RECONCILED state so trading is allowed.
        self._seed_account()

        self._system = TradingSystem(
            uow_factory=self._uow_factory,
            broker=self._broker,
            clock=self._clock,
            risk_params=risk_params,
            admin_gate=AdminGate(frozenset({"bt-admin"})),
            event_id_factory=lambda: uuid.uuid4().hex,
        )

        # Runtime tracking
        self._open_position: BrokerPositionId | None = None
        self._open_side: Side | None = None
        self._open_entry_price: Decimal | None = None
        self._open_ts: Timestamp | None = None
        self._open_sl: Decimal | None = None
        self._open_tp: Decimal | None = None
        self._open_volume: Decimal = Decimal("0.01")
        self._entry_seq = 0
        self._bar_count = 0
        self._signal_count = 0
        self._trades: list[TradeRecord] = []
        self._cum_pnl: Decimal = Decimal("0")  # running sum of closed trade PnL
        self._anomalies = 0
        self._halts = 0
        self._rejects = 0
        self._current_day_start: Timestamp | None = None

    def _id(self) -> str:
        return uuid.uuid4().hex

    def _seed_account(self) -> None:
        broker_state = self._broker.get_account()
        assert broker_state is not None
        with self._uow_factory.begin(_ACCOUNT_ID) as uow:
            arepo = AccountRepository(uow, self._clock, self._id)
            acc = Account.open(
                AccountId(_ACCOUNT_ID), TenantId("bt"), ProviderId("sim"), _USD
            )
            acc.begin_reconnect()
            acc.transport_restored()
            acc.mark_reconciled()
            acc.apply_broker_account(broker_state)
            arepo.save(acc)
            uow.commit()

    def _next_key(self) -> IdempotencyKey:
        self._entry_seq += 1
        return IdempotencyKey(f"bt-{self._entry_seq}")

    def _compute_daily_loss(self) -> Money:
        """Accumulated realized losses from completed trades today (F3).

        Uses self._trades (completed round-trips) rather than deal history so
        the runner owns accumulation — live callers must do the same explicitly.
        """
        day_start = trading_day_start(self._clock.now())
        loss = Decimal(0)
        for trade in self._trades:
            if trade.close_ts >= day_start and trade.raw_pnl < 0:
                loss += -trade.raw_pnl
        return Money(loss, _USD)

    def _close_position_at(self, bar: Bar, exit_price: Decimal, reason: str = "") -> None:
        """Record a close at the given price."""
        self._broker.set_fill_price(self._instrument, exit_price)
        self._broker.close_position(self._open_position)  # type: ignore[arg-type]
        assert self._open_entry_price is not None and self._open_ts is not None
        trade = TradeRecord(
            side=self._open_side,  # type: ignore[arg-type]
            entry_price=self._open_entry_price,
            exit_price=exit_price,
            volume=self._open_volume,
            contract_size=self._contract_size,
            open_ts=self._open_ts,
            close_ts=bar.timestamp,
            transaction_cost=self._cost_per_trade,
            exit_reason=reason,
        )
        self._trades.append(trade)
        self._cum_pnl += trade.raw_pnl
        new_equity = Money(self._initial_balance.amount + self._cum_pnl, _USD)
        self._broker.update_equity(balance=new_equity, equity=new_equity)
        self._open_position = None
        self._open_side = None
        self._open_entry_price = None
        self._open_ts = None
        self._open_sl = None
        self._open_tp = None
        self._open_volume = Decimal("0.01")

    def _on_bar(self, bar: Bar) -> None:
        """One bar: last bar's signal at this open, then stop / target inside the bar, then the strategy on its close."""
        self._bar_count += 1
        signal, self._pending = self._pending, None
        if signal is not None:
            self._execute_at_open(signal, bar)
        self._check_stop_and_target(bar)
        self._pending = self._strategy.on_bar(bar)
        if self._pending is not None:
            self._signal_count += 1

    def _execute_at_open(self, signal: Signal, bar: Bar) -> None:
        bid = bar.open.value
        if self._open_position is not None:
            if signal.side == self._open_side:
                return
            self._close_position_at(bar, self._fills.price(bid, signal.side), "REVERSAL")
        sl = signal.sl_price
        quote = bid if signal.side is Side.BUY else bid + self._fills.spread  # the side that triggers the stop
        if sl is not None and (quote <= sl if signal.side is Side.BUY else quote >= sl):
            self._beyond_stop += 1
            return
        self._submit_entry(signal, bar, self._fills.price(bid, signal.side))

    def _check_stop_and_target(self, bar: Bar) -> None:
        if self._open_position is None:
            return
        long = self._open_side is Side.BUY
        out = Side.SELL if long else Side.BUY
        ask = Decimal(0) if long else self._fills.spread
        opened, high, low = bar.open.value + ask, bar.high.value + ask, bar.low.value + ask
        sl, tp = self._open_sl, self._open_tp
        if sl is not None and (low <= sl if long else high >= sl):
            quote = min(opened, sl) if long else max(opened, sl)
            slip = self._fills.slippage
            self._close_position_at(bar, quote - slip if out is Side.SELL else quote + slip, "SL")
        elif tp is not None and (high >= tp if long else low <= tp):
            self._close_position_at(bar, tp, "TP")

    def _on_bar_legacy(self, bar: Bar) -> None:
        self._bar_count += 1

        # ── Per-bar SL/TP check (before strategy evaluation) ─────────────────
        if self._open_position is not None and (self._open_sl is not None or self._open_tp is not None):
            close_at: Decimal | None = None
            if self._open_side == Side.BUY:
                # SL checked first (pessimistic — bar.low touched SL)
                if self._open_sl is not None and bar.low.value <= self._open_sl:
                    close_at = self._open_sl
                elif self._open_tp is not None and bar.high.value >= self._open_tp:
                    close_at = self._open_tp
            elif self._open_side == Side.SELL:
                if self._open_sl is not None and bar.high.value >= self._open_sl:
                    close_at = self._open_sl
                elif self._open_tp is not None and bar.low.value <= self._open_tp:
                    close_at = self._open_tp
            if close_at is not None:
                self._close_position_at(bar, close_at)

        signal: Signal | None = self._strategy.on_bar(bar)
        if signal is None:
            return

        self._signal_count += 1

        # F1 fix: tell SimBroker what price to fill at (bar close = realistic).
        self._broker.set_fill_price(bar.instrument, bar.close.value)

        daily_loss = self._compute_daily_loss()

        # Close any open position on a reversal signal (flat-first simplified close).
        # This bypasses the ExitOrder lifecycle — noted BT-1 simplification.
        if (
            self._open_position is not None
            and self._open_side is not None
            and signal.side != self._open_side
        ):
            self._broker.close_position(self._open_position)
            assert self._open_entry_price is not None
            assert self._open_ts is not None
            trade = TradeRecord(
                side=self._open_side,
                entry_price=self._open_entry_price,
                exit_price=bar.close.value,
                volume=self._open_volume,
                contract_size=self._contract_size,
                open_ts=self._open_ts,
                close_ts=bar.timestamp,
                transaction_cost=self._cost_per_trade,
            )
            self._trades.append(trade)
            self._cum_pnl += trade.raw_pnl
            # BT1-02: update SimBroker equity so reconciliation can ratchet
            # peak_equity and fire the drawdown circuit (ADR-006).
            new_equity = Money(self._initial_balance.amount + self._cum_pnl, _USD)
            self._broker.update_equity(balance=new_equity, equity=new_equity)
            self._open_position = None
            self._open_side = None
            self._open_entry_price = None
            self._open_ts = None
            self._open_sl = None
            self._open_tp = None
            self._open_volume = Decimal("0.01")

        self._submit_entry(signal, bar, bar.close.value, daily_loss)

    def _submit_entry(self, signal: Signal, bar: Bar, price: Decimal, daily_loss: Money | None = None) -> None:
        # Dynamic position sizing: sizer(equity, entry_price, sl_price) -> lot Decimal
        if self._position_sizer is not None and signal.sl_price is not None:
            _curr_eq = self._initial_balance.amount + self._cum_pnl
            _lot_val = self._position_sizer(_curr_eq, price, signal.sl_price)
            lot_to_use = Quantity(max(Decimal("0.01"), _lot_val))
        else:
            lot_to_use = signal.requested_size or Quantity(Decimal("0.01"))

        if self._leverage is not None and not self._margin_covered(signal, price, lot_to_use.value):
            self._margin_rejects += 1
            return

        self._broker.set_fill_price(bar.instrument, price)
        # Submit entry through the full production TradingSystem (Risk + Execution).
        client_key = self._next_key()
        decision = self._system.submit_signal(
            account_id=_ACCOUNT_ID,
            signal=signal,
            requested_size=lot_to_use,
            intended_exposure=Money(price * lot_to_use.value, _USD),
            client_key=client_key,
            idempotency_tag=_TAG,
            realized_loss_today=self._compute_daily_loss() if daily_loss is None else daily_loss,
        )

        outcome = decision.outcome.value
        if outcome == "HALTED":
            self._halts += 1
        elif outcome == "REJECTED":
            self._rejects += 1
        elif outcome in ("APPROVED", "CONDITIONAL"):
            # Track open position for trade P&L
            positions = self._broker.all_positions()
            if positions:
                newest = positions[-1]
                self._open_position = newest.position_id
                self._open_side = signal.side
                self._open_entry_price = price
                self._open_ts = bar.timestamp
                self._open_sl = signal.sl_price
                self._open_tp = signal.tp_price
                self._open_volume = lot_to_use.value

        # Reconcile after each signal (catches lifecycle/state issues).
        recon = self._system.reconcile(_ACCOUNT_ID)
        if recon is ReconcileOutcome.ANOMALY:
            self._anomalies += 1

    def _margin_covered(self, signal: Signal, price: Decimal, lots: Decimal) -> bool:
        """Equity left at the stop must exceed the margin, so a broker stop-out can not come before the stop."""
        assert self._leverage is not None
        units = lots * self._contract_size
        loss = abs(price - signal.sl_price) * units if signal.sl_price is not None else Decimal(0)
        return price * units / self._leverage < self._initial_balance.amount + self._cum_pnl - loss

    def _fills_note(self) -> str:
        if self._fills.legacy:
            return "LEGACY (optimistic: no gap fill, no spread, no slippage)"
        if self._fills.spread == 0 and self._fills.slippage == 0:
            return "gap-honest, NO SPREAD / SLIPPAGE set"
        return f"gap-honest, spread {self._fills.spread}, slippage {self._fills.slippage}"

    def run(self) -> BacktestResult:
        engine = BarReplayEngine(self._clock, self._bars)
        engine.run(self._on_bar_legacy if self._fills.legacy else self._on_bar)
        if not self._fills.legacy and self._open_position is not None:
            last, out = self._bars[-1], Side.SELL if self._open_side is Side.BUY else Side.BUY
            self._close_position_at(last, self._fills.price(last.close.value, out), "END_OF_DATA")
        return BacktestResult(
            bars_processed=self._bar_count,
            signals_emitted=self._signal_count,
            trades=self._trades,
            reconcile_anomalies=self._anomalies,
            risk_halts=self._halts,
            risk_rejects=self._rejects,
            initial_balance=self._initial_balance,
            margin_rejects=self._margin_rejects,
            entries_beyond_stop=self._beyond_stop,
            fills_note=self._fills_note(),
        )
