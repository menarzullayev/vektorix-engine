from __future__ import annotations

import time
from collections.abc import Callable
from typing import TypeVar

from scalp.config.models import BrokerReconnectConfig
from scalp.monitoring.logger import get_logger

_log = get_logger("broker")
T = TypeVar("T")


class ReconnectPolicy:
    def __init__(self, cfg: BrokerReconnectConfig) -> None:
        self._cfg = cfg

    def execute(
        self,
        action: Callable[[], T],
        on_failure: Callable[[Exception], None] | None = None,
    ) -> T:
        delay = self._cfg.initial_delay_seconds
        attempts = 0
        last_exc: Exception | None = None
        while self._cfg.max_attempts < 0 or attempts < self._cfg.max_attempts:
            try:
                return action()
            except Exception as exc:
                last_exc = exc
                attempts += 1
                if on_failure:
                    on_failure(exc)
                _log.warning(
                    "Action failed (attempt {}): {} | sleeping {}s",
                    attempts,
                    exc,
                    delay,
                )
                time.sleep(delay)
                delay = min(delay * self._cfg.backoff_multiplier, self._cfg.max_delay_seconds)
        raise RuntimeError(
            f"Max reconnect attempts ({self._cfg.max_attempts}) exceeded; "
            f"last error: {last_exc}"
        )
