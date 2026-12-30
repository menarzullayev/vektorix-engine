"""Architectural fitness for the P5b execution (exit/flatten) module."""

from __future__ import annotations

import ast
import pathlib

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
EXECUTION = REPO_ROOT / "vektorix" / "core" / "execution"


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    return mods


def test_execution_does_not_import_adapters() -> None:
    offenders: list[str] = []
    for path in EXECUTION.rglob("*.py"):
        for mod in _imports(path):
            if mod.startswith("vektorix.adapters"):
                offenders.append(f"{path.name} -> {mod}")
    assert not offenders, "execution (core) must not import adapters:\n" + "\n".join(offenders)


def test_exit_machine_blocks_resend_from_close_unknown() -> None:
    """The reversal guard must be present in the source (structural assurance)."""
    src = (EXECUTION / "exit.py").read_text(encoding="utf-8")
    assert "CLOSE_UNKNOWN" in src
    assert "REVERSAL" in src.upper()
    # CLOSE_UNKNOWN must not be allowed to transition straight back to submitting
    from vektorix.core.execution.exit import _ALLOWED, ExitOrderState

    assert ExitOrderState.CLOSE_SUBMITTING not in _ALLOWED[ExitOrderState.CLOSE_UNKNOWN]
