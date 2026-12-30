"""Architectural fitness for the MT5 adapter (import-guarded, BrokerPort)."""

from __future__ import annotations

import pathlib

from tests._fake_mt5 import FakeMt5
from vektorix.adapters.mt5 import Mt5Adapter
from vektorix.ports.broker import BrokerPort

MT5 = pathlib.Path(__file__).resolve().parents[2] / "vektorix" / "adapters" / "mt5"


def test_mt5_adapter_does_not_import_metatrader5_at_module_top() -> None:
    """The MetaTrader5 module is INJECTED — the package must import on Linux/CI with
    MT5 absent, so it must never `import MetaTrader5` at module scope."""
    for path in MT5.glob("*.py"):
        src = path.read_text(encoding="utf-8")
        for line in src.splitlines():
            stripped = line.strip()
            assert not stripped.startswith("import MetaTrader5"), f"{path.name}: {stripped}"
            assert not stripped.startswith("from MetaTrader5"), f"{path.name}: {stripped}"


def test_mt5_adapter_is_a_brokerport() -> None:
    broker: BrokerPort = Mt5Adapter(FakeMt5(), login=1, password="x", server="d")
    assert isinstance(broker, BrokerPort)
