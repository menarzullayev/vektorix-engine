from __future__ import annotations

import argparse
import asyncio
import signal as _signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from scalp.brokers.mt5_broker import MT5Broker
from scalp.brokers.symbols import SymbolResolver
from scalp.config.loader import load_app_config
from scalp.config.secrets import load_secrets
from scalp.core.clock import Clock
from scalp.core.events import ALL_TIMEFRAMES, Timeframe
from scalp.core.scheduler import BarCloseScheduler, PeriodicScheduler
from scalp.data.store import MultiTimeframeStore
from scalp.modes.live import ScalpRunner
from scalp.monitoring.logger import get_logger, setup_logging
from scalp.monitoring.telegram.bot import BotContext, TelegramBot
from scalp.monitoring.telegram.channel import TelegramChannel
from scalp.monitoring.telegram.formatters import (
    boot_message,
    heartbeat_message,
    shutdown_message,
)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="scalp", description="Scalp trading bot")
    sub = parser.add_subparsers(dest="command", required=True)

    connect = sub.add_parser("connect", help="Connect to MT5 and run main loop")
    connect.add_argument("--broker", default="exness_demo")
    connect.add_argument(
        "--duration-seconds",
        type=int,
        default=0,
        help="Run for N seconds then exit (0 = run forever)",
    )
    connect.add_argument(
        "--no-telegram", action="store_true", help="Disable Telegram for this run"
    )
    connect.add_argument(
        "--paper", action="store_true", help="Paper mode: signals logged, orders not placed"
    )

    return parser.parse_args()


def _project_root() -> Path:
    return Path(__file__).resolve().parents[2]


