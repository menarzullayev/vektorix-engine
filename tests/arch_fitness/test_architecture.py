"""Architectural fitness tests — Track C Architectural AC, machine-enforced.

These encode ADR-001..008 structurally so a silent violation turns CI red
(VEK-7 §2.2). They check STRUCTURE (import graph, class markers, forbidden APIs),
not semantics; semantic drift is caught by review + failure-path tests. The gate
is a best-effort tripwire (BD-F9), deliberately strict on the high-value rules:
hexagonal dependency direction, the strategy↔capital seam, no event sourcing, VO
immutability, and the two-aggregate-root allowlist.
"""

from __future__ import annotations

import ast
import pathlib
from collections.abc import Iterator

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
PKG_ROOT = REPO_ROOT / "vektorix"

# The ONLY two Aggregate Roots permitted (ADR-001/002). A class opts in by
# setting the class attribute ``__aggregate_root__ = True`` (adopted in P3/P4).
ALLOWED_AGGREGATE_ROOTS = {"Account", "StrategyInstance"}

# The ONLY top-level contexts permitted (ADR-001: 1 Core + supporting).
ALLOWED_TOP_LEVEL = {
    "core",
    "ports",
    "adapters",
    "monitoring",
    "app",
    "backtest",  # BT-1 replay harness — supporting context, not a new BC/AR
}


def _python_files(root: pathlib.Path) -> Iterator[pathlib.Path]:
    yield from (p for p in root.rglob("*.py") if "__pycache__" not in p.parts)


def _imported_modules(path: pathlib.Path) -> set[str]:
    """All dotted module names imported by a source file."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            mods.add(node.module)
    return mods


def _files_under(*parts: str) -> list[pathlib.Path]:
    return list(_python_files(PKG_ROOT.joinpath(*parts)))


# ── hexagonal dependency direction: core ↛ adapters ──────────────────────────
def test_core_never_imports_adapters() -> None:
    offenders: list[str] = []
    for path in _files_under("core"):
        for mod in _imported_modules(path):
            if mod.startswith("vektorix.adapters"):
                offenders.append(f"{path.relative_to(REPO_ROOT)} imports {mod}")
    assert not offenders, "core must depend on adapters only via ports:\n" + "\n".join(offenders)


def test_ports_never_import_adapters() -> None:
    offenders: list[str] = []
    for path in _files_under("ports"):
        for mod in _imported_modules(path):
            if mod.startswith("vektorix.adapters"):
                offenders.append(f"{path.relative_to(REPO_ROOT)} imports {mod}")
    assert not offenders, "ports define the boundary; they must not import adapters:\n" + "\n".join(
        offenders
    )


# ── modular-monolith seam: strategy ↮ capital (only via risk / execution) ─────
def test_strategy_and_capital_do_not_reach_into_each_other() -> None:
    offenders: list[str] = []
    for path in _files_under("core", "strategy"):
        for mod in _imported_modules(path):
            if mod.startswith("vektorix.core.capital"):
                offenders.append(f"{path.relative_to(REPO_ROOT)} -> {mod}")
    for path in _files_under("core", "capital"):
        for mod in _imported_modules(path):
            if mod.startswith("vektorix.core.strategy"):
                offenders.append(f"{path.relative_to(REPO_ROOT)} -> {mod}")
    assert not offenders, (
        "strategy and capital must interact only via the risk/execution seam + "
        "shared_kernel (ADR-002):\n" + "\n".join(offenders)
    )


# ── monitoring is projection-only: no Core write-path imports ────────────────
def test_monitoring_does_not_import_core_modules() -> None:
    offenders: list[str] = []
    for path in _files_under("monitoring"):
        for mod in _imported_modules(path):
            if mod.startswith(("vektorix.core.capital", "vektorix.core.strategy")):
                offenders.append(f"{path.relative_to(REPO_ROOT)} -> {mod}")
    assert not offenders, (
        "monitoring is a projection-only supporting context; it subscribes to "
        "events, it does not import Core aggregates (ADR-001/E5):\n" + "\n".join(offenders)
    )


# ── no event sourcing (ADR-003): no replay/apply/event-store reconstruction ──
def test_no_event_sourcing_apis() -> None:
    forbidden = ("event_store", "eventstore", "rehydrate", "replay(", "apply_event", "fold_events")
    offenders: list[str] = []
    for path in _python_files(PKG_ROOT):
        text = path.read_text(encoding="utf-8").lower()
        for token in forbidden:
            if token in text:
                offenders.append(f"{path.relative_to(REPO_ROOT)}: '{token}'")
    assert not offenders, (
        "ADR-003 forbids event-sourcing reconstruction; aggregate state is never "
        "rebuilt from an event log:\n" + "\n".join(offenders)
    )


# ── shared-kernel value objects are immutable (frozen) ───────────────────────
def test_all_shared_kernel_dataclasses_are_frozen() -> None:
    import dataclasses
    import importlib
    import pkgutil

    import vektorix.core.shared_kernel as sk

    non_frozen: list[str] = []
    for mod_info in pkgutil.iter_modules(sk.__path__):
        module = importlib.import_module(f"{sk.__name__}.{mod_info.name}")
        for name, obj in vars(module).items():
            if dataclasses.is_dataclass(obj) and isinstance(obj, type):
                if obj.__module__ != module.__name__:
                    continue  # imported symbol, tested in its own module
                params = obj.__dataclass_params__  # type: ignore[attr-defined]
                if not params.frozen:
                    non_frozen.append(f"{module.__name__}.{name}")
    assert not non_frozen, "shared-kernel value objects must be frozen:\n" + "\n".join(non_frozen)


# ── two-aggregate-root allowlist (no new AR forced) ──────────────────────────
def test_no_unexpected_aggregate_roots() -> None:
    import importlib
    import pkgutil

    import vektorix

    discovered: set[str] = set()
    for mod_info in pkgutil.walk_packages(vektorix.__path__, prefix="vektorix."):
        try:
            module = importlib.import_module(mod_info.name)
        except Exception:  # pragma: no cover - skip un-importable optional modules
            continue
        for name, obj in vars(module).items():
            if isinstance(obj, type) and getattr(obj, "__aggregate_root__", False):
                discovered.add(name)
    assert discovered <= ALLOWED_AGGREGATE_ROOTS, (
        f"new Aggregate Root(s) detected {discovered - ALLOWED_AGGREGATE_ROOTS}; "
        "this requires an ADR review (ADR-001/002)"
    )
    # GATE-01 hardening: now that aggregates exist, the gate must be non-vacuous.
    # Exactly the two allowlisted Aggregate Roots must carry the marker.
    assert discovered == ALLOWED_AGGREGATE_ROOTS, (
        f"the two Aggregate Roots must be exactly {ALLOWED_AGGREGATE_ROOTS}, found {discovered}"
    )


# ── one Core + supporting contexts; no rogue top-level package ───────────────
def test_top_level_packages_are_allowlisted() -> None:
    actual = {p.name for p in PKG_ROOT.iterdir() if p.is_dir() and (p / "__init__.py").exists()}
    assert actual <= ALLOWED_TOP_LEVEL, (
        f"unexpected top-level package(s) {actual - ALLOWED_TOP_LEVEL}; a new "
        "bounded context requires an ADR (ADR-001)"
    )


@pytest.mark.parametrize("pkg", sorted(ALLOWED_TOP_LEVEL))
def test_allowlisted_packages_exist(pkg: str) -> None:
    assert (PKG_ROOT / pkg).is_dir()
