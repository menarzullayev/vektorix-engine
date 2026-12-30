"""F6 position sizing with small-account flags ($50 / $100). Fixed-fractional risk, lot floor, flags instead of rejection.

A trade that does not fit the account is FLAGGED, not dropped (owner decision 2026-12-30): ``MINLOT_OVER_RISK`` when the loss
at the minimum lot would exceed ``MINLOT_LOSS_MAX`` (2 %) of equity, ``COST_OVER_RISK`` when the round-trip cost exceeds
``COST_RISK_MAX`` (15 %) of the planned stop loss, ``MARGIN_OVER_50`` when margin takes more than half of equity.
``SKIPPED_SIZE`` happens only above the maximum lot or for a non-positive stop. Quote currency is USD for all three symbols.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MINLOT_LOSS_MAX = 0.02
COST_RISK_MAX = 0.15
MARGIN_MAX = 0.50
SINGLE_TRADE_LOSS_MAX = (
    0.03  # project hard cap: view (b) drops a trade whose loss at the minimum lot exceeds this
)


@dataclass(frozen=True)
class SymbolSpec:
    digits: int
    contract_size: float
    lot_min: float = 0.01
    lot_step: float = 0.01
    lot_max: float = 200.0
    leverage: float = 100.0

    @property
    def usd_per_point_lot(self) -> float:
        return self.contract_size * 10.0**-self.digits


@dataclass(frozen=True)
class Sizing:
    lots: float
    loss_at_stop_usd: float
    flags: tuple[str, ...]
    skipped: str | None = None


def size_trade(
    equity: float,
    risk: float,
    stop_points: int,
    cost_points: float,
    entry_price: float,
    spec: SymbolSpec,
) -> Sizing:
    """Lots for ``risk`` x ``equity`` at a stop ``stop_points`` away; ``cost_points`` = round-trip spread + slippage in points."""
    if equity <= 0 or not 0 < risk <= 0.03:
        raise ValueError("equity must be > 0 and risk in (0, 0.03]")
    if stop_points <= 0:
        return Sizing(0.0, 0.0, (), "SKIPPED_SIZE")
    per_lot = stop_points * spec.usd_per_point_lot
    raw = equity * risk / per_lot
    lots = math.floor(raw / spec.lot_step + 1e-9) * spec.lot_step
    flags: list[str] = []
    if lots < spec.lot_min - 1e-12:
        lots = spec.lot_min
        if lots * per_lot > MINLOT_LOSS_MAX * equity:
            flags.append("MINLOT_OVER_RISK")
    if lots > spec.lot_max:
        return Sizing(0.0, 0.0, (), "SKIPPED_SIZE")
    lots = round(lots, 8)
    loss = lots * per_lot
    if cost_points * spec.usd_per_point_lot * lots > COST_RISK_MAX * loss:
        flags.append("COST_OVER_RISK")
    if lots * spec.contract_size * entry_price / spec.leverage > MARGIN_MAX * equity:
        flags.append("MARGIN_OVER_50")
    return Sizing(lots, loss, tuple(flags))


def keep_in_view_b(s: Sizing, equity: float) -> bool:
    """View (b) of the $50 / $100 report: only trades whose stop loss stays within 3 % of equity (real-account feasible)."""
    return s.skipped is None and s.loss_at_stop_usd <= SINGLE_TRADE_LOSS_MAX * equity + 1e-9
