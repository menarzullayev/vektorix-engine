"""StrategyInstance — Aggregate Root (the second AR).

Owns the 12-state lifecycle (E2), its RunResult history, and the promotion gates.
It enforces the lifecycle invariants:

* **L-2/L-3** — PAPER only via a passing BACKTEST RunResult (Gate-1); there is NO
  BACKTEST_COMPLETE→LIVE path at all (paper is mandatory, DL-008).
* **L-1/L-6** — LIVE only via a passing PAPER RunResult + a bound Risk Policy +
  explicit human approval (Gate-2, PP-006).
* **L-4** — HALTED records its origin; resume returns ONLY to that origin.
* **L-5/L-10** — ARCHIVE/RETIRE only when positions are flat (no naked positions);
  FAILED with open/unknown positions must go through RETIRING.
* **L-8/L-12** — every transition emits an audit event; FAILED keeps ``failed_from``.

State-based (ADR-003); attribution is the instance id (ADR-005), which positions
and order intents carry (P7/P8).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from vektorix.core.shared_kernel import (
    AccountId,
    DomainEventType,
    PendingEvent,
    StrategyInstanceId,
    TenantId,
    Timestamp,
)

from .errors import InvalidLifecycleTransition, NakedPositionError, PromotionDenied
from .lifecycle import can_transition
from .run_result import RunResult
from .states import RunMode, StrategyState


@dataclass(frozen=True, slots=True)
class Approval:
    """A human approval record for promotion to LIVE (PP-006, L-7 audit)."""

    approver: str
    approved_at: Timestamp

    def __post_init__(self) -> None:
        if not self.approver.strip():
            raise ValueError("Approval.approver must be non-empty")


class StrategyInstance:
    """Aggregate Root: one strategy's lifecycle from IDEA to ARCHIVED."""

    __aggregate_root__ = True

    def __init__(
        self,
        *,
        instance_id: StrategyInstanceId,
        tenant_id: TenantId,
        account_ref: AccountId,
        state: StrategyState,
        run_results: list[RunResult] | None = None,
        halted_origin: StrategyState | None = None,
        failed_from: StrategyState | None = None,
        risk_policy_bound: bool = False,
        version: int = 0,
    ) -> None:
        self._id = instance_id
        self._tenant_id = tenant_id
        self._account_ref = account_ref
        self._state = state
        self._run_results = run_results if run_results is not None else []
        self._halted_origin = halted_origin
        self._failed_from = failed_from
        self._risk_policy_bound = risk_policy_bound
        self._version = version
        self._pending: list[PendingEvent] = []

    # ── construction ────────────────────────────────────────────────────────
    @classmethod
    def create(
        cls,
        instance_id: StrategyInstanceId,
        tenant_id: TenantId,
        account_ref: AccountId,
    ) -> StrategyInstance:
        return cls(
            instance_id=instance_id,
            tenant_id=tenant_id,
            account_ref=account_ref,
            state=StrategyState.IDEA,
        )

    # ── read accessors ──────────────────────────────────────────────────────
    @property
    def id(self) -> StrategyInstanceId:
        return self._id

    @property
    def state(self) -> StrategyState:
        return self._state

    @property
    def version(self) -> int:
        return self._version

    @property
    def halted_origin(self) -> StrategyState | None:
        return self._halted_origin

    @property
    def failed_from(self) -> StrategyState | None:
        return self._failed_from

    # ── transition primitive ────────────────────────────────────────────────
    def _transition(self, to: StrategyState, extra: Mapping[str, object] | None = None) -> None:
        frm = self._state
        if not can_transition(frm, to):
            raise InvalidLifecycleTransition(
                f"{frm.value} → {to.value} is not allowed (L-3 forbids backtest→live)"
            )
        self._state = to
        payload: dict[str, object] = {
            "strategy_instance_id": str(self._id),
            "from": frm.value,
            "to": to.value,
        }
        if extra:
            payload.update(extra)
        self._record(DomainEventType.STRATEGY_STATE_CHANGED, payload)

    def _latest_run(self, mode: RunMode) -> RunResult | None:
        for run in reversed(self._run_results):
            if run.mode is mode:
                return run
        return None

    # ── backtest ────────────────────────────────────────────────────────────
    def start_backtest(self) -> None:
        self._transition(StrategyState.BACKTESTING)

    def complete_backtest(self, run_result: RunResult) -> None:
        if run_result.mode is not RunMode.BACKTEST:
            raise ValueError("complete_backtest requires a BACKTEST RunResult")
        self._seal_run(run_result)
        if run_result.passed:
            self._transition(StrategyState.BACKTEST_COMPLETE)
        else:
            self.fail("backtest did not meet promotion criteria")

    # ── paper ───────────────────────────────────────────────────────────────
    def promote_to_paper(self) -> None:
        """Gate-1 (L-2): requires a passing BACKTEST RunResult."""
        run = self._latest_run(RunMode.BACKTEST)
        if run is None or not run.passed:
            raise PromotionDenied("Gate-1: a passing BACKTEST RunResult is required (L-2)")
        self._transition(StrategyState.PAPER_TRADING)

    def complete_paper(self, run_result: RunResult) -> None:
        if run_result.mode is not RunMode.PAPER:
            raise ValueError("complete_paper requires a PAPER RunResult")
        self._seal_run(run_result)
        if run_result.passed:
            self._transition(StrategyState.PAPER_COMPLETE)
        else:
            self.fail("paper did not meet promotion criteria")

    def extend_paper(self) -> None:
        self._transition(StrategyState.PAPER_TRADING)

    # ── live ────────────────────────────────────────────────────────────────
    def bind_risk_policy(self) -> None:
        """Bind a Risk Policy (required before LIVE, L-6)."""
        self._risk_policy_bound = True

    def promote_to_live(self, approval: Approval) -> None:
        """Gate-2 (L-1/L-6): passing PAPER RunResult + bound Risk Policy + human approval."""
        run = self._latest_run(RunMode.PAPER)
        if run is None or not run.passed:
            raise PromotionDenied("Gate-2: a passing PAPER RunResult is required (L-1)")
        if not self._risk_policy_bound:
            raise PromotionDenied("Gate-2: LIVE requires a bound Risk Policy (L-6)")
        self._transition(StrategyState.LIVE, {"approved_by": approval.approver})

    # ── halt / resume (L-4) ─────────────────────────────────────────────────
    def halt(self, reason: str) -> None:
        if self._state not in (StrategyState.PAPER_TRADING, StrategyState.LIVE):
            raise InvalidLifecycleTransition(f"cannot HALT from {self._state.value}")
        self._halted_origin = self._state
        self._transition(StrategyState.HALTED, {"origin": self._state.value, "reason": reason})

    def resume(self) -> None:
        if self._state is not StrategyState.HALTED or self._halted_origin is None:
            raise InvalidLifecycleTransition("resume requires HALTED with a recorded origin (L-4)")
        origin = self._halted_origin
        self._halted_origin = None
        self._transition(origin, {"resumed_to": origin.value})

    # ── retire / fail / archive ─────────────────────────────────────────────
    def begin_retire(self) -> None:
        self._transition(StrategyState.RETIRING)

    def block_retire(self) -> None:
        """RETIRING → RETIRING_BLOCKED (Account not CONNECTED, E1 EX-4)."""
        self._transition(StrategyState.RETIRING_BLOCKED)

    def unblock_retire(self) -> None:
        self._transition(StrategyState.RETIRING)

    def mark_retired(self, positions_flat: bool) -> None:
        """RETIRING(_BLOCKED) → RETIRED, only once positions are broker-confirmed flat."""
        if not positions_flat:
            raise NakedPositionError("cannot RETIRE while positions are open (L-5)")
        self._transition(StrategyState.RETIRED)

    def fail(self, reason: str) -> None:
        self._failed_from = self._state
        self._transition(StrategyState.FAILED, {"failed_from": self._state.value, "reason": reason})

    def archive(self, positions_flat: bool) -> None:
        """Terminal. Refused unless positions are flat (L-5/L-10 default-deny)."""
        if not positions_flat:
            raise NakedPositionError(
                "cannot ARCHIVE with open/unknown positions — go through RETIRING (L-5/L-10)"
            )
        self._transition(StrategyState.ARCHIVED)

    # ── events / version ────────────────────────────────────────────────────
    def _seal_run(self, run_result: RunResult) -> None:
        self._run_results.append(run_result)
        self._record(
            DomainEventType.RUN_RESULT_SEALED,
            {
                "strategy_instance_id": str(self._id),
                "mode": run_result.mode.value,
                "passed": run_result.passed,
            },
        )

    def _record(self, event_type: DomainEventType, payload: Mapping[str, object]) -> None:
        self._pending.append(PendingEvent(event_type, payload))

    def pull_pending_events(self) -> list[PendingEvent]:
        events = list(self._pending)
        self._pending.clear()
        return events

    def set_version(self, version: int) -> None:
        self._version = version

    # ── serialization (state-based) ─────────────────────────────────────────
    def to_state(self) -> Mapping[str, object]:
        return {
            "id": str(self._id),
            "tenant_id": str(self._tenant_id),
            "account_ref": str(self._account_ref),
            "state": self._state.value,
            "halted_origin": None if self._halted_origin is None else self._halted_origin.value,
            "failed_from": None if self._failed_from is None else self._failed_from.value,
            "risk_policy_bound": self._risk_policy_bound,
            "run_results": [run.to_state() for run in self._run_results],
        }

    @classmethod
    def from_state(cls, state: Mapping[str, object], version: int) -> StrategyInstance:
        raw_runs = state.get("run_results", [])
        assert isinstance(raw_runs, list)
        runs = [RunResult.from_state(r) for r in raw_runs]
        halted = state.get("halted_origin")
        failed = state.get("failed_from")
        return cls(
            instance_id=StrategyInstanceId(str(state["id"])),
            tenant_id=TenantId(str(state["tenant_id"])),
            account_ref=AccountId(str(state["account_ref"])),
            state=StrategyState(str(state["state"])),
            run_results=runs,
            halted_origin=None if halted is None else StrategyState(str(halted)),
            failed_from=None if failed is None else StrategyState(str(failed)),
            risk_policy_bound=bool(state["risk_policy_bound"]),
            version=version,
        )
