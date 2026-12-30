"""RiskPolicy — the stateless risk Domain Service (E3, the strategy↔capital seam).

A pure function over an AccountSnapshot + RiskParameters + per-order RiskInputs.
It holds NO state (the durable risk state — exposure, peak_equity, circuits —
lives on the Account, ADR-006). It is the single gate every new entry passes
through; it cannot be bypassed (DL-006 capital-preservation-first).

Evaluation order is capital-preservation-first — the cheapest, most protective
checks block first:

1. connection not trading-ready → HALTED (I-017; no decision on a stale snapshot);
2. drawdown circuit open → HALTED (ADR-006);
3. daily-loss circuit open → HALTED (DL);
4. margin below floor → REJECTED (I-009);
5. exposure cap would be exceeded → REJECTED (I-008/I-012);
6. requested size over the per-trade max → CONDITIONAL (approve at the max);
7. otherwise → APPROVED at the requested size.
"""

from __future__ import annotations

from vektorix.core.shared_kernel import AccountSnapshot, Signal

from .decision import RiskDecision, RiskInputs
from .parameters import RiskParameters


class RiskPolicy:
    """Stateless evaluator. ``evaluate`` is a pure function (no I/O, no mutation)."""

    def evaluate(
        self,
        signal: Signal,
        snapshot: AccountSnapshot,
        params: RiskParameters,
        inputs: RiskInputs,
    ) -> RiskDecision:
        if not snapshot.is_trading_ready:
            return RiskDecision.halted(
                f"account not CONNECTED ({snapshot.connection_state.value}) — no trading (I-017)"
            )
        if snapshot.manual_halt:
            return RiskDecision.halted("manual kill-switch engaged (human HALT)")
        if snapshot.drawdown_circuit_open:
            return RiskDecision.halted("drawdown circuit open (ADR-006)")
        if snapshot.daily_loss_circuit_open:
            return RiskDecision.halted("daily-loss circuit open")
        if snapshot.exposure_over_cap:
            return RiskDecision.rejected("committed exposure over cap — reduce-only (EM-7/RP-8)")
        if snapshot.margin_level is not None and snapshot.margin_level < params.margin_floor:
            return RiskDecision.rejected(
                f"margin level {snapshot.margin_level} below floor {params.margin_floor} (I-009)"
            )
        projected = snapshot.total_exposure + inputs.intended_exposure
        if projected > params.total_exposure_cap:
            return RiskDecision.rejected(
                f"exposure {projected} would exceed cap {params.total_exposure_cap} (I-008)"
            )
        if inputs.requested_size.value > params.max_position_size.value:
            return RiskDecision.conditional(
                params.max_position_size,
                f"requested {inputs.requested_size} reduced to max {params.max_position_size}",
            )
        return RiskDecision.approved(inputs.requested_size)
