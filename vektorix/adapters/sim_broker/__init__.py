"""SimBrokerAdapter: in-memory BrokerPort for backtest + CI (A-006).

Implements the SAME BrokerPort the MT5 adapter does, and can inject the broker
failure semantics (UNKNOWN, silent execution, unreachable reads) the failure-path
tests require (VEK-7 §1.4).
"""

from __future__ import annotations

from .adapter import SimBrokerAdapter

__all__ = ["SimBrokerAdapter"]
