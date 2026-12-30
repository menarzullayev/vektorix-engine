"""Architectural fitness for the P4 Strategy module."""

from __future__ import annotations

import ast
import pathlib

from vektorix.core.strategy import StrategyInstance

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
STRATEGY = REPO_ROOT / "vektorix" / "core" / "strategy"


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    return mods


def test_strategy_instance_is_the_marked_aggregate_root() -> None:
    assert getattr(StrategyInstance, "__aggregate_root__", False) is True


def test_strategy_does_not_import_capital_or_adapters() -> None:
    """The seam (ADR-002): strategy reaches capital only via risk/execution."""
    offenders: list[str] = []
    for path in STRATEGY.rglob("*.py"):
        for mod in _imports(path):
            if mod.startswith("vektorix.core.capital") or mod.startswith("vektorix.adapters"):
                offenders.append(f"{path.name} -> {mod}")
    assert not offenders, "strategy must not import capital or adapters:\n" + "\n".join(offenders)


def test_promotion_thresholds_live_outside_the_lifecycle() -> None:
    """PG boundary: the lifecycle state machine must not hard-code thresholds."""
    lifecycle_src = (STRATEGY / "lifecycle.py").read_text(encoding="utf-8")
    instance_src = (STRATEGY / "strategy_instance.py").read_text(encoding="utf-8")
    for src in (lifecycle_src, instance_src):
        assert "min_win_rate" not in src
        assert "max_drawdown" not in src
        assert "PromotionThresholds" not in src
