"""BT1-01 tests: SymbolSpec.contract_size + TradeRecord.raw_pnl formula."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from vektorix.backtest.runner import TradeRecord
from vektorix.core.shared_kernel import ContractError, Side, Timestamp
from vektorix.ports.broker import FillingMode, SymbolSpec

_TS = Timestamp(datetime(2025, 1, 6, 9, 0, tzinfo=UTC))
_TS2 = Timestamp(datetime(2025, 1, 6, 10, 0, tzinfo=UTC))


# ── SymbolSpec.contract_size ──────────────────────────────────────────────────

def test_symbol_spec_default_contract_size() -> None:
    spec = SymbolSpec(symbol="USDJPY", filling_modes=frozenset({FillingMode.IOC}))
    assert spec.contract_size == Decimal("1")


def test_symbol_spec_xauusd_contract_size() -> None:
    spec = SymbolSpec(
        symbol="XAUUSD",
        filling_modes=frozenset({FillingMode.IOC}),
        contract_size=Decimal("100"),
    )
    assert spec.contract_size == Decimal("100")


def test_symbol_spec_contract_size_zero_rejected() -> None:
    with pytest.raises(ContractError, match="contract_size must be > 0"):
        SymbolSpec(
            symbol="XAUUSD",
            filling_modes=frozenset({FillingMode.IOC}),
            contract_size=Decimal("0"),
        )


def test_symbol_spec_contract_size_negative_rejected() -> None:
    with pytest.raises(ContractError, match="contract_size must be > 0"):
        SymbolSpec(
            symbol="XAUUSD",
            filling_modes=frozenset({FillingMode.IOC}),
            contract_size=Decimal("-100"),
        )


# ── TradeRecord.raw_pnl ───────────────────────────────────────────────────────

def _trade(
    side: Side,
    entry: str,
    exit_: str,
    volume: str = "0.01",
    contract_size: str = "100",
) -> TradeRecord:
    return TradeRecord(
        side=side,
        entry_price=Decimal(entry),
        exit_price=Decimal(exit_),
        volume=Decimal(volume),
        contract_size=Decimal(contract_size),
        open_ts=_TS,
        close_ts=_TS2,
    )


def test_raw_pnl_long_profit() -> None:
    # BUY at 2000, exit at 2010, 0.01 lot, contract_size=100
    # (2010 - 2000) x 0.01 x 100 = 10
    t = _trade(Side.BUY, "2000", "2010")
    assert t.raw_pnl == Decimal("10")


def test_raw_pnl_long_loss() -> None:
    # BUY at 2000, exit at 1990 → loss
    # (1990 - 2000) x 0.01 x 100 = -10
    t = _trade(Side.BUY, "2000", "1990")
    assert t.raw_pnl == Decimal("-10")


def test_raw_pnl_short_profit() -> None:
    # SELL at 2010, exit at 2000 → price fell → profit
    # -(2000 - 2010) x 0.01 x 100 = 10
    t = _trade(Side.SELL, "2010", "2000")
    assert t.raw_pnl == Decimal("10")


def test_raw_pnl_short_loss() -> None:
    # SELL at 2000, exit at 2010 → price rose → loss
    # -(2010 - 2000) x 0.01 x 100 = -10
    t = _trade(Side.SELL, "2000", "2010")
    assert t.raw_pnl == Decimal("-10")


def test_raw_pnl_contract_size_1_no_scaling() -> None:
    # Without contract_size (=1): P&L = price_diff x volume only
    t = _trade(Side.BUY, "2000", "2010", volume="1.0", contract_size="1")
    assert t.raw_pnl == Decimal("10")


def test_raw_pnl_volume_scales_linearly() -> None:
    # 0.10 lot vs 0.01 lot: same entry/exit, 10x volume → 10x P&L
    t1 = _trade(Side.BUY, "2000", "2010", volume="0.01")
    t10 = _trade(Side.BUY, "2000", "2010", volume="0.10")
    assert t10.raw_pnl == t1.raw_pnl * 10


def test_raw_pnl_zero_on_breakeven() -> None:
    t = _trade(Side.BUY, "2000", "2000")
    assert t.raw_pnl == Decimal("0")
