from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scalp.brokers.base import Broker, OrderSide, Position
from scalp.brokers.symbols import SymbolResolver
from scalp.config.models import AppConfig
from scalp.core.clock import Clock
from scalp.core.events import Timeframe
from scalp.data.store import MultiTimeframeStore
from scalp.execution.adaptive_exit import (
    AdaptiveExitEngine,
    ExitAction,
    PositionContext,
)
from scalp.execution.executor import Executor
from scalp.execution.magic import ICT_SCALPER_MAGIC_BASE
from scalp.execution.manager import PositionManager
from scalp.execution.monitor import PositionMonitor
from scalp.monitoring.logger import get_logger
from scalp.monitoring.telegram.channel import TelegramChannel
from scalp.monitoring.telegram.signal_formatter import (
    position_closed_message,
    signal_opened_message,
    signal_rejected_message,
)
from scalp.risk.adaptive_risk import AdaptiveRisk
from scalp.risk.filters.news import NewsCalendar
from scalp.risk.filters.news_fetcher import NewsAutoSync
from scalp.risk.policy import RiskPolicy
from scalp.state.reconciler import Reconciler
from scalp.state.repository import Repository
from scalp.strategy.ict.killzones import evaluate_killzones
from scalp.strategy.ict_scalper import ICTScalper
from scalp.strategy.signal import Signal
from scalp.strategy.time_edge import TimeOfDayEdge

_log = get_logger("live")


