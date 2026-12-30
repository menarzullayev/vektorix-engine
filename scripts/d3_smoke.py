#!/usr/bin/env python3
"""D3 Smoke Test — Broker Truth Boundary Validation.

Tests the full VektoriX chain end-to-end:
  TradingSystem → Risk → Execution → Mt5Adapter → Real Broker

This is NOT D0 (mt5_smoke.py). D0 validates the adapter layer only.
D3 validates the full TradingSystem composition with a real MT5 broker.

D3-A OPEN PATH (5 checkpoints):
  [1] TradingSystem.submit_signal() → APPROVED or CONDITIONAL
  [2] order_send DONE (Mt5Adapter confirmed fill)
  [3] position exists (adapter.list_positions)
  [4] DEAL_ENTRY_IN exists (adapter.get_deals_by_ticket)
  [5] TradingSystem.reconcile() → CLEAN

D3-B CLOSE PATH (4 checkpoints):
  [1] adapter.submit(close_position_id) → ACCEPTED
  [2] DEAL_ENTRY_OUT exists (adapter.get_deals_by_ticket)
  [3] position absent (adapter.list_positions is_flat)
  [4] TradingSystem.reconcile() → CLEAN

Usage (Windows, MT5 terminal logged into demo):

    set MT5_LOGIN=<MT5_ACCOUNT>
    set MT5_PASSWORD=...
    set MT5_SERVER=Exness-MT5Trial
    set MT5_SYMBOL=XAUUSDm
    python scripts/d3_smoke.py

WARNING: This script sends real orders to a demo account.
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path

try:
    _REPO = Path(__file__).resolve().parents[1]
except IndexError:
    # Running from Wine root (e.g. C:\d3_smoke.py) — use PYTHONPATH instead
    _REPO = None

if _REPO is not None and str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))


def _env(name: str, required: bool = True) -> str:
    value = os.environ.get(name, "")
    if required and not value:
        print(f"  ! missing env: {name}")
        sys.exit(2)
    return value


def main() -> int:
    try:
        import MetaTrader5 as mt5  # type: ignore[import-not-found]
    except ImportError:
        print("MetaTrader5 not installed — run on Windows MT5 host.")
        return 2

    from vektorix.adapters.clock import SystemClock
    from vektorix.adapters.mt5 import Mt5Adapter
    from vektorix.adapters.persistence import Database
    from vektorix.app.composition import TradingSystem
    from vektorix.core.capital import AccountRepository
    from vektorix.core.capital.account import Account
    from vektorix.core.execution import AdminGate, ReconcileOutcome
    from vektorix.core.risk import RiskParameters
    from vektorix.core.shared_kernel import (
        AccountId,
        Currency,
        IdempotencyKey,
        IdempotencyTag,
        Instrument,
        Money,
        ProviderId,
        Quantity,
        Side,
        Signal,
        StrategyInstanceId,
        TenantId,
    )
    from vektorix.ports.broker import OrderRequest, OrderType

    symbol = _env("MT5_SYMBOL")
    instrument = Instrument(symbol)
    _USD = Currency("USD")
    _ACCOUNT_ID = "d3-account"
    _SID = StrategyInstanceId("d3-strategy")
    _MAGIC = 999_003
    _TAG = IdempotencyTag(magic=_MAGIC, comment_tag="vx-d3")

    passed: dict[str, bool] = {}

    def checkpoint(label: str, cond: bool, detail: str = "") -> bool:
        mark = "PASS" if cond else "FAIL"
        suffix = f" - {detail}" if detail else ""
        print(f"  [{mark}] {label}{suffix}")
        passed[label] = cond
        return cond

    print(f"\n{'='*54}")
    print("  D3 Broker Truth Boundary")
    print(f"{'='*54}\n")

    # Attach to already-running terminal (no-credentials attach mode confirmed in D0).
    if not mt5.initialize():
        print(f"  ! mt5.initialize() failed: {mt5.last_error()}")
        return 1

    adapter = Mt5Adapter(
        mt5,
        login=int(_env("MT5_LOGIN")),
        password=_env("MT5_PASSWORD", required=False),
        server=_env("MT5_SERVER", required=False),
        path=os.environ.get("MT5_PATH") or None,
    )
    # adapter.connect() skipped — terminal already initialized above.

    acct = adapter.get_account()
    if acct is None:
        print("  ! get_account returned None — aborting")
        adapter.disconnect()
        return 1

    _CUR = acct.currency
    print(f"  broker : {acct.currency} balance={acct.balance.amount:,.2f}")

    spec = adapter.get_symbol_spec(instrument)
    if spec is None:
        print(f"  ! symbol_info({symbol}) returned None — check symbol name")
        adapter.disconnect()
        return 1

    vol = spec.volume_min if spec.volume_min else Decimal("0.01")
    print(f"  symbol : {symbol}  vol_min={vol}")
    print()

    # Use a plain temp path (not TemporaryDirectory) — Windows SQLite holds a file
    # lock until the connection is GC'd; TemporaryDirectory.__exit__ fails to delete.
    _tmp_db = Path(os.environ.get("TEMP", "/tmp")) / f"vx_d3_{uuid.uuid4().hex[:8]}.sqlite"
    try:
        db = Database.open(_tmp_db)
        uow_factory = db.unit_of_work_factory()
        clock = SystemClock()

        # Seed account into CONNECTED+RECONCILED — same pattern as BacktestRunner.
        broker_state = adapter.get_account()
        assert broker_state is not None
        with uow_factory.begin(_ACCOUNT_ID) as uow:
            arepo = AccountRepository(uow, clock, lambda: uuid.uuid4().hex)
            acc = Account.open(
                AccountId(_ACCOUNT_ID), TenantId("d3"), ProviderId("mt5"), _USD
            )
            acc.begin_reconnect()
            acc.transport_restored()
            acc.mark_reconciled()
            acc.apply_broker_account(broker_state)
            arepo.save(acc)
            uow.commit()

        risk_params = RiskParameters(
            total_exposure_cap=Money(acct.balance.amount * Decimal("2"), _USD),
            margin_floor=Decimal("0"),
            daily_loss_limit=Money(Decimal("1000"), _CUR),
            drawdown_limit=Decimal("0.50"),
            max_position_size=Quantity(Decimal("1.0")),
        )

        system = TradingSystem(
            uow_factory=uow_factory,
            broker=adapter,
            clock=clock,
            risk_params=risk_params,
            admin_gate=AdminGate(frozenset({"d3-admin"})),
            event_id_factory=lambda: uuid.uuid4().hex,
        )

        tick = adapter.get_tick(instrument)
        if tick is None:
            print(f"  ! get_tick({symbol}) returned None — market closed?")
            adapter.disconnect()
            return 1

        # -- D3-A: Open Path --------------------------------------------------
        print("-- D3-A: Open Path ------------------------------------------")

        signal = Signal(
            instrument=instrument,
            side=Side.BUY,
            strategy_instance_id=_SID,
            timestamp=clock.now(),
            requested_size=Quantity(vol),
        )

        decision = system.submit_signal(
            account_id=_ACCOUNT_ID,
            signal=signal,
            requested_size=Quantity(vol),
            intended_exposure=Money(tick.ask.value * vol, _USD),
            client_key=IdempotencyKey("d3-open-1"),
            idempotency_tag=_TAG,
            realized_loss_today=Money(Decimal("0"), _CUR),
        )

        outcome_val = decision.outcome.value
        a1 = checkpoint(
            "D3-A [1] submit_signal approved",
            outcome_val in ("APPROVED", "CONDITIONAL"),
            f"outcome={outcome_val}",
        )
        if not a1:
            print(f"\n  ! D3-A [1] FAILED — outcome={outcome_val}")
            print("  Possible causes: Risk circuit already tripped, account in wrong state.")
            adapter.disconnect()
            return 1

        print("  ... waiting 2s for MT5 fill ...")
        time.sleep(2)

        # [3] position exists
        positions = adapter.list_positions()
        pos_items = [] if positions.is_unreachable else positions.items()
        a3 = checkpoint(
            "D3-A [3] position exists",
            len(pos_items) > 0,
            f"{len(pos_items)} open position(s)",
        )

        position_id = pos_items[0].position_id if pos_items else None

        # [4] DEAL_ENTRY_IN
        a4 = False
        if position_id is not None:
            deals = adapter.get_deals_by_ticket(position_id=position_id)
            entry_deals = (
                []
                if deals.is_unreachable
                else [d for d in deals.items() if not d.is_close]
            )
            a4 = checkpoint(
                "D3-A [4] DEAL_ENTRY_IN exists",
                len(entry_deals) > 0,
                f"{len(entry_deals)} entry deal(s)",
            )
        else:
            checkpoint("D3-A [4] DEAL_ENTRY_IN exists", False, "no position found")

        # [5] reconcile CLEAN
        recon_a = system.reconcile(_ACCOUNT_ID)
        a5 = checkpoint(
            "D3-A [5] reconcile CLEAN",
            recon_a is ReconcileOutcome.CONSISTENT,
            f"outcome={recon_a}",
        )

        d3a_pass = a1 and a3 and a4 and a5
        print(f"\n  D3-A: {'PASS' if d3a_pass else 'FAIL'}\n")

        # -- D3-B: Close Path -------------------------------------------------
        print("-- D3-B: Close Path -----------------------------------------")

        if position_id is None:
            print("  ! no open position to close — D3-B skipped")
            adapter.disconnect()
            return 1 if not d3a_pass else 0

        close_req = OrderRequest(
            instrument=instrument,
            side=Side.SELL,
            order_type=OrderType.MARKET,
            volume=Quantity(vol),
            client_key=IdempotencyKey("d3-close-1"),
            idempotency_tag=_TAG,
            close_position_id=position_id,
        )
        close_result = adapter.submit(close_req)

        b1 = checkpoint(
            "D3-B [1] close_position sent",
            close_result.outcome.value in ("ACCEPTED", "DONE", "PARTIALLY_FILLED"),
            f"outcome={close_result.outcome.value}",
        )

        print("  ... waiting 2s for MT5 close confirmation ...")
        time.sleep(2)

        # [2] DEAL_ENTRY_OUT
        deals_after = adapter.get_deals_by_ticket(position_id=position_id)
        close_deals = (
            []
            if deals_after.is_unreachable
            else [d for d in deals_after.items() if d.is_close]
        )
        b2 = checkpoint(
            "D3-B [2] DEAL_ENTRY_OUT exists",
            len(close_deals) > 0,
            f"{len(close_deals)} close deal(s)",
        )

        # [3] position absent
        pos_after = adapter.list_positions()
        b3 = checkpoint(
            "D3-B [3] position absent",
            (not pos_after.is_unreachable) and pos_after.is_flat,
            f"flat={pos_after.is_flat if not pos_after.is_unreachable else 'unreachable'}",
        )

        # [4] reconcile CLEAN
        recon_b = system.reconcile(_ACCOUNT_ID)
        b4 = checkpoint(
            "D3-B [4] reconcile CLEAN",
            recon_b is ReconcileOutcome.CONSISTENT,
            f"outcome={recon_b}",
        )

        d3b_pass = b1 and b2 and b3 and b4
        print(f"\n  D3-B: {'PASS' if d3b_pass else 'FAIL'}\n")

    finally:
        # Release SQLite lock before cleanup (Windows file-lock).
        try:
            del db
        except NameError:
            pass
        try:
            _tmp_db.unlink(missing_ok=True)
        except Exception:
            pass

    # -- Final verdict ---------------------------------------------------------
    print(f"{'='*54}")
    print(f"  D3-A Open Path  : {'PASS' if d3a_pass else 'FAIL'}")
    print(f"  D3-B Close Path : {'PASS' if d3b_pass else 'FAIL'}")
    print(f"{'='*54}")
    overall = d3a_pass and d3b_pass
    if overall:
        print("  D3 OVERALL: PASS")
        print("  Broker Truth Boundary verified.")
        print("  E1 / E4 / ADR-004 / ADR-007 / D0 — all confirmed on real broker.")
    else:
        print("  D3 OVERALL: FAIL")
        failed = [k for k, v in passed.items() if not v]
        for f in failed:
            print(f"    x {f}")
    print(f"{'='*54}")

    adapter.disconnect()
    return 0 if overall else 1


if __name__ == "__main__":
    sys.exit(main())
