from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from scalp.brokers.symbols import SymbolResolver
from scalp.config.models import (
    BrokerSymbolMap,
    ConfluenceConfig,
    KillzoneWindow,
    StrategyConfig,
    SymbolSpec,
    SymbolsConfig,
)
from scalp.core.clock import Clock
from scalp.core.events import Bar, Timeframe
from scalp.data.store import MultiTimeframeStore
from scalp.strategy.ict_scalper import ICTScalper


def _make_bars(count: int, start_price: float = 2450.0, drop: float = 0.5) -> list[Bar]:
    t0 = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    bars = []
    for i in range(count):
        p = start_price - drop * i
        bars.append(
            Bar(
                time=t0 + timedelta(minutes=i),
                open=p,
                high=p + 0.3,
                low=p - 0.3,
                close=p - 0.1,
                tick_volume=100 + (i % 20),
            )
        )
    return bars


def _make_strategy_cfg() -> StrategyConfig:
    cfg = StrategyConfig(
        symbol="XAUUSD",
        killzones={
            "london_open": KillzoneWindow(
                start="00:00", end="23:59", tz="UTC", tradable=True, priority="primary"
            ),
        },
        confluence=ConfluenceConfig(
            diamond_threshold=100,
            gold_threshold=100,
            silver_threshold=100,
            layers={"htf_bias": 4},
        ),
    )
    return cfg


def _make_resolver() -> SymbolResolver:
    cfg = SymbolsConfig(
        brokers={
            "exness_demo": BrokerSymbolMap(
                xauusd=SymbolSpec(
                    broker_symbol="XAUUSD",
                    digits=2,
                    point=0.01,
                    contract_size=100,
                    min_lot=0.01,
                    max_lot=100.0,
                    lot_step=0.01,
                    tick_value_usd=1.0,
                ),
            )
        }
    )
    return SymbolResolver(cfg, "exness_demo")


def test_evaluate_all_taps_does_not_crash_with_no_taps() -> None:
    cfg = _make_strategy_cfg()
    clock = Clock()
    resolver = _make_resolver()
    scalper = ICTScalper(
        cfg=cfg,
        clock=clock,
        resolver=resolver,
        sl_target_usd=5.0,
        sl_floor_usd=5.0,
        sl_ceiling_usd=5.0,
        tp_targets_usd=[10.0],
    )

    store = MultiTimeframeStore(cfg.store_capacity)
    for tf in [
        Timeframe.W1,
        Timeframe.D1,
        Timeframe.H4,
        Timeframe.H1,
        Timeframe.M15,
        Timeframe.M5,
        Timeframe.M1,
    ]:
        store.replace(tf, _make_bars(100))

    now = datetime(2026, 5, 15, 12, 30, tzinfo=timezone.utc)
    signals = scalper.evaluate_all_taps(store, current_price=2440.0, now_utc=now)
    assert isinstance(signals, list)


def test_update_pois_does_not_crash() -> None:
    cfg = _make_strategy_cfg()
    clock = Clock()
    resolver = _make_resolver()
    scalper = ICTScalper(
        cfg=cfg, clock=clock, resolver=resolver,
        sl_target_usd=5.0, sl_floor_usd=5.0, sl_ceiling_usd=5.0,
        tp_targets_usd=[10.0],
    )
    store = MultiTimeframeStore(cfg.store_capacity)
    for tf in [Timeframe.M15, Timeframe.M5, Timeframe.M1]:
        store.replace(tf, _make_bars(200))
    now = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    scalper.update_pois(store, now)


def test_full_signal_pipeline_does_not_raise_nameerror() -> None:
    cfg = _make_strategy_cfg()
    clock = Clock()
    resolver = _make_resolver()
    scalper = ICTScalper(
        cfg=cfg, clock=clock, resolver=resolver,
        sl_target_usd=5.0, sl_floor_usd=5.0, sl_ceiling_usd=5.0,
        tp_targets_usd=[10.0],
    )
    store = MultiTimeframeStore(cfg.store_capacity)
    for tf in [
        Timeframe.W1, Timeframe.D1, Timeframe.H4, Timeframe.H1,
        Timeframe.M15, Timeframe.M5, Timeframe.M1,
    ]:
        store.replace(tf, _make_bars(200, start_price=2450.0, drop=0.3))

    now = datetime(2026, 5, 15, 12, 0, tzinfo=timezone.utc)
    scalper.update_pois(store, now)
    later = now + timedelta(minutes=5)
    scalper.evaluate_all_taps(store, current_price=2435.0, now_utc=later)