class ScalpRunner:
    def __init__(
        self,
        cfg: AppConfig,
        broker: Broker,
        store: MultiTimeframeStore,
        clock: Clock,
        resolver: SymbolResolver,
        kill_switch_path: Path,
        project_root: Path,
        telegram_channel: TelegramChannel | None,
    ) -> None:
        self._cfg = cfg
        self._broker = broker
        self._store = store
        self._clock = clock
        self._resolver = resolver
        self._kill_switch = kill_switch_path
        self._channel = telegram_channel

        self._repo = Repository(project_root / "data" / "state.sqlite")
        self._adaptive = AdaptiveRisk(
            cfg.risk.adaptive_risk_table, project_root / "data" / "risk_state.json"
        )
        self._news = NewsCalendar()
        self._news_sync = NewsAutoSync(self._news, cfg.news_filter)
        self._reconciler = Reconciler(broker, self._repo)
        self._reconciler.reconcile_on_startup()

        self._scalper = ICTScalper(
            cfg=cfg.strategy,
            clock=clock,
            resolver=resolver,
            sl_target_usd=cfg.risk.stop_loss.target_price_move_usd,
            sl_floor_usd=cfg.risk.stop_loss.floor_price_move_usd,
            sl_ceiling_usd=cfg.risk.stop_loss.ceiling_price_move_usd,
            tp_targets_usd=cfg.risk.take_profit.tier_targets_usd,
        )
        self._risk_policy = RiskPolicy(
            cfg=cfg.risk,
            broker=broker,
            resolver=resolver,
            clock=clock,
            adaptive=self._adaptive,
            news=self._news,
            kill_switch_path=kill_switch_path,
            symbol=cfg.strategy.symbol,
            repository=self._repo,
        )
        self._executor = Executor(
            broker=broker,
            resolver=resolver,
            order_cfg=cfg.broker.order,
        )
        self._position_manager = PositionManager(
            broker=broker,
            risk_cfg=cfg.risk,
        )
        self._position_monitor = PositionMonitor(broker)
        self._position_monitor.initial_snapshot()
        self._time_edge = TimeOfDayEdge(self._repo)
        self._adaptive_exit = AdaptiveExitEngine(cfg.risk.adaptive_exit)
        self._mfe_tracker: dict[int, float] = {}
        self._mae_tracker: dict[int, float] = {}

        self._last_daily_summary_date: str | None = None
        self._daily_summary_hhmm = cfg.telegram.channel_alerts.daily_summary_utc

    async def on_m15_bar_close(self, now_utc: datetime) -> None:
        self._scalper.update_pois(self._store, now_utc)
        stats = self._scalper.poi_tracker.stats()
        _log.info(
            "POI tracker | total={} active={} (long={}, short={}) mitigated={}",
            stats["total"],
            stats["active"],
            stats["active_long"],
            stats["active_short"],
            stats["mitigated"],
        )

    async def evaluate_taps(self, current_price: float, now_utc: datetime) -> None:
        in_killzone = evaluate_killzones(
            now_utc,
            self._clock,
            self._cfg.strategy.killzones,
            self._cfg.strategy.silver_bullet_windows,
        ).in_any
        if not in_killzone:
            return

        signals = self._scalper.evaluate_all_taps(self._store, current_price, now_utc)
        if signals:
            _log.info(
                "🎯 Generated {} signal(s) at price {:.2f}",
                len(signals),
                current_price,
            )
        for signal in signals:
            await self._handle_signal(signal, now_utc, in_killzone)

    async def _handle_signal(self, signal: Signal, now_utc: datetime, in_killzone: bool) -> None:
        dead, dead_reason = self._time_edge.is_dead_slot(now_utc.hour, now_utc.weekday())
        if dead:
            self._repo.insert_signal(
                signal_id=signal.signal_id,
                timestamp=signal.timestamp,
                symbol=signal.symbol,
                direction=signal.direction.value,
                entry_price=signal.entry_price,
                sl_price=signal.sl_price,
                tp_prices=signal.tp_prices,
                tier=signal.tier.value,
                confluence_score=signal.confluence_score,
                confluence_max=signal.confluence_max,
                confluence_breakdown=signal.confluence_breakdown,
                setup_type=signal.setup_type,
                reason=signal.reason,
                htf_bias=signal.htf_bias,
                killzone=signal.killzone,
                in_silver_bullet=signal.in_silver_bullet,
                accepted=False,
                rejection_reason=dead_reason,
            )
            _log.info("Signal rejected | {} | {}", signal.direction.value, dead_reason)
            return

        existing = self._position_manager.open_position_count()
        exposure = self._compute_current_exposure_pct()
        decision = self._risk_policy.evaluate(
            signal,
            now_utc,
            in_killzone=in_killzone,
            existing_positions=existing,
            current_exposure_pct=exposure,
        )

        self._repo.insert_signal(
            signal_id=signal.signal_id,
            timestamp=signal.timestamp,
            symbol=signal.symbol,
            direction=signal.direction.value,
            entry_price=signal.entry_price,
            sl_price=signal.sl_price,
            tp_prices=signal.tp_prices,
            tier=signal.tier.value,
            confluence_score=signal.confluence_score,
            confluence_max=signal.confluence_max,
            confluence_breakdown=signal.confluence_breakdown,
            setup_type=signal.setup_type,
            reason=signal.reason,
            htf_bias=signal.htf_bias,
            killzone=signal.killzone,
            in_silver_bullet=signal.in_silver_bullet,
            accepted=decision.approved,
            rejection_reason=decision.rejected_reason,
        )

        if not decision.approved:
            _log.info(
                "Signal rejected | {} {} | {}",
                signal.direction.value.upper(),
                signal.tier.value,
                decision.rejected_reason,
            )
            return

        result = self._executor.execute(decision)
        if not result.success:
            _log.warning(
                "Execution failed for {} | errors={}", signal.signal_id, result.errors
            )
            return

        try:
            account = self._broker.account_info()
        except Exception:
            account = None

        for pos in result.positions:
            self._repo.insert_position(
                ticket=pos.ticket,
                signal_id=pos.signal_id,
                tier_index=pos.tier_index,
                symbol=signal.symbol,
                side=signal.direction.value,
                lot_size=pos.lot_size,
                entry_price=pos.entry_price,
                sl_price=pos.sl_price,
                tp_price=pos.tp_price,
                magic=pos.magic,
                time_open=now_utc,
            )

        if self._channel is not None and self._channel.enabled and account is not None:
            await self._channel.send(
                signal_opened_message(
                    decision=decision,
                    positions=result.positions,
                    account_equity=account.equity,
                    account_currency=account.currency,
                )
            )

    def _compute_current_exposure_pct(self) -> float:
        try:
            account = self._broker.account_info()
            positions = self._position_manager._our_positions()
        except Exception:
            return 0.0
        if account.equity <= 0:
            return 0.0
        gross_exposure_usd = sum(
            abs(p.price_open - (p.sl or p.price_open)) * p.volume * 100.0 for p in positions
        )
        return gross_exposure_usd / account.equity

    async def on_tick(self, now_utc: datetime) -> None:
        await self._apply_adaptive_exits(now_utc)
        self._position_manager.friday_flatten_if_needed(now_utc)
        closed_tickets = self._position_monitor.detect_closures()
        if closed_tickets:
            await self._handle_closed(closed_tickets, now_utc)

    async def _apply_adaptive_exits(self, now_utc: datetime) -> None:
        positions = self._our_positions()
        if not positions:
            return

        m1_bars = self._store.get(Timeframe.M1)
        m5_bars = self._store.get(Timeframe.M5)

        try:
            tick = self._broker.last_tick(self._cfg.strategy.symbol)
        except Exception:
            tick = None
        if tick is None:
            return
        current_price = (tick.bid + tick.ask) / 2.0

        for pos in positions:
            self._update_mfe_mae(pos, current_price)
            origin_tf = self._origin_tf_for_ticket(pos.ticket)
            ctx = PositionContext(
                position=pos,
                tier_index=self._tier_index_from_magic(pos.magic),
                origin_tf=origin_tf,
                current_price=current_price,
                entry_time=pos.time_open,
                initial_sl=pos.sl or pos.price_open,
                mfe_pct=self._mfe_tracker.get(pos.ticket, 0.0),
                mae_pct=self._mae_tracker.get(pos.ticket, 0.0),
            )
            decision = self._adaptive_exit.decide(
                ctx=ctx,
                now_utc=now_utc,
                m1_bars=m1_bars,
                m5_bars=m5_bars,
            )
            await self._apply_exit_decision(pos, decision, now_utc)

    async def _apply_exit_decision(
        self, pos: Position, decision, now_utc: datetime
    ) -> None:
        if decision.action == ExitAction.HOLD:
            return
        if decision.action in (ExitAction.MOVE_SL_TO_BE, ExitAction.TRAIL_SL):
            if decision.new_sl is None:
                return
            try:
                self._broker.modify_position(pos.ticket, sl=decision.new_sl, tp=pos.tp)
                _log.info(
                    "Adaptive SL move | ticket={} | new_sl={} | reason={}",
                    pos.ticket,
                    decision.new_sl,
                    decision.reason,
                )
            except Exception as exc:
                _log.warning("Adaptive modify_sl failed for {}: {}", pos.ticket, exc)
            return
        if decision.action == ExitAction.FULL_CLOSE:
            try:
                self._broker.close_position(pos.ticket)
                _log.info(
                    "Adaptive close | ticket={} | reason={}",
                    pos.ticket,
                    decision.reason,
                )
            except Exception as exc:
                _log.warning("Adaptive close failed for {}: {}", pos.ticket, exc)

    def _update_mfe_mae(self, pos: Position, current_price: float) -> None:
        if pos.sl is None:
            return
        if pos.side == OrderSide.BUY:
            risk = pos.price_open - pos.sl
            if risk <= 0:
                return
            unrealized = (current_price - pos.price_open) / risk
        else:
            risk = pos.sl - pos.price_open
            if risk <= 0:
                return
            unrealized = (pos.price_open - current_price) / risk
        prev_mfe = self._mfe_tracker.get(pos.ticket, 0.0)
        prev_mae = self._mae_tracker.get(pos.ticket, 0.0)
        self._mfe_tracker[pos.ticket] = max(prev_mfe, unrealized)
        self._mae_tracker[pos.ticket] = min(prev_mae, unrealized)

    def _origin_tf_for_ticket(self, ticket: int) -> Timeframe:
        row = self._repo.get_position(ticket)
        if row is None:
            return Timeframe.M15
        signal_row = self._lookup_signal(row["signal_id"])
        if signal_row is None:
            return Timeframe.M15
        setup_type = signal_row.get("setup_type", "")
        if setup_type.startswith("M1_"):
            return Timeframe.M1
        if setup_type.startswith("M5_"):
            return Timeframe.M5
        return Timeframe.M15

    def _lookup_signal(self, signal_id: str) -> dict | None:
        with self._repo._connect() as conn:
            cur = conn.execute(
                "SELECT setup_type FROM signals WHERE signal_id=?", (signal_id,)
            )
            row = cur.fetchone()
            if row is None:
                return None
            return {"setup_type": row["setup_type"]}

    def _our_positions(self) -> list[Position]:
        all_positions = self._broker.positions()
        return [
            p
            for p in all_positions
            if ICT_SCALPER_MAGIC_BASE + 15 * 10 <= p.magic <= ICT_SCALPER_MAGIC_BASE + 15 * 10 + 10
        ]

    @staticmethod
    def _tier_index_from_magic(magic: int) -> int:
        return magic - (ICT_SCALPER_MAGIC_BASE + 15 * 10)

    async def _handle_closed(self, tickets: list[int], now_utc: datetime) -> None:
        for ticket in tickets:
            row = self._repo.get_position(ticket)
            if row is None:
                continue
            mt5_history = self._fetch_history_for(ticket, now_utc)
            if mt5_history is None:
                continue

            won = mt5_history["profit"] > 0
            self._repo.insert_trade_record(
                ticket=ticket,
                signal_id=row["signal_id"],
                tier_index=row["tier_index"],
                symbol=row["symbol"],
                side=row["side"],
                lot_size=row["lot_size"],
                entry_price=row["entry_price"],
                exit_price=mt5_history["price"],
                sl_price=row["sl_price"],
                tp_price=row["tp_price"],
                profit=mt5_history["profit"],
                swap=mt5_history["swap"],
                commission=mt5_history["commission"],
                magic=row["magic"],
                time_open=datetime.fromisoformat(row["time_open"]),
                time_close=now_utc,
                won=won,
            )
            self._repo.close_position(ticket)
            self._adaptive.record_outcome(won)

            if self._channel is not None and self._channel.enabled:
                duration = int(
                    (now_utc - datetime.fromisoformat(row["time_open"])).total_seconds()
                )
                stats = self._adaptive.stats()
                await self._channel.send(
                    position_closed_message(
                        ticket=ticket,
                        tier_index=row["tier_index"],
                        symbol=row["symbol"],
                        side=row["side"],
                        profit=mt5_history["profit"],
                        entry_price=row["entry_price"],
                        exit_price=mt5_history["price"],
                        duration_seconds=duration,
                        rolling_wr=stats["rolling_wr"],
                        total_trades=stats["total_trades"],
                    )
                )

    def _fetch_history_for(self, ticket: int, now_utc: datetime) -> dict[str, Any] | None:
        try:
            import MetaTrader5 as mt5
        except ImportError:
            return None
        deals = mt5.history_deals_get(position=ticket)
        if not deals:
            return None
        close_deal = max(deals, key=lambda d: d.time)
        return {
            "price": close_deal.price,
            "profit": close_deal.profit,
            "swap": getattr(close_deal, "swap", 0.0),
            "commission": getattr(close_deal, "commission", 0.0),
        }

    async def maybe_send_daily_summary(self, now_utc: datetime) -> None:
        if self._channel is None or not self._channel.enabled:
            return
        target_h, target_m = (int(x) for x in self._daily_summary_hhmm.split(":"))
        if now_utc.hour != target_h or now_utc.minute != target_m:
            return
        date_str = now_utc.strftime("%Y-%m-%d")
        if self._last_daily_summary_date == date_str:
            return
        self._last_daily_summary_date = date_str
        today_start = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)
        trades_rows = self._repo.trade_records_since(today_start.isoformat())
        trades = len(trades_rows)
        wins = sum(1 for r in trades_rows if r["won"])
        losses = trades - wins
        gross_profit = sum(r["profit"] for r in trades_rows if r["profit"] > 0)
        gross_loss = sum(r["profit"] for r in trades_rows if r["profit"] <= 0)
        net = gross_profit + gross_loss
        try:
            account = self._broker.account_info()
            equity = account.equity
        except Exception:
            equity = 0.0
        stats = self._adaptive.stats()
        from scalp.monitoring.telegram.signal_formatter import daily_summary_message

        await self._channel.send(
            daily_summary_message(
                date_str=date_str,
                trades=trades,
                wins=wins,
                losses=losses,
                net_profit=net,
                gross_profit=gross_profit,
                gross_loss=gross_loss,
                current_equity=equity,
                rolling_wr=stats["rolling_wr"],
                current_risk_pct=self._adaptive.current_risk_pct(),
            )
        )

    def refresh_news(self) -> int:
        if not self._news_sync.enabled:
            return 0
        try:
            return self._news_sync.refresh()
        except Exception as exc:
            _log.warning("News refresh failed: {}", exc)
            return 0

    def snapshot_equity(self, now_utc: datetime) -> None:
        try:
            account = self._broker.account_info()
        except Exception:
            return
        self._repo.insert_equity_snapshot(
            timestamp=now_utc,
            balance=account.balance,
            equity=account.equity,
            margin=account.margin,
            margin_free=account.margin_free,
        )
