from __future__ import annotations

from scalp.config.loader import (
    load_broker,
    load_inter_market,
    load_logging,
    load_ml,
    load_news_filter,
    load_risk,
    load_strategy,
    load_symbols,
    load_telegram,
)


def test_load_strategy_yaml() -> None:
    cfg = load_strategy()
    assert cfg.symbol == "XAUUSD"
    assert cfg.timeframes.entry == "M1"
    assert cfg.store_capacity.M1 == 5000
    assert cfg.confluence.diamond_threshold > 0
    assert cfg.confluence.silver_threshold < cfg.confluence.gold_threshold
    assert cfg.confluence.gold_threshold < cfg.confluence.diamond_threshold
    assert "london_open" in cfg.killzones


def test_load_risk_yaml() -> None:
    cfg = load_risk()
    assert cfg.position.max_concurrent >= 1
    assert 0 < cfg.position.total_exposure_cap_pct <= 1.0
    assert 2.0 <= cfg.stop_loss.target_price_move_usd <= 5.0
    assert cfg.stop_loss.floor_price_move_usd >= 2.0
    assert cfg.stop_loss.ceiling_price_move_usd <= 5.0
    assert len(cfg.take_profit.tier_targets_usd) >= 1
    assert sum(cfg.take_profit.tier_close_pcts) == 1.0
    assert cfg.adaptive_risk_table.max_risk_cap == 0.20
    assert len(cfg.adaptive_risk_table.tiers) == 6


def test_load_symbols_yaml() -> None:
    cfg = load_symbols()
    assert "exness_demo" in cfg.brokers
    assert "xm_demo" in cfg.brokers
    assert cfg.brokers["exness_demo"].xauusd.broker_symbol in ("XAUUSD", "XAUUSDm")
    assert cfg.brokers["xm_demo"].xauusd.broker_symbol == "GOLD"


def test_load_broker_yaml() -> None:
    cfg = load_broker("exness_demo")
    assert cfg.name == "exness_demo"
    assert cfg.order.filling_mode == "IOC"
    assert cfg.order.deviation_points == 20
    assert cfg.heartbeat.interval_seconds == 5.0


def test_load_telegram_yaml() -> None:
    cfg = load_telegram()
    assert cfg.enabled is True
    assert "today" in cfg.commands.enabled
    assert "halt" in cfg.commands.admin_only
    assert cfg.channel_alerts.order_opened is True


def test_load_logging_yaml() -> None:
    cfg = load_logging()
    assert cfg.console.enabled is True
    assert "app" in cfg.sinks
    assert "trades" in cfg.sinks
    assert "errors" in cfg.sinks


def test_load_ml_yaml() -> None:
    cfg = load_ml()
    assert cfg.enabled is True
    assert "setup_classifier" in cfg.models
    assert cfg.conformal.alpha == 0.10
    assert cfg.ollama.enabled is True


def test_load_news_filter_yaml() -> None:
    cfg = load_news_filter()
    assert cfg.enabled is True
    assert "USD" in cfg.blocked_currencies
    assert "NFP" in cfg.gold_specific_events
    assert cfg.pause_minutes_before == 30


def test_load_inter_market_yaml() -> None:
    cfg = load_inter_market()
    assert cfg.enabled is True
    assert cfg.dxy is not None
    assert cfg.us10y is not None
    assert cfg.dxy.confluence_weight == 3
