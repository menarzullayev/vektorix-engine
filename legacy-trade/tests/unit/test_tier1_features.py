from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from scalp.config.models import NewsFilterConfig, NewsSourceConfig
from scalp.risk.filters.news_fetcher import ForexFactoryFetcher, NewsAutoSync
from scalp.risk.filters.news import NewsCalendar
from scalp.state.repository import Repository


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(tmp_path / "state.sqlite")


def _ins_trade(
    repo: Repository, ticket: int, setup_type: str, won: bool, offset_min: int = 0
) -> None:
    t = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc) + timedelta(minutes=offset_min)
    repo.insert_signal(
        signal_id=f"sig-{ticket}",
        timestamp=t,
        symbol="XAUUSD",
        direction="long",
        entry_price=2450.0,
        sl_price=2445.0,
        tp_prices=[2455.0],
        tier="gold",
        confluence_score=12,
        confluence_max=19,
        confluence_breakdown={},
        setup_type=setup_type,
        reason="",
        htf_bias="bullish",
        killzone="ny_open",
        in_silver_bullet=False,
        accepted=True,
    )
    repo.insert_trade_record(
        ticket=ticket,
        signal_id=f"sig-{ticket}",
        tier_index=0,
        symbol="X",
        side="long",
        lot_size=1.0,
        entry_price=2450.0,
        exit_price=2455.0 if won else 2445.0,
        sl_price=2445.0,
        tp_price=2455.0,
        profit=500.0 if won else -500.0,
        swap=0.0,
        commission=-7.0,
        magic=1150,
        time_open=t,
        time_close=t + timedelta(minutes=30),
        won=won,
    )


def test_setup_type_stats_empty(repo: Repository) -> None:
    samples, wins, wr = repo.setup_type_stats("unknown", 30)
    assert samples == 0
    assert wins == 0
    assert wr == 0.5


def test_setup_type_stats_with_data(repo: Repository) -> None:
    setup = "M15_OB_Bull_LondonOpen_Sweep_Refined"
    for i in range(10):
        _ins_trade(repo, ticket=100 + i, setup_type=setup, won=True, offset_min=i)
    for i in range(5):
        _ins_trade(repo, ticket=200 + i, setup_type=setup, won=False, offset_min=20 + i)
    samples, wins, wr = repo.setup_type_stats(setup, 30)
    assert samples == 15
    assert wins == 10
    assert wr == pytest.approx(10 / 15, abs=0.001)


def test_setup_type_smoothed_wr(repo: Repository) -> None:
    setup = "M15_FVG_Bear_NYOpen_Sweep_Raw"
    samples, smoothed = repo.setup_type_smoothed_wr(setup, 30)
    assert samples == 0
    assert 0.49 < smoothed < 0.51

    _ins_trade(repo, ticket=300, setup_type=setup, won=True, offset_min=0)
    _ins_trade(repo, ticket=301, setup_type=setup, won=True, offset_min=1)
    samples, smoothed = repo.setup_type_smoothed_wr(setup, 30)
    assert samples == 2
    assert smoothed > 0.5


def test_setup_type_isolated_per_type(repo: Repository) -> None:
    _ins_trade(repo, ticket=400, setup_type="A", won=True, offset_min=0)
    _ins_trade(repo, ticket=401, setup_type="A", won=True, offset_min=1)
    _ins_trade(repo, ticket=500, setup_type="B", won=False, offset_min=2)
    s_a, w_a, wr_a = repo.setup_type_stats("A", 30)
    s_b, w_b, wr_b = repo.setup_type_stats("B", 30)
    assert s_a == 2 and wr_a == 1.0
    assert s_b == 1 and wr_b == 0.0


def test_news_autosync_disabled_when_no_source() -> None:
    cfg = NewsFilterConfig(enabled=True, sources={})
    sync = NewsAutoSync(NewsCalendar(), cfg)
    assert sync.enabled is False
    assert sync.refresh() == 0


def test_news_autosync_enabled_when_forexfactory_in_config() -> None:
    cfg = NewsFilterConfig(
        enabled=True,
        sources={
            "forexfactory": NewsSourceConfig(enabled=True, url="", refresh_minutes=30)
        },
    )
    sync = NewsAutoSync(NewsCalendar(), cfg)
    assert sync.enabled is True


def test_forex_factory_fetcher_parses_high_impact() -> None:
    ff = ForexFactoryFetcher(gold_event_keywords=[], blocked_currencies=["USD"])
    items = [
        {"title": "NFP", "country": "USD", "impact": "high", "date": "2026-05-16T12:30:00-04:00"},
        {"title": "Random", "country": "EUR", "impact": "high", "date": "2026-05-16T12:30:00-04:00"},
        {"title": "Low impact", "country": "USD", "impact": "low", "date": "2026-05-16T12:30:00-04:00"},
    ]
    parsed = [ff._parse_item(i) for i in items]
    parsed = [p for p in parsed if p is not None]
    assert len(parsed) == 1
    assert parsed[0][2] == "NFP"


def test_forex_factory_fetcher_keyword_match_for_low_impact() -> None:
    ff = ForexFactoryFetcher(
        gold_event_keywords=["fomc"], blocked_currencies=["USD"]
    )
    item = {
        "title": "FOMC Member Speech",
        "country": "USD",
        "impact": "medium",
        "date": "2026-05-16T14:00:00-04:00",
    }
    parsed = ff._parse_item(item)
    assert parsed is not None
    assert "FOMC" in parsed[2]
