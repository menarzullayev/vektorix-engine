from __future__ import annotations

import json
from pathlib import Path

import pytest

from scalp.brokers.symbols import SymbolResolver
from scalp.config.models import (
    AdaptiveRiskConfig,
    AdaptiveRiskTier,
    BrokerSymbolMap,
    ColdStartConfig,
    MlConfidenceScalingConfig,
    SymbolSpec,
    SymbolsConfig,
)
from scalp.risk.adaptive_risk import AdaptiveRisk
from scalp.risk.sizer import PositionSizer


@pytest.fixture
def adaptive_cfg() -> AdaptiveRiskConfig:
    return AdaptiveRiskConfig(
        rolling_window_trades=20,
        bayesian_smoothing_prior_alpha=4.0,
        bayesian_smoothing_prior_beta=4.0,
        tiers=[
            AdaptiveRiskTier(wr_min=0.80, wr_max=1.01, risk_pct=0.20),
            AdaptiveRiskTier(wr_min=0.70, wr_max=0.80, risk_pct=0.15),
            AdaptiveRiskTier(wr_min=0.60, wr_max=0.70, risk_pct=0.10),
            AdaptiveRiskTier(wr_min=0.50, wr_max=0.60, risk_pct=0.05),
            AdaptiveRiskTier(wr_min=0.40, wr_max=0.50, risk_pct=0.02),
            AdaptiveRiskTier(wr_min=0.00, wr_max=0.40, risk_pct=0.005),
        ],
        ml_confidence_scaling=MlConfidenceScalingConfig(enabled=False),
        max_risk_cap=0.20,
        cold_start=ColdStartConfig(),
    )


def test_adaptive_risk_cold_start_neutral(tmp_path: Path, adaptive_cfg) -> None:
    state_path = tmp_path / "risk.json"
    ar = AdaptiveRisk(adaptive_cfg, state_path)
    wr = ar.current_wr()
    assert 0.49 <= wr <= 0.51


def test_adaptive_risk_after_wins(tmp_path: Path, adaptive_cfg) -> None:
    state_path = tmp_path / "risk.json"
    ar = AdaptiveRisk(adaptive_cfg, state_path)
    for _ in range(20):
        ar.record_outcome(True)
    wr = ar.current_wr()
    assert wr > 0.80
    assert ar.current_risk_pct() == 0.20


def test_adaptive_risk_after_losses(tmp_path: Path, adaptive_cfg) -> None:
    state_path = tmp_path / "risk.json"
    ar = AdaptiveRisk(adaptive_cfg, state_path)
    for _ in range(20):
        ar.record_outcome(False)
    wr = ar.current_wr()
    assert wr < 0.40
    assert ar.current_risk_pct() == 0.005
    assert ar.consecutive_losses() == 20


def test_adaptive_risk_persists_state(tmp_path: Path, adaptive_cfg) -> None:
    state_path = tmp_path / "risk.json"
    ar1 = AdaptiveRisk(adaptive_cfg, state_path)
    for _ in range(10):
        ar1.record_outcome(True)
    ar2 = AdaptiveRisk(adaptive_cfg, state_path)
    assert ar2.stats()["total_wins"] == 10


def _symbols_cfg() -> SymbolsConfig:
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
                )
            )
        }
    )


def test_sizer_computes_lot_size_for_5usd_sl() -> None:
    resolver = SymbolResolver(_symbols_cfg(), "exness_demo")
    sizer = PositionSizer(resolver)
    result = sizer.size(
        equity_usd=10000.0,
        risk_pct=0.15,
        entry_price=2450.00,
        sl_price=2445.00,
        logical_symbol="xauusd",
    )
    assert result.sl_points == 500
    assert result.lot_size == pytest.approx(3.0, abs=0.01)
    assert result.risk_usd == pytest.approx(1500.0, abs=10.0)


def test_sizer_handles_zero_sl_distance() -> None:
    resolver = SymbolResolver(_symbols_cfg(), "exness_demo")
    sizer = PositionSizer(resolver)
    result = sizer.size(
        equity_usd=10000.0,
        risk_pct=0.15,
        entry_price=2450.00,
        sl_price=2450.00,
        logical_symbol="xauusd",
    )
    assert result.sl_points == 0
    assert result.risk_usd == 0.0


def test_sizer_caps_at_max_lot() -> None:
    resolver = SymbolResolver(_symbols_cfg(), "exness_demo")
    sizer = PositionSizer(resolver)
    result = sizer.size(
        equity_usd=10_000_000.0,
        risk_pct=0.20,
        entry_price=2450.00,
        sl_price=2449.00,
        logical_symbol="xauusd",
    )
    assert result.lot_size <= 100.0
