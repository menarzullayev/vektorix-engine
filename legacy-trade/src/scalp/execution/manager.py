from __future__ import annotations

from datetime import datetime

from scalp.brokers.base import Broker, Position
from scalp.config.models import RiskConfig
from scalp.execution.magic import ICT_SCALPER_MAGIC_BASE
from scalp.monitoring.logger import get_logger

_log = get_logger("execution")


class PositionManager:
    def __init__(
        self,
        broker: Broker,
        risk_cfg: RiskConfig,
    ) -> None:
        self._broker = broker
        self._risk_cfg = risk_cfg

    def _our_positions(self) -> list[Position]:
        all_positions = self._broker.positions()
        return [p for p in all_positions if self._is_ours(p.magic)]

    @staticmethod
    def _is_ours(magic: int) -> bool:
        return ICT_SCALPER_MAGIC_BASE + 15 * 10 <= magic <= ICT_SCALPER_MAGIC_BASE + 15 * 10 + 10

    def _close(self, pos: Position, reason: str) -> None:
        try:
            result = self._broker.close_position(pos.ticket)
            _log.info(
                "Position closed | ticket={} | reason={} | retcode={}",
                pos.ticket,
                reason,
                result.retcode,
            )
        except Exception as exc:
            _log.warning("close_position failed for {}: {}", pos.ticket, exc)

    def friday_flatten_if_needed(self, now_utc: datetime) -> None:
        cfg = self._risk_cfg.time_exit
        if cfg.enforce_friday_cutoff and now_utc.weekday() == 4:
            h, m = cfg.friday_flatten_utc.split(":")
            if now_utc.hour > int(h) or (now_utc.hour == int(h) and now_utc.minute >= int(m)):
                for pos in self._our_positions():
                    self._close(pos, reason="friday_flatten")
                return

        if cfg.weekend_gap_protection and now_utc.weekday() == 4:
            h, m = cfg.weekend_flatten_utc.split(":")
            if now_utc.hour > int(h) or (now_utc.hour == int(h) and now_utc.minute >= int(m)):
                for pos in self._our_positions():
                    self._close(pos, reason="weekend_gap_protection")

    def open_position_count(self) -> int:
        return len(self._our_positions())
