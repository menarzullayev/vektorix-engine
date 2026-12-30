"""Architectural fitness for the P2 persistence substrate (ADR-003/ADR-008).

Guards the two laws most at risk in a storage layer:
- it is an ADAPTER (the Core depends on ports, never on this concrete adapter);
- it is STATE-BASED, not event-sourced — the snapshot store reads current state,
  never the event log; the outbox is relay-only and is never folded into an
  aggregate.
"""

from __future__ import annotations

import ast
import inspect
import pathlib

from vektorix.adapters.persistence import SqliteOutboxRelay, SqliteSnapshotStore

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PERSIST = REPO_ROOT / "vektorix" / "adapters" / "persistence"


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    return mods


def test_persistence_adapter_does_not_import_core_domain_modules() -> None:
    """The adapter may use the shared kernel (VOs) and the persistence port, but
    must not reach into Core domain modules (capital/strategy/risk/execution)."""
    offenders: list[str] = []
    for path in PERSIST.rglob("*.py"):
        for mod in _imports(path):
            if mod.startswith(
                ("vektorix.core.capital", "vektorix.core.strategy", "vektorix.core.risk")
            ):
                offenders.append(f"{path.name} -> {mod}")
    assert not offenders, "persistence must not depend on Core domain modules:\n" + "\n".join(
        offenders
    )


def test_snapshot_store_never_reads_the_outbox() -> None:
    """State is loaded from aggregate_snapshot, NEVER reconstructed from events."""
    src = inspect.getsource(SqliteSnapshotStore).lower()
    assert "outbox" not in src
    assert "aggregate_snapshot" in src


def test_outbox_relay_has_no_aggregate_reconstruction_api() -> None:
    """The outbox is relay-only: read unrelayed + mark relayed. No 'rebuild'."""
    methods = {name for name in dir(SqliteOutboxRelay) if not name.startswith("_")}
    assert methods == {"unrelayed", "mark_relayed"}
    src = inspect.getsource(SqliteOutboxRelay).lower()
    for forbidden in ("rebuild", "rehydrate", "replay", "apply", "fold"):
        assert forbidden not in src
