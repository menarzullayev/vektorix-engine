from __future__ import annotations

from dataclasses import dataclass

from scalp.brokers.base import Broker, OrderRequest, OrderResult, OrderSide, OrderType
from scalp.brokers.symbols import SymbolResolver
from scalp.config.models import BrokerOrderConfig
from scalp.execution.magic import magic_for_tier
from scalp.monitoring.logger import get_logger
from scalp.risk.policy import RiskDecision
from scalp.strategy.signal import SignalDirection

_log = get_logger("execution")


@dataclass(slots=True)
class ExecutedPosition:
    signal_id: str
    tier_index: int
    ticket: int
    lot_size: float
    entry_price: float
    sl_price: float
    tp_price: float
    magic: int


@dataclass(slots=True)
class ExecutionResult:
    success: bool
    positions: list[ExecutedPosition]
    errors: list[str]


class Executor:
    def __init__(
        self,
        broker: Broker,
        resolver: SymbolResolver,
        order_cfg: BrokerOrderConfig,
    ) -> None:
        self._broker = broker
        self._resolver = resolver
        self._order_cfg = order_cfg

    def execute(self, decision: RiskDecision) -> ExecutionResult:
        if not decision.approved or decision.signal is None or decision.sizing is None:
            return ExecutionResult(success=False, positions=[], errors=["decision not approved"])

        signal = decision.signal
        spec = self._resolver.resolve("xauusd")
        lot = self._resolver.round_lot("xauusd", decision.sizing.lot_size)
        if lot < spec.min_lot:
            return ExecutionResult(
                success=False,
                positions=[],
                errors=[f"lot {lot} below min {spec.min_lot}"],
            )

        side = OrderSide.BUY if signal.direction == SignalDirection.LONG else OrderSide.SELL
        tp_price = signal.tp_prices[0] if signal.tp_prices else None

        request = OrderRequest(
            symbol=spec.broker_symbol,
            side=side,
            order_type=OrderType.MARKET,
            volume=lot,
            price=None,
            sl=signal.sl_price,
            tp=tp_price,
            deviation_points=self._order_cfg.deviation_points,
            magic=magic_for_tier(0),
            comment=f"{self._order_cfg.comment_prefix}-{signal.signal_id}",
        )

        try:
            result: OrderResult = self._broker.send_order(request)
        except Exception as exc:
            _log.exception("Order send failed: {}", exc)
            return ExecutionResult(
                success=False,
                positions=[],
                errors=[f"send_order exception: {exc}"],
            )

        if not result.success or result.ticket is None:
            _log.warning(
                "Order rejected | retcode={} | comment={}",
                result.retcode,
                result.comment,
            )
            return ExecutionResult(
                success=False,
                positions=[],
                errors=[f"retcode={result.retcode} {result.comment}"],
            )

        position = ExecutedPosition(
            signal_id=signal.signal_id,
            tier_index=0,
            ticket=result.ticket,
            lot_size=lot,
            entry_price=result.price or signal.entry_price,
            sl_price=signal.sl_price,
            tp_price=tp_price or 0.0,
            magic=request.magic,
        )
        _log.info(
            "Position opened | ticket={} | lots={} | entry={} | sl={} | tp={}",
            result.ticket,
            lot,
            result.price,
            signal.sl_price,
            tp_price,
        )
        return ExecutionResult(success=True, positions=[position], errors=[])
