"""Architectural fitness for the P5 Risk module."""

from __future__ import annotations

import ast
import inspect
import pathlib

from vektorix.core.risk import RiskPolicy

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
RISK = REPO_ROOT / "vektorix" / "core" / "risk"


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    return mods


def test_risk_does_not_import_aggregates_or_adapters() -> None:
    """RiskPolicy is a pure service over shared-kernel VOs; it must not import the
    Account/Strategy aggregates or any adapter."""
    offenders: list[str] = []
    for path in RISK.rglob("*.py"):
        for mod in _imports(path):
            if mod.startswith(
                ("vektorix.core.capital", "vektorix.core.strategy", "vektorix.adapters")
            ):
                offenders.append(f"{path.name} -> {mod}")
    assert not offenders, "risk must stay a pure seam service:\n" + "\n".join(offenders)


def test_risk_policy_is_stateless() -> None:
    """RiskPolicy holds no mutable state and evaluate() touches no instance attrs."""
    assert RiskPolicy().__dict__ == {}  # no instance state
    src = inspect.getsource(RiskPolicy.evaluate)
    assert "self." not in src  # evaluate reads only its parameters — a pure function


def test_risk_policy_does_no_io() -> None:
    src = (RISK / "policy.py").read_text(encoding="utf-8")
    for io_token in ("open(", "sqlite", "requests", "socket", ".now(", "print("):
        assert io_token not in src
