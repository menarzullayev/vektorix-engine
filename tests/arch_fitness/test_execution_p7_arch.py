"""Architectural fitness for P7 (OrderIntent entity + SimBroker + execution service)."""

from __future__ import annotations

import ast
import pathlib

from vektorix.adapters.sim_broker import SimBrokerAdapter
from vektorix.core.capital import OrderIntent
from vektorix.ports.broker import AccountState, BrokerPort

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def _imports(path: pathlib.Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
        elif isinstance(node, ast.Import):
            mods.update(a.name for a in node.names)
    return mods


def test_order_intent_is_an_entity_not_an_aggregate_root() -> None:
    """OrderIntent is Account-owned (ADR-004) — it must NOT be a new Aggregate Root."""
    assert getattr(OrderIntent, "__aggregate_root__", False) is False


def test_sim_broker_implements_broker_port() -> None:
    from datetime import UTC, datetime
    from decimal import Decimal

    from vektorix.core.shared_kernel import Currency, Money, Timestamp

    usd = Currency("USD")
    m = Money(Decimal(0), usd)
    state = AccountState(m, m, m, m, usd, Timestamp(datetime(2026, 1, 1, tzinfo=UTC)))
    broker: BrokerPort = SimBrokerAdapter(state)
    assert isinstance(broker, BrokerPort)


def test_execution_service_does_not_import_adapters() -> None:
    """The execution app layer depends on capital + ports, NEVER a concrete adapter."""
    service = REPO_ROOT / "vektorix" / "core" / "execution" / "service.py"
    for mod in _imports(service):
        assert not mod.startswith("vektorix.adapters"), f"execution must not import {mod}"
