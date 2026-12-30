"""MT5 adapter: BrokerPort over a real MetaTrader5 terminal (ACL, P-Phase D0).

The MetaTrader5 module is INJECTED into Mt5Adapter, so this package imports on
Linux/CI with no MT5 installed; only constructing+connecting needs the real
terminal (the founder's Windows machine). Encodes VEK-1 F-A..G.
"""

from __future__ import annotations

from .adapter import Mt5Adapter

__all__ = ["Mt5Adapter"]
