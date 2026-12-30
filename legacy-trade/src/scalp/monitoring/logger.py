from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from loguru import logger

from scalp.config.models import LoggingConfig


_DEFAULT_FORMAT = (
    "{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | "
    "{name}:{function}:{line} - {message}"
)


def _make_filter(name: str) -> Any:
    def _filter(record: dict[str, Any]) -> bool:
        return record["extra"].get("channel") == name

    return _filter


def setup_logging(cfg: LoggingConfig, project_root: Path | None = None) -> None:
    if project_root is None:
        project_root = Path(__file__).resolve().parents[3]

    logger.remove()

    if cfg.console.enabled:
        logger.add(
            sys.stderr,
            level=cfg.console.level,
            colorize=cfg.console.colorize,
            format=cfg.console.format,
            backtrace=False,
            diagnose=False,
        )

    for sink_name, sink_cfg in cfg.sinks.items():
        sink_path = project_root / sink_cfg.path
        sink_path.parent.mkdir(parents=True, exist_ok=True)

        kwargs: dict[str, Any] = {
            "sink": str(sink_path),
            "level": sink_cfg.level,
            "rotation": sink_cfg.rotation,
            "retention": sink_cfg.retention,
            "format": sink_cfg.format or _DEFAULT_FORMAT,
            "enqueue": True,
            "backtrace": sink_cfg.backtrace,
            "diagnose": sink_cfg.diagnose,
            "serialize": sink_cfg.serialize,
        }
        if sink_cfg.compression:
            kwargs["compression"] = sink_cfg.compression
        if sink_cfg.filter:
            kwargs["filter"] = _make_filter(sink_cfg.filter)
        logger.add(**kwargs)

    logger.info("Logging initialized | sinks={}", list(cfg.sinks.keys()))


def get_logger(channel: str | None = None) -> Any:
    if channel:
        return logger.bind(channel=channel)
    return logger
