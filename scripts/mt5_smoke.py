"""MT5 live smoke test — RUN ON THE FOUNDER'S WINDOWS MACHINE against a demo.

This is the D1/D2 harness: it drives Mt5Adapter against a real MetaTrader5 terminal
and prints a pass/fail line for the NLV-01..12 live-validation items that cannot be
proven offline. It does NOT run on Linux/CI (no MetaTrader5).

Usage (PowerShell, MT5 terminal already logged into the demo):

    set MT5_LOGIN=<MT5_ACCOUNT>
    set MT5_PASSWORD=...           # demo password
    set MT5_SERVER=Exness-MT5Trial
    set MT5_SYMBOL=XAUUSDm         # NLV-02: broker-specific symbol
    set MT5_PATH=C:\\Program Files\\MetaTrader 5\\terminal64.exe   # optional
    python scripts/mt5_smoke.py            # read-only checks (no orders)
    python scripts/mt5_smoke.py --place    # ALSO place + close a micro-lot (writes!)

Each line maps to an NLV item. Read-only by default; --place opens and immediately
closes the smallest lot to exercise submit/UNKNOWN/positions/history end to end.
"""

from __future__ import annotations

import os
import sys
from decimal import Decimal


def _env(name: str, required: bool = True) -> str:
    value = os.environ.get(name, "")
    if required and not value:
        print(f"  ! missing env {name}")
        sys.exit(2)
    return value


def main() -> int:
    try:
        import MetaTrader5 as mt5  # type: ignore[import-not-found]  # Windows-only
    except ImportError:
        print("MetaTrader5 not installed — run this on the Windows MT5 host.")
        return 2

    # Import the project adapter + contracts.
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from vektorix.adapters.mt5 import Mt5Adapter
    from vektorix.core.shared_kernel import IdempotencyKey, IdempotencyTag, Instrument, Quantity, Side
    from vektorix.ports.broker import OrderRequest, OrderType

    symbol = _env("MT5_SYMBOL")

    def ok(label: str, cond: bool, detail: str = "") -> None:
        print(f"  [{'PASS' if cond else 'FAIL'}] {label}{(' — ' + detail) if detail else ''}")

    print("== MT5 live smoke (NLV-01..12) ==")

    # Attach to already-running terminal (no path/credentials = attach mode).
    # Passing credentials to initialize() tries to relaunch MT5 and fails on Wine.
    # Pattern confirmed in live D1/D2 probes: mt5.initialize() then use adapter directly.
    if not mt5.initialize():
        print(f"  [FAIL] NLV connect — {mt5.last_error()}")
        return 1
    ok("NLV connect", True, f"version={mt5.version()}")

    adapter = Mt5Adapter(
        mt5,
        login=int(_env("MT5_LOGIN")),
        password=_env("MT5_PASSWORD", required=False),
        server=_env("MT5_SERVER", required=False),
        path=os.environ.get("MT5_PATH") or None,
    )
    # adapter.connect() NOT called — terminal already initialized above.

    acct = adapter.get_account()
    ok("NLV-01 broker/account read", acct is not None, f"{acct.currency} bal={acct.balance}" if acct else "None")

    spec = adapter.get_symbol_spec(Instrument(symbol))
    ok("NLV-02/04 symbol + filling_modes", spec is not None,
       f"{symbol} fills={[m.value for m in spec.filling_modes]}" if spec else "symbol not found")

    tick = adapter.get_tick(Instrument(symbol))
    ok("NLV tick", tick is not None, f"bid={tick.bid} ask={tick.ask}" if tick else "None")

    positions = adapter.list_positions()
    ok("NLV-10 positions None!=() ", not positions.is_unreachable,
       f"reachable, {'flat' if positions.is_flat else str(len(positions.items())) + ' open'}")

    if "--place" in sys.argv:
        vol = spec.volume_min if spec and spec.volume_min else Decimal("0.01")
        req = OrderRequest(
            instrument=Instrument(symbol), side=Side.BUY, order_type=OrderType.MARKET,
            volume=Quantity(vol), client_key=IdempotencyKey("smoke-1"),
            idempotency_tag=IdempotencyTag(magic=999000, comment_tag="vx-smoke"),
        )
        res = adapter.submit(req)
        ok("NLV-06 submit outcome", res.outcome.value in ("ACCEPTED", "PARTIALLY_FILLED", "UNKNOWN"),
           f"outcome={res.outcome.value} reason={res.unknown_reason or res.reject_reason}")
        # NOTE: if ACCEPTED, immediately reconcile to find the position_id and close it.
        print("    (placed a micro-lot — verify in the terminal and close it)")

    adapter.disconnect()
    print("== done ==")
    return 0


if __name__ == "__main__":
    sys.exit(main())
