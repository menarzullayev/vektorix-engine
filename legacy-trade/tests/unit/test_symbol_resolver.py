from __future__ import annotations

import pytest

from scalp.brokers.symbols import SymbolResolver
from scalp.config.models import BrokerSymbolMap, SymbolSpec, SymbolsConfig
from scalp.core.exceptions import SymbolNotFoundError


def _cfg() -> SymbolsConfig:
    return SymbolsConfig(
        brokers={
            "exness_demo": BrokerSymbolMap(
                xauusd=SymbolSpec(
                    broker_symbol="XAUUSDm",
                    digits=2,
                    point=0.01,
                    contract_size=100,
                    min_lot=0.01,
                    max_lot=100.0,
                    lot_step=0.01,
                    tick_value_usd=1.0,
                ),
            ),
            "xm_demo": BrokerSymbolMap(
                xauusd=SymbolSpec(
                    broker_symbol="GOLD",
                    digits=2,
                    point=0.01,
                    contract_size=100,
                    min_lot=0.01,
                    max_lot=50.0,
                    lot_step=0.01,
                    tick_value_usd=1.0,
                ),
            ),
        }
    )


def test_resolver_maps_xauusd_per_broker() -> None:
    cfg = _cfg()
    exness = SymbolResolver(cfg, "exness_demo")
    xm = SymbolResolver(cfg, "xm_demo")
    assert exness.broker_symbol("xauusd") == "XAUUSDm"
    assert xm.broker_symbol("xauusd") == "GOLD"


def test_resolver_unknown_broker_raises() -> None:
    cfg = _cfg()
    with pytest.raises(SymbolNotFoundError):
        SymbolResolver(cfg, "fake_broker")


def test_resolver_unknown_symbol_raises() -> None:
    cfg = _cfg()
    resolver = SymbolResolver(cfg, "exness_demo")
    with pytest.raises(SymbolNotFoundError):
        resolver.resolve("eurusd")


def test_usd_to_points_gold() -> None:
    cfg = _cfg()
    resolver = SymbolResolver(cfg, "exness_demo")
    assert resolver.usd_to_points("xauusd", 5.0) == 500
    assert resolver.usd_to_points("xauusd", 25.0) == 2500


def test_points_to_usd_gold() -> None:
    cfg = _cfg()
    resolver = SymbolResolver(cfg, "exness_demo")
    assert resolver.points_to_usd("xauusd", 500) == pytest.approx(5.0)


def test_round_price_to_digits() -> None:
    cfg = _cfg()
    resolver = SymbolResolver(cfg, "exness_demo")
    assert resolver.round_price("xauusd", 2453.236789) == 2453.24
    assert resolver.round_price("xauusd", 2453.234999) == 2453.23


def test_round_lot_respects_step_and_bounds() -> None:
    cfg = _cfg()
    resolver = SymbolResolver(cfg, "exness_demo")
    assert resolver.round_lot("xauusd", 0.0234) == 0.02
    assert resolver.round_lot("xauusd", 200.0) == 100.0
    assert resolver.round_lot("xauusd", 0.001) == 0.01
