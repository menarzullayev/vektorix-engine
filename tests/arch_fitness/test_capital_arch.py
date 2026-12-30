"""Architectural fitness for the P3 Capital module (Account aggregate)."""

from __future__ import annotations

import ast
import pathlib

from vektorix.core.capital import Account

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
CAPITAL = REPO_ROOT / "vektorix" / "core" / "capital"


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    return mods


def test_account_is_the_marked_aggregate_root() -> None:
    """Account opts into the AR allowlist via the marker the fitness gate checks."""
    assert getattr(Account, "__aggregate_root__", False) is True


def test_capital_does_not_import_strategy_or_adapters() -> None:
    offenders: list[str] = []
    for path in CAPITAL.rglob("*.py"):
        for mod in _imports(path):
            if mod.startswith("vektorix.core.strategy") or mod.startswith("vektorix.adapters"):
                offenders.append(f"{path.name} -> {mod}")
    assert not offenders, "capital must not import strategy or adapters:\n" + "\n".join(offenders)


def test_account_repository_depends_only_on_ports() -> None:
    """The repository uses persistence/clock PORTS, never the SQLite adapter."""
    src = (CAPITAL / "repository.py").read_text(encoding="utf-8")
    assert "vektorix.adapters" not in src
    assert "vektorix.ports.persistence" in src
