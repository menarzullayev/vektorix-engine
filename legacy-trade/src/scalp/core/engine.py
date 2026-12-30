from __future__ import annotations

import signal
import time as time_mod
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from scalp.brokers.base import Broker
from scalp.config.models import AppConfig
from scalp.core.clock import Clock
from scalp.core.events import ALL_TIMEFRAMES, Timeframe
from scalp.core.exceptions import KillSwitchActiveError
from scalp.core.scheduler import BarCloseScheduler, PeriodicScheduler
from scalp.data.store import MultiTimeframeStore
from scalp.monitoring.logger import get_logger


_log = get_logger("engine")

BarCallback = Callable[[Timeframe, object], None]
TickCallback = Callable[[object], None]
PeriodicCallback = Callable[[], None]


class Engine:
    def __init__(
        self,
        cfg: AppConfig,
        broker: Broker,
        store: MultiTimeframeStore,
        clock: Clock,
        kill_switch_path: Path,
    ) -> None:
        self._cfg = cfg
        self._broker = broker
        self._store = store
        self._clock = clock
        self._kill_switch_path = kill_switch_path
        self._running = False
        self._bar_scheduler = BarCloseScheduler(clock, ALL_TIMEFRAMES)
        self._periodic = PeriodicScheduler(clock)
        self._periodic.add(
            "heartbeat", cfg.broker.heartbeat.interval_seconds
        )
        self._periodic.add("status_log", 60.0)
        self._on_bar_callbacks: list[BarCallback] = []
        self._on_tick_callbacks: list[TickCallback] = []
        self._on_periodic_callbacks: dict[str, list[PeriodicCallback]] = {}

    def register_on_bar(self, callback: BarCallback) -> None:
        self._on_bar_callbacks.append(callback)

    def register_on_tick(self, callback: TickCallback) -> None:
        self._on_tick_callbacks.append(callback)

    def register_on_periodic(self, task_name: str, callback: PeriodicCallback) -> None:
        self._on_periodic_callbacks.setdefault(task_name, []).append(callback)

    def request_stop(self, *_) -> None:
        _log.info("Stop requested")
        self._running = False

    def _kill_switch_active(self) -> bool:
        return self._kill_switch_path.exists()

    def _refresh_timeframe(self, tf: Timeframe) -> None:
        capacity = getattr(self._cfg.strategy.store_capacity, tf.value)
        bars = self._broker.copy_rates(
            symbol=self._cfg.strategy.symbol,
            timeframe=tf,
            count=capacity,
        )
        self._store.replace(tf, bars)

    def warmup(self) -> None:
        _log.info("Warmup: fetching historical bars for all timeframes")
        for tf in ALL_TIMEFRAMES:
            self._refresh_timeframe(tf)
            count = self._store.size(tf)
            _log.info(f"  {tf.value}: {count} bars loaded")

    def run(self, poll_interval_ms: int = 50) -> None:
        self._running = True
        try:
            signal.signal(signal.SIGINT, self.request_stop)
        except (ValueError, AttributeError):
            pass

        _log.info("Engine starting")
        self.warmup()
        _log.info("Engine entering main loop")

        poll_seconds = poll_interval_ms / 1000.0
        while self._running:
            loop_start = time_mod.monotonic()
            try:
                self.tick_once()
            except KillSwitchActiveError:
                _log.warning("Kill switch active; pausing new entries")
            except Exception as exc:
                _log.exception("Engine iteration error: {}", exc)
            elapsed = time_mod.monotonic() - loop_start
            sleep_for = max(0.0, poll_seconds - elapsed)
            time_mod.sleep(sleep_for)

        _log.info("Engine stopped")

    def tick_once(self) -> None:
        now = self._clock.now_utc()

        tick = self._broker.last_tick(self._cfg.strategy.symbol)
        if tick is not None:
            for cb in self._on_tick_callbacks:
                cb(tick)

        closed = self._bar_scheduler.newly_closed(now)
        for tf in closed:
            self._refresh_timeframe(tf)
            bars = self._store.get(tf, n=1)
            if bars:
                for cb in self._on_bar_callbacks:
                    cb(tf, bars[-1])

        for task in self._periodic.due(now):
            for cb in self._on_periodic_callbacks.get(task, []):
                cb()
            if task == "status_log":
                self._log_status(now)

    def _log_status(self, now: datetime) -> None:
        sizes = {tf.value: self._store.size(tf) for tf in ALL_TIMEFRAMES}
        _log.debug("Status | now_utc={} | store={}", now.isoformat(), sizes)
