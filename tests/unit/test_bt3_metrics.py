"""BT-3 unit tests: BacktestResult new metrics (profit_factor, final_equity,
yearly_returns, equity_curve). Offline — synthetic data only."""

from __future__ import annotations

import itertools
from datetime import UTC, datetime
from decimal import Decimal

from vektorix.backtest.runner import BacktestResult, TradeRecord
from vektorix.core.shared_kernel import Currency, Money, Side, Timestamp

_USD = Currency("USD")
_INIT = Money(Decimal("5000"), _USD)


def _ts(year: int, month: int = 1, day: int = 1) -> Timestamp:
    return Timestamp(datetime(year, month, day, 12, 0, tzinfo=UTC))


def _trade(
    pnl_target: Decimal,
    side: Side = Side.BUY,
    year: int = 2023,
    volume: str = "0.01",
    contract_size: str = "100",
) -> TradeRecord:
    """Construct a TradeRecord that produces a given raw_pnl."""
    cs = Decimal(contract_size)
    vol = Decimal(volume)
    # raw_pnl = diff * vol * cs  →  diff = pnl / (vol * cs)
    diff = pnl_target / (vol * cs) if (vol * cs) != 0 else Decimal(0)
    entry = Decimal("2000")
    exit_ = entry + diff if side is Side.BUY else entry - diff
    return TradeRecord(
        side=side,
        entry_price=entry,
        exit_price=exit_,
        volume=vol,
        contract_size=cs,
        open_ts=_ts(year, 1, 1),
        close_ts=_ts(year, 6, 1),
    )


def _result(trades: list[TradeRecord]) -> BacktestResult:
    return BacktestResult(
        bars_processed=100,
        signals_emitted=len(trades) * 2,
        trades=trades,
        reconcile_anomalies=0,
        risk_halts=0,
        risk_rejects=0,
        initial_balance=_INIT,
    )


# ── profit_factor ─────────────────────────────────────────────────────────────

def test_profit_factor_simple() -> None:
    # 2 winning trades +$100 each, 1 losing trade -$50 → PF = 200 / 50 = 4.0
    r = _result([
        _trade(Decimal("100")),
        _trade(Decimal("100")),
        _trade(Decimal("-50")),
    ])
    assert r.profit_factor == Decimal("4.0")


def test_profit_factor_no_losses() -> None:
    r = _result([_trade(Decimal("100")), _trade(Decimal("50"))])
    assert r.profit_factor == Decimal("Inf")


def test_profit_factor_no_wins() -> None:
    r = _result([_trade(Decimal("-100")), _trade(Decimal("-50"))])
    assert r.profit_factor == Decimal(0)


def test_profit_factor_no_trades() -> None:
    r = _result([])
    assert r.profit_factor == Decimal(0)


def test_profit_factor_breakeven() -> None:
    # Equal gross profit and gross loss → PF = 1.0
    r = _result([_trade(Decimal("100")), _trade(Decimal("-100"))])
    assert r.profit_factor == Decimal("1.0")


# ── final_equity ─────────────────────────────────────────────────────────────

def test_final_equity_gain() -> None:
    r = _result([_trade(Decimal("500")), _trade(Decimal("300"))])
    assert r.final_equity.amount == Decimal("5800")
    assert r.final_equity.currency == _USD


def test_final_equity_loss() -> None:
    r = _result([_trade(Decimal("-200"))])
    assert r.final_equity.amount == Decimal("4800")


def test_final_equity_no_trades() -> None:
    r = _result([])
    assert r.final_equity.amount == _INIT.amount


def test_return_pct_gain() -> None:
    r = _result([_trade(Decimal("1000"))])
    assert r.return_pct == Decimal("20")  # $1000 / $5000 * 100


def test_return_pct_loss() -> None:
    r = _result([_trade(Decimal("-500"))])
    assert r.return_pct == Decimal("-10")  # -$500 / $5000 * 100


# ── yearly_returns ────────────────────────────────────────────────────────────

def test_yearly_returns_single_year() -> None:
    r = _result([_trade(Decimal("200"), year=2022), _trade(Decimal("-50"), year=2022)])
    yr = r.yearly_returns()
    assert list(yr.keys()) == [2022]
    assert yr[2022] == Decimal("150")


def test_yearly_returns_multi_year() -> None:
    r = _result([
        _trade(Decimal("400"), year=2020),
        _trade(Decimal("600"), year=2021),
        _trade(Decimal("-100"), year=2021),
        _trade(Decimal("200"), year=2022),
    ])
    yr = r.yearly_returns()
    assert yr[2020] == Decimal("400")
    assert yr[2021] == Decimal("500")
    assert yr[2022] == Decimal("200")
    # Keys are sorted ascending
    assert list(yr.keys()) == sorted(yr.keys())


def test_yearly_returns_empty() -> None:
    r = _result([])
    assert r.yearly_returns() == {}


# ── equity_curve ─────────────────────────────────────────────────────────────

def test_equity_curve_length() -> None:
    r = _result([_trade(Decimal("100")), _trade(Decimal("-50")), _trade(Decimal("200"))])
    curve = r.equity_curve()
    assert len(curve) == 3


def test_equity_curve_running_balance() -> None:
    r = _result([
        _trade(Decimal("100")),
        _trade(Decimal("-200")),
        _trade(Decimal("300")),
    ])
    curve = r.equity_curve()
    _, eq0 = curve[0]
    _, eq1 = curve[1]
    _, eq2 = curve[2]
    assert eq0 == Decimal("5100")
    assert eq1 == Decimal("4900")
    assert eq2 == Decimal("5200")


def test_equity_curve_timestamps_ascending() -> None:
    trades = [
        _trade(Decimal("100"), year=2021),
        _trade(Decimal("50"), year=2022),
        _trade(Decimal("-30"), year=2023),
    ]
    r = _result(trades)
    curve = r.equity_curve()
    for (t1, _), (t2, _) in itertools.pairwise(curve):
        assert t1 <= t2


def test_equity_curve_empty() -> None:
    r = _result([])
    assert r.equity_curve() == []


# ── max_drawdown_pct ─────────────────────────────────────────────────────────

def test_max_drawdown_pct() -> None:
    # Peak at +$500 then drop to -$200 → max_dd_raw = $700, pct = 700/5000 * 100 = 14%
    r = _result([
        _trade(Decimal("500")),
        _trade(Decimal("-700")),
    ])
    assert r.max_drawdown_raw == Decimal("700")
    assert r.max_drawdown_pct == Decimal("14")


# ── summary format ────────────────────────────────────────────────────────────

def test_summary_contains_required_fields() -> None:
    r = _result([_trade(Decimal("200"), year=2023), _trade(Decimal("-100"), year=2023)])
    s = r.summary()
    for field in ("bars_processed", "trade_count", "win_rate", "profit_factor",
                  "final_equity", "total_pnl", "max_drawdown",
                  "reconcile_anomalies", "2023"):
        assert field in s, f"'{field}' missing from summary"
