from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scalp.state.repository import Repository


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(tmp_path / "state.sqlite")


def test_insert_and_get_open_position(repo: Repository) -> None:
    now = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    repo.insert_position(
        ticket=100,
        signal_id="sig1",
        tier_index=0,
        symbol="XAUUSDm",
        side="long",
        lot_size=1.0,
        entry_price=2450.0,
        sl_price=2445.0,
        tp_price=2455.0,
        magic=1150,
        time_open=now,
    )
    rows = repo.get_open_positions()
    assert len(rows) == 1
    assert rows[0]["ticket"] == 100
    assert rows[0]["status"] == "open"


def test_close_position(repo: Repository) -> None:
    now = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    repo.insert_position(
        ticket=100, signal_id="s", tier_index=0, symbol="X", side="long",
        lot_size=1.0, entry_price=2450.0, sl_price=None, tp_price=None,
        magic=1150, time_open=now,
    )
    repo.close_position(100)
    assert repo.get_open_positions() == []


def test_trade_records_since(repo: Repository) -> None:
    t0 = datetime(2026, 5, 15, 10, 0, tzinfo=timezone.utc)
    t1 = t0 + timedelta(minutes=30)
    repo.insert_trade_record(
        ticket=200, signal_id="s", tier_index=0, symbol="X", side="long",
        lot_size=1.0, entry_price=2450.0, exit_price=2455.0,
        sl_price=2445.0, tp_price=2455.0, profit=500.0, swap=0.0, commission=-7.0,
        magic=1150, time_open=t0, time_close=t1, won=True,
    )
    rows = repo.trade_records_since(t0.isoformat())
    assert len(rows) == 1
    assert rows[0]["profit"] == 500.0
    assert rows[0]["won"] == 1


def test_signal_insert_idempotent(repo: Repository) -> None:
    t = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    for _ in range(3):
        repo.insert_signal(
            signal_id="abc",
            timestamp=t,
            symbol="XAUUSD",
            direction="long",
            entry_price=2450.0,
            sl_price=2445.0,
            tp_prices=[2455.0],
            tier="gold",
            confluence_score=22,
            confluence_max=28,
            confluence_breakdown={"h4_bias": 2},
            setup_type="x",
            reason="x",
            htf_bias="bullish",
            killzone="ny_open",
            in_silver_bullet=False,
            accepted=True,
        )


def test_equity_snapshot(repo: Repository) -> None:
    t = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    repo.insert_equity_snapshot(t, 10000.0, 10500.0, 500.0, 9500.0)
    repo.insert_equity_snapshot(t, 10000.0, 10600.0, 600.0, 9400.0)
