"""Architectural fitness for P8 reconciliation (phantom-closure gate)."""

from __future__ import annotations

import inspect

from vektorix.core.execution.reconciliation import ReconciliationService


def test_unreachable_gate_precedes_any_mutation() -> None:
    """The is_unreachable check must come BEFORE the Unit of Work opens, so an
    unreachable read can never reach the code that mutates local state."""
    src = inspect.getsource(ReconciliationService.reconcile)
    unreachable_at = src.index("is_unreachable")
    begin_at = src.index(".begin(")
    assert unreachable_at < begin_at, "the reachability gate must precede the transaction"
    # and it returns without touching state
    assert "return ReconcileOutcome.UNREACHABLE" in src


def test_reconciliation_does_not_import_adapters() -> None:
    src = inspect.getsource(ReconciliationService)
    assert "vektorix.adapters" not in src
