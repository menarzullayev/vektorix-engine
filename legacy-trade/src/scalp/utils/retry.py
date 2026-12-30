from __future__ import annotations

import functools
import time
from collections.abc import Callable
from typing import TypeVar

from scalp.monitoring.logger import get_logger

_log = get_logger("utils")
T = TypeVar("T")


def retry(
    attempts: int = 3,
    delay_seconds: float = 1.0,
    backoff: float = 2.0,
    max_delay_seconds: float = 30.0,
    exceptions: tuple[type[BaseException], ...] = (Exception,),
) -> Callable[[Callable[..., T]], Callable[..., T]]:
    def decorator(fn: Callable[..., T]) -> Callable[..., T]:
        @functools.wraps(fn)
        def wrapper(*args: object, **kwargs: object) -> T:
            current_delay = delay_seconds
            last_exc: BaseException | None = None
            for attempt in range(1, attempts + 1):
                try:
                    return fn(*args, **kwargs)
                except exceptions as exc:
                    last_exc = exc
                    if attempt == attempts:
                        break
                    _log.warning(
                        "{} failed (attempt {}/{}): {} | retry in {}s",
                        fn.__name__,
                        attempt,
                        attempts,
                        exc,
                        current_delay,
                    )
                    time.sleep(current_delay)
                    current_delay = min(current_delay * backoff, max_delay_seconds)
            assert last_exc is not None
            raise last_exc
        return wrapper
    return decorator
