"""Bootstrap and R levels of the F6 signal report (synthetic numbers)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

spec = importlib.util.spec_from_file_location(
    "f6_signal_report", Path(__file__).parents[2] / "scripts" / "f6_signal_report.py"
)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


def test_bootstrap_interval_covers_the_mean_and_is_seeded() -> None:
    x = np.array([1.0, -1.0, 1.0, 1.0, -1.0, 1.0, 1.0, -1.0, 1.0, 1.0])
    a = mod.bootstrap_mean_ci(x, np.random.default_rng(1))
    b = mod.bootstrap_mean_ci(x, np.random.default_rng(1))
    assert a == b and a[0] == pytest.approx(0.4) and a[1] < 0.4 < a[2] and a[1] >= -1 and a[2] <= 1
    assert np.isnan(mod.bootstrap_mean_ci(np.array([1.0]), np.random.default_rng(1))[1])


def test_r_levels_order_precost_gross_net() -> None:
    row = {
        "swap_usd": -1.0,
        "side": 1,
        "initial_risk_usd": 100.0,
        "spread_entry": 20,
        "steps": 10,
        "gross_usd": 30.0,
        "net_usd": 25.0,
    }
    r = mod.trade_r(
        [row], "EURUSD"
    )  # step_value 0.01 USD per point per step: spread 20 * 10 * 0.01 = 2 USD
    assert (
        r["net"][0] == pytest.approx(0.25)
        and r["gross"][0] == pytest.approx(0.30)
        and r["precost"][0] == pytest.approx(0.32)
    )


def test_gold_short_credit_is_taken_as_zero_and_boundaries_are_counted() -> None:
    row = {
        "initial_risk_usd": 10.0,
        "spread_entry": 0,
        "steps": 1,
        "gross_usd": 0.0,
        "net_usd": 3.0,
        "swap_usd": 2.0,
        "side": -1,
    }
    assert mod.trade_r([row], "XAUUSD")["net"][0] == pytest.approx(
        0.1
    )  # +3 USD minus the 2 USD credit the broker does not pay
    assert mod.trade_r([row], "EURUSD")["net"][0] == pytest.approx(
        0.3
    )  # other symbols are untouched
    t = mod.BOUNDARIES_MS["2022-10-01"]
    assert mod.open_at_boundaries(
        [{"entry_ms": t - 1, "exit_ms": t + 1}, {"entry_ms": t + 1, "exit_ms": t + 5}]
    ) == {"2022-10-01": 1, "2023-04-01": 0, "2023-10-01": 0}