async def _run_async(args: argparse.Namespace) -> int:
    secrets = load_secrets()
    cfg = load_app_config(broker_name=args.broker)
    setup_logging(cfg.logging, project_root=_project_root())
    log = get_logger("main")

    log.info("=" * 60)
    log.info("Scalp bot starting | broker={} | symbol={}", args.broker, cfg.strategy.symbol)
    log.info("=" * 60)

    clock = Clock(
        broker_timezone=cfg.broker.server_timezone,
        broker_dst_aware=cfg.broker.server_dst_aware,
    )
    resolver = SymbolResolver(cfg.symbols, broker_name=args.broker)
    broker = MT5Broker(cfg=cfg.broker, secrets=secrets, resolver=resolver, clock=clock)
    store = MultiTimeframeStore(capacity=cfg.strategy.store_capacity)
    kill_switch = _project_root() / cfg.risk.safety.kill_switch_file

    telegram_channel: TelegramChannel | None = None
    telegram_bot: TelegramBot | None = None
    if cfg.telegram.enabled and not args.no_telegram and secrets.telegram_bot_token is not None:
        telegram_channel = TelegramChannel(cfg=cfg.telegram, secrets=secrets)
        telegram_bot = TelegramBot(
            cfg=cfg.telegram,
            secrets=secrets,
            bot_context=BotContext(
                broker=broker, kill_switch_path=kill_switch, symbol=cfg.strategy.symbol
            ),
        )

    try:
        broker.connect()
        broker.select_symbol(cfg.strategy.symbol)
        account = broker.account_info()
        log.info(
            "Account ready | login={} | balance=${:,.2f} {} | server={}",
            account.login,
            account.balance,
            account.currency,
            account.server,
        )
    except Exception as exc:
        log.exception("Startup failed: {}", exc)
        return 1

    log.info("Fetching historical bars for all 7 timeframes...")
    for tf in ALL_TIMEFRAMES:
        capacity = getattr(cfg.strategy.store_capacity, tf.value)
        bars = broker.copy_rates(cfg.strategy.symbol, tf, capacity)
        store.replace(tf, bars)
        log.info("  {}: {} bars loaded", tf.value, store.size(tf))

    runner = ScalpRunner(
        cfg=cfg,
        broker=broker,
        store=store,
        clock=clock,
        resolver=resolver,
        kill_switch_path=kill_switch,
        project_root=_project_root(),
        telegram_channel=telegram_channel,
    )

    timeframes_loaded = {tf.value: store.size(tf) for tf in ALL_TIMEFRAMES}

    if telegram_bot is not None:
        await telegram_bot.start()
    if telegram_channel is not None:
        await telegram_channel.send(
            boot_message(
                broker_name=args.broker,
                account_login=account.login,
                balance=account.balance,
                currency=account.currency,
                symbol=cfg.strategy.symbol,
                timeframes_loaded=timeframes_loaded,
            )
        )

    initial_news_loaded = runner.refresh_news()
    log.info("News calendar initialized | events loaded: {}", initial_news_loaded)

    log.info("Initializing POI tracker from historical bars...")
    await runner.on_m15_bar_close(clock.now_utc())
    poi_stats = runner._scalper.poi_tracker.stats()
    log.info(
        "POI tracker ready | active={} (long={}, short={}) | mitigated={}",
        poi_stats["active"],
        poi_stats["active_long"],
        poi_stats["active_short"],
        poi_stats["mitigated"],
    )

    bar_scheduler = BarCloseScheduler(clock, ALL_TIMEFRAMES)
    periodic = PeriodicScheduler(clock)
    periodic.add("heartbeat", 3600.0)
    periodic.add("equity_snapshot", 60.0)
    periodic.add("status_log", 15.0)
    periodic.add("daily_summary_check", 60.0)
    periodic.add("manage_positions", 5.0)
    periodic.add("evaluate_taps", 2.0)
    periodic.add("news_refresh", 4 * 3600.0)

    stop_event = asyncio.Event()

    def _request_stop(*_: object) -> None:
        log.info("Shutdown signal received")
        stop_event.set()

    loop = asyncio.get_running_loop()
    try:
        loop.add_signal_handler(_signal.SIGINT, _request_stop)
        loop.add_signal_handler(_signal.SIGTERM, _request_stop)
    except (NotImplementedError, AttributeError):
        _signal.signal(_signal.SIGINT, lambda *_: stop_event.set())

    if args.paper:
        log.warning("PAPER MODE: signals will be logged but orders WILL NOT be placed (live mode forced for real run)")

    log.info("Entering main loop")
    start_ts = time.monotonic()

    try:
        while not stop_event.is_set():
            now_utc = clock.now_utc()

            closed_tfs = bar_scheduler.newly_closed(now_utc)
            for tf in closed_tfs:
                capacity = getattr(cfg.strategy.store_capacity, tf.value)
                bars = broker.copy_rates(cfg.strategy.symbol, tf, capacity)
                store.replace(tf, bars)
                if tf == Timeframe.M15:
                    await runner.on_m15_bar_close(now_utc)

            for task in periodic.due(now_utc):
                if task == "heartbeat":
                    try:
                        acct = broker.account_info()
                        positions = broker.positions()
                        if telegram_channel and cfg.telegram.heartbeat.send_hourly_to_chat:
                            await telegram_channel.send(
                                heartbeat_message(acct.equity, acct.currency, len(positions))
                            )
                    except Exception as exc:
                        log.warning("Heartbeat error: {}", exc)
                elif task == "equity_snapshot":
                    runner.snapshot_equity(now_utc)
                elif task == "manage_positions":
                    await runner.on_tick(now_utc)
                elif task == "evaluate_taps":
                    try:
                        tick = broker.last_tick(cfg.strategy.symbol)
                    except Exception:
                        tick = None
                    if tick is not None:
                        mid_price = (tick.bid + tick.ask) / 2.0
                        await runner.evaluate_taps(mid_price, now_utc)
                elif task == "daily_summary_check":
                    await runner.maybe_send_daily_summary(now_utc)
                elif task == "news_refresh":
                    refreshed = runner.refresh_news()
                    log.info("News refreshed: {} events", refreshed)
                elif task == "status_log":
                    poi_stats = runner._scalper.poi_tracker.stats()
                    from scalp.strategy.ict.killzones import evaluate_killzones
                    from scalp.strategy.ict.structure import current_bias as _cb
                    from scalp.strategy.ict.structure import detect_structure_events as _dse
                    from scalp.strategy.ict.structure import find_swings as _fs
                    kz_status = evaluate_killzones(
                        now_utc,
                        clock,
                        runner._cfg.strategy.killzones,
                        runner._cfg.strategy.silver_bullet_windows,
                    )
                    h4 = store.get(Timeframe.H4)
                    h4_bias_str = "unknown"
                    if len(h4) > 20:
                        sw = _fs(h4, n=3)
                        ev = _dse(h4, sw, displacement_threshold=0)
                        h4_bias_str = _cb(ev) or "unknown"
                    m15_bars_local = store.get(Timeframe.M15)
                    m15_bias_str = "unknown"
                    if len(m15_bars_local) > 20:
                        sw15 = _fs(m15_bars_local, n=3)
                        ev15 = _dse(m15_bars_local, sw15, displacement_threshold=0)
                        m15_bias_str = _cb(ev15) or "unknown"
                    try:
                        tick = broker.last_tick(cfg.strategy.symbol)
                        if tick:
                            mid = (tick.bid + tick.ask) / 2
                            spread = tick.ask - tick.bid
                            dist, nearest = runner._scalper.poi_tracker.nearest_poi(mid)
                            if nearest:
                                nearest_str = (
                                    f"{nearest.direction.value[:1].upper()}/{nearest.kind.value}/{nearest.origin_tf.value} "
                                    f"[{nearest.zone_low:.2f}-{nearest.zone_high:.2f}] "
                                    f"d=${dist:.2f}"
                                )
                            else:
                                nearest_str = "none"
                        else:
                            mid = 0.0
                            spread = 0.0
                            nearest_str = "no tick"
                    except Exception:
                        mid = 0.0
                        spread = 0.0
                        nearest_str = "err"
                    log.info(
                        "Status | px={:.2f} sp=${:.2f} H4={} M15={} | POIs={} (L{}/S{}) | KZ={} SB={} | nearest: {}",
                        mid,
                        spread,
                        h4_bias_str,
                        m15_bias_str,
                        poi_stats["active"],
                        poi_stats["active_long"],
                        poi_stats["active_short"],
                        kz_status.active_zone_name or "none",
                        kz_status.in_silver_bullet,
                        nearest_str,
                    )
                    rejects = runner._scalper.get_reject_counts()
                    if rejects:
                        top = sorted(rejects.items(), key=lambda x: -x[1])[:5]
                        funnel = " | ".join(f"{k}={v}" for k, v in top)
                        log.info("Signal funnel (last minute) | {}", funnel)
                        runner._scalper.reset_reject_counts()

            now_mono = time.monotonic()
            if args.duration_seconds > 0 and (now_mono - start_ts) >= args.duration_seconds:
                log.info("Duration reached, exiting")
                stop_event.set()
                break

            await asyncio.sleep(0.5)
    finally:
        log.info("Shutting down")
        if telegram_channel is not None:
            try:
                await telegram_channel.send(shutdown_message("normal shutdown"))
            except Exception as exc:
                log.warning("Final telegram send failed: {}", exc)
        if telegram_bot is not None:
            try:
                await telegram_bot.stop()
            except Exception as exc:
                log.warning("Telegram bot stop failed: {}", exc)
        broker.disconnect()
        log.info("Bot stopped cleanly")

    return 0


def main() -> int:
    args = _parse_args()
    if args.command == "connect":
        return asyncio.run(_run_async(args))
    print(f"Unknown command: {args.command}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
