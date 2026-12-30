"""F7 entry counts: synthetic data only. Known divergences, no look-ahead, gates on cointegrated and independent series."""

from __future__ import annotations

import numpy as np
import pytest

from vektorix.backtest import f7_signals as f7


def _months(n_months: int, days: int = 21) -> np.ndarray:
    return np.repeat(np.arange(n_months), days)


def test_source_rule_opens_over_two_sigma_closes_at_crossing_and_reopens() -> None:
    month = _months(18)
    b = np.ones(len(month))
    a = 1 + 0.01 * np.where(np.arange(len(month)) % 2, 1.0, -1.0)
    a[0] = 1.0
    t0 = 12 * 21
    a[t0:] = 1.0
    a[t0 + 5 : t0 + 10] = 1.05  # opens on day 5
    a[t0 + 10] = 0.999  # crossing: closed, not reopened on the same day
    a[t0 + 20 : t0 + 25] = 0.95  # opens the other way
    e = f7.ggr_entries(a, b, month, 12, renormalise=False)
    assert [x.i - t0 for x in e] == [5, 20]
    assert f7.ggr_entries(a[: t0 + 5], b[: t0 + 5], month[: t0 + 5], 12, False) == []


def test_source_rule_needs_the_full_formation_period() -> None:
    month = _months(12) + 6
    x = np.linspace(1, 2, len(month))
    assert f7.ggr_entries(x, np.ones(len(x)), month, 12, True) == []


def _pair(n: int = 6000, seed: int = 3) -> tuple[np.ndarray, np.ndarray]:
    r = np.random.default_rng(seed)
    lb = 0.25 + np.cumsum(r.normal(0, 0.001, n))
    e = np.zeros(n)
    for i in range(1, n):
        e[i] = 0.8 * e[i - 1] + r.normal(0, 0.0004)
    return 0.05 + lb + e, lb


def test_rolling_fit_equals_direct_ols() -> None:
    la, lb = _pair(400)
    alpha, beta, sigma = f7.rolling_fit(la, lb, 120)
    slope, inter = np.polyfit(lb[180:300], la[180:300], 1)
    res = la[180:300] - inter - slope * lb[180:300]
    assert beta[299] == pytest.approx(slope, rel=1e-6)
    assert alpha[299] == pytest.approx(inter, rel=1e-6)
    assert sigma[299] == pytest.approx(res.std(ddof=1), rel=1e-6)


def test_future_does_not_change_past_entries() -> None:
    la, lb = _pair()
    cut = 3000
    full = [e.i for e in f7.z_entries(la, lb, 120, 2.0, ("B1", "B2a", "B2b", "B3")) if e.i < cut]
    assert full
    assert full == [
        e.i for e in f7.z_entries(la[:cut], lb[:cut], 120, 2.0, ("B1", "B2a", "B2b", "B3"))
    ]


def test_one_position_at_a_time_and_gates_only_remove() -> None:
    la, lb = _pair()
    alpha, beta, sigma = f7.rolling_fit(la, lb, 120)
    raw = len(f7.crossings((la - alpha - beta * lb) / sigma, 2.0))
    assert 0 < len(f7.z_entries(la, lb, 120, 2.0)) <= raw


def test_cointegration_gate_separates_related_and_independent_series() -> None:
    la, lb = _pair(480 * 40)
    r = np.random.default_rng(5)
    ind = 0.1 + np.cumsum(r.normal(0, 0.001, len(lb)))
    blocks = [slice(k, k + 480) for k in range(0, len(lb), 480)]
    assert np.mean([f7.gates(la[w], lb[w])["B1"] for w in blocks]) > 0.9
    assert np.mean([f7.gates(ind[w], lb[w])["B1"] for w in blocks]) < 0.2


def test_smallest_lot_pair() -> None:
    e = f7.Entry(0, 0.5, 0.002, 0.001)
    assert f7.smallest_loss_at_stop(e, 1000.0, 1000.0) == pytest.approx((2 * 1000 * 0.002, 2, 1))
    assert f7.smallest_loss_at_stop(f7.Entry(0, -0.2, 0.002, 0.001), 1000.0, 1000.0) is None
    assert f7.smallest_loss_at_stop(f7.Entry(0, 0.5, 0.002, 0.001), 1000.0, 90000.0) is None
