"""Architectural fitness for the P6 Monitoring supporting context (E5/ADR-001)."""

from __future__ import annotations

import ast
import inspect
import pathlib

from vektorix.monitoring.health import Liveness

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MONITORING = REPO_ROOT / "vektorix" / "monitoring"


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    return mods


def test_monitoring_is_projection_only_no_core_writepath() -> None:
    """Monitoring must not import Core aggregates or the SQLite adapter — it
    subscribes to events via the outbox PORT and never writes to the Core."""
    offenders: list[str] = []
    for path in MONITORING.rglob("*.py"):
        for mod in _imports(path):
            if mod.startswith(
                ("vektorix.core.capital", "vektorix.core.strategy", "vektorix.adapters")
            ):
                offenders.append(f"{path.name} -> {mod}")
    assert not offenders, "monitoring is projection-only:\n" + "\n".join(offenders)


def test_liveness_does_not_depend_on_the_alert_channel() -> None:
    """MT-10: liveness is Core-anchored — it must not reference alerts/Telegram, so
    a dead alert channel cannot make the system look dead."""
    src = inspect.getsource(Liveness).lower()
    for token in ("alert", "telegram", "notify", "emit"):
        assert token not in src
