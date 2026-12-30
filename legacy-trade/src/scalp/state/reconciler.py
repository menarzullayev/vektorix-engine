from __future__ import annotations

from datetime import datetime, timezone

from scalp.brokers.base import Broker
from scalp.execution.magic import ICT_SCALPER_MAGIC_BASE
from scalp.monitoring.logger import get_logger
from scalp.state.repository import Repository

_log = get_logger("state")


class Reconciler:
    def __init__(self, broker: Broker, repo: Repository) -> None:
        self._broker = broker
        self._repo = repo

    def reconcile_on_startup(self) -> None:
        _log.info("Reconciling state with broker (MT5 is source of truth)")
        broker_positions = self._broker.positions()
        ours = [p for p in broker_positions if self._is_ours(p.magic)]
        local_open = self._repo.get_open_positions()
        local_tickets = {row["ticket"]: row for row in local_open}
        broker_tickets = {p.ticket for p in ours}

        for p in ours:
            if p.ticket not in local_tickets:
                _log.warning(
                    "Broker has untracked position {} (magic={}); inserting into local DB",
                    p.ticket,
                    p.magic,
                )
                self._repo.insert_position(
                    ticket=p.ticket,
                    signal_id=f"recovered-{p.ticket}",
                    tier_index=self._tier_index(p.magic),
                    symbol=p.symbol,
                    side=p.side.value,
                    lot_size=p.volume,
                    entry_price=p.price_open,
                    sl_price=p.sl,
                    tp_price=p.tp,
                    magic=p.magic,
                    time_open=p.time_open,
                )

        for ticket, row in local_tickets.items():
            if ticket not in broker_tickets:
                _log.info(
                    "Local DB had open position {} but not at broker; marking closed",
                    ticket,
                )
                self._repo.close_position(ticket)
                self._repo.append_event(
                    timestamp=datetime.now(timezone.utc),
                    event_type="reconciler_closed_orphan",
                    payload={"ticket": ticket, "from_db": dict(row)},
                )

        _log.info(
            "Reconciliation complete | broker_positions={} | local_open_after={}",
            len(ours),
            len(self._repo.get_open_positions()),
        )

    @staticmethod
    def _is_ours(magic: int) -> bool:
        return ICT_SCALPER_MAGIC_BASE + 15 * 10 <= magic <= ICT_SCALPER_MAGIC_BASE + 15 * 10 + 10

    @staticmethod
    def _tier_index(magic: int) -> int:
        return magic - (ICT_SCALPER_MAGIC_BASE + 15 * 10)
