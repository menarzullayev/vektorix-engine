"""Unit tests for vektorix.backtest.selection_stats.

Synthetic data only (seeded numpy generators); no market data.  Small-sample versions of the
Monte Carlo study: bounds are loose but meaningful.  The full-size study (1000 datasets per
cell) is a separate scratch script and is reported in the research notes, not run here.
"""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

from vektorix.backtest import selection_stats as ss

pytestmark = pytest.mark.unit

ANN = math.sqrt(252.0)


def _ar1(rng: np.random.Generator, n: int, phi: float, burn: int = 200) -> np.ndarray:
    e = rng.normal(size=n + burn)
    x = np.zeros(n + burn)
    for i in range(1, n + burn):
        x[i] = phi * x[i - 1] + e[i]
    out: np.ndarray = x[burn:]
    return out


def _noise(rng: np.random.Generator, t: int, k: int, sig: float = 0.01) -> np.ndarray:
    out: np.ndarray = rng.normal(0.0, sig, size=(t, k))
    return out


# ------------------------------------------------------------------ normal helpers


@pytest.mark.parametrize(
    ("p", "expected"),
    [
        (0.5, 0.0),
        (0.975, 1.959963984540054),
        (0.95, 1.6448536269514722),
        (0.999, 3.090232306167813),
        (0.01, -2.3263478740408408),
        (1e-8, -5.612001244174789),
    ],
)
def test_norm_ppf_matches_tabulated_values(p: float, expected: float) -> None:
    assert ss.norm_ppf(p) == pytest.approx(expected, abs=1e-9)


def test_norm_cdf_ppf_roundtrip_and_domain() -> None:
    for p in (1e-6, 0.03, 0.3, 0.7, 0.999999):
        assert ss.norm_cdf(ss.norm_ppf(p)) == pytest.approx(p, rel=1e-9)
    for bad in (0.0, 1.0, -0.1, 1.5):
        with pytest.raises(ValueError):
            ss.norm_ppf(bad)


# ------------------------------------------------------------------ stationary bootstrap


def test_stationary_bootstrap_shape_range_and_reproducible() -> None:
    a = ss.stationary_bootstrap_indices(100, 5.0, 50, np.random.default_rng(3))
    b = ss.stationary_bootstrap_indices(100, 5.0, 50, np.random.default_rng(3))
    c = ss.stationary_bootstrap_indices(100, 5.0, 50, np.random.default_rng(4))
    assert a.shape == (50, 100)
    assert a.dtype == np.int64
    assert np.min(a) >= 0 and np.max(a) <= 99
    assert np.array_equal(a, b)
    assert not np.array_equal(a, c)


@pytest.mark.parametrize("mean_block", [1.0, 4.0, 12.0, 40.0])
def test_stationary_bootstrap_mean_block_length(mean_block: float) -> None:
    n = 600
    idx = ss.stationary_bootstrap_indices(n, mean_block, 600, np.random.default_rng(11))
    breaks = idx[:, 1:] != (idx[:, :-1] + 1) % n
    blocks_per_row = 1.0 + breaks.sum(axis=1)
    measured = float(np.mean(n / blocks_per_row))
    # E[#breaks] = (n-1) p (1 - 1/n): measured mean length is within a few % of mean_block
    assert measured == pytest.approx(mean_block, rel=0.07)


def test_stationary_bootstrap_wraps_circularly() -> None:
    n = 20
    idx = ss.stationary_bootstrap_indices(n, 50.0, 400, np.random.default_rng(5))
    wrapped = (idx[:, :-1] == n - 1) & (idx[:, 1:] == 0)
    assert wrapped.any()


def test_stationary_bootstrap_iid_when_block_is_one() -> None:
    n = 50
    idx = ss.stationary_bootstrap_indices(n, 1.0, 2000, np.random.default_rng(6))
    cont = float(np.mean(idx[:, 1:] == (idx[:, :-1] + 1) % n))
    assert cont == pytest.approx(1.0 / n, abs=0.005)
    # every position is hit about equally often
    freq = np.bincount(idx.ravel(), minlength=n) / idx.size
    assert np.max(freq) < 1.15 / n and np.min(freq) > 0.85 / n


def test_stationary_bootstrap_validation() -> None:
    rng = np.random.default_rng(0)
    with pytest.raises(ValueError):
        ss.stationary_bootstrap_indices(0, 5.0, 10, rng)
    with pytest.raises(ValueError):
        ss.stationary_bootstrap_indices(10, 0.5, 10, rng)
    with pytest.raises(ValueError):
        ss.stationary_bootstrap_indices(10, float("nan"), 10, rng)
    with pytest.raises(ValueError):
        ss.stationary_bootstrap_indices(10, 5.0, 0, rng)
    with pytest.raises(TypeError):
        ss.stationary_bootstrap_indices(10, 5.0, 10, np.random.RandomState(0))  # type: ignore[arg-type]


# ------------------------------------------------------------------ Politis-White


def test_politis_white_increases_with_phi_and_is_near_ar1_optimum() -> None:
    n = 1000
    med: dict[float, float] = {}
    for phi in (0.0, 0.5, 0.9):
        rng = np.random.default_rng(100 + int(phi * 10))
        med[phi] = float(
            np.median([ss.politis_white_block_length(_ar1(rng, n, phi)) for _ in range(40)])
        )
    assert med[0.0] < med[0.5] < med[0.9]
    for phi in (0.5, 0.9):
        theory = (2.0 * phi / (1.0 - phi**2)) ** (2.0 / 3.0) * n ** (1.0 / 3.0)
        assert 0.5 * theory < med[phi] < 1.6 * theory
    assert med[0.0] < 4.0  # white noise: essentially no blocking needed


def test_block_length_applies_lower_bound_and_rounds() -> None:
    rng = np.random.default_rng(1)
    white = rng.normal(size=500)
    assert ss.block_length(white) == 5
    assert ss.block_length(white, minimum=1) >= 1
    x = _ar1(rng, 1000, 0.8)
    b = ss.block_length(x)
    assert isinstance(b, int)
    assert b > 5
    assert b == max(round(ss.politis_white_block_length(x)), 5)


def test_politis_white_constant_short_and_nan_inputs() -> None:
    assert ss.politis_white_block_length(np.full(100, 0.3)) == 1.0
    assert ss.block_length(np.zeros(100)) == 5
    with pytest.raises(ValueError):
        ss.politis_white_block_length(np.arange(10.0))
    bad = np.arange(50.0)
    bad[3] = np.nan
    with pytest.raises(ValueError):
        ss.politis_white_block_length(bad)
    with pytest.raises(ValueError):
        ss.politis_white_block_length(np.zeros((10, 10)))
    with pytest.raises(ValueError):
        ss.block_length(np.arange(50.0), minimum=0)


def test_spa_block_length_ignores_constant_columns() -> None:
    rng = np.random.default_rng(2)
    x = np.column_stack([_ar1(rng, 600, 0.7), np.zeros(600)])
    assert ss.spa_block_length(x) == ss.block_length(x[:, 0])
    assert ss.spa_block_length(np.zeros((100, 3))) == 5


# ------------------------------------------------------------------ SPA / Reality Check


def _spa(x: np.ndarray, seed: int = 0, block: float = 5.0, b: int = 300) -> ss.SpaResult:
    return ss.spa_test(x, block, b, np.random.default_rng(seed))


def test_spa_basic_properties_and_reproducibility() -> None:
    x = _noise(np.random.default_rng(1), 500, 12)
    r1, r2 = _spa(x, 9), _spa(x, 9)
    assert r1.p_rc == r2.p_rc and r1.p_spa_consistent == r2.p_spa_consistent
    for p in (r1.p_rc, r1.p_spa_lower, r1.p_spa_consistent, r1.p_spa_upper):
        assert 0.0 < p <= 1.0
    assert r1.p_spa_lower <= r1.p_spa_consistent <= r1.p_spa_upper
    assert r1.p_individual.shape == (12,)
    assert np.all((r1.p_individual > 0) & (r1.p_individual <= 1))
    assert r1.best_index == int(np.argmax(r1.t_stats))
    assert r1.n_obs == 500 and r1.n_trials == 12 and not r1.degenerate.any()
    # naive p of the best trial can never exceed the adjusted ones
    assert r1.p_individual[r1.best_index] <= r1.p_spa_upper + 1e-12


def test_spa_all_zero_column_cannot_win_and_does_not_change_results() -> None:
    x = _noise(np.random.default_rng(4), 600, 10)
    base = _spa(x, 5)
    with_zero = _spa(np.column_stack([x, np.zeros(600)]), 5)
    assert with_zero.degenerate[-1] and not with_zero.degenerate[:-1].any()
    assert with_zero.p_individual[-1] == 1.0
    assert with_zero.t_stats[-1] == 0.0 and with_zero.omega[-1] == 0.0
    # same indices for the same rng -> identical results when a never-trading trial is added
    assert with_zero.p_rc == base.p_rc
    assert with_zero.p_spa_consistent == base.p_spa_consistent
    assert with_zero.best_index == base.best_index
    for arr in (with_zero.t_stats, with_zero.omega, with_zero.p_individual):
        assert np.all(np.isfinite(arr))


def test_spa_constant_positive_column_cannot_win_and_all_zero_matrix_is_p_one() -> None:
    x = _noise(np.random.default_rng(8), 400, 5)
    x[:, 2] = 0.002  # a "perfect" constant gain must not be taken as a win
    r = _spa(x, 1)
    assert r.degenerate[2] and r.p_individual[2] == 1.0 and r.best_index != 2
    z = _spa(np.zeros((300, 4)), 1)
    assert z.degenerate.all()
    assert z.p_rc == z.p_spa_lower == z.p_spa_consistent == z.p_spa_upper == 1.0
    assert np.all(z.p_individual == 1.0)
    assert np.isfinite(z.t_spa) and z.t_spa == 0.0


def test_spa_detects_planted_effect_and_naive_p_overrejects_under_null() -> None:
    rng = np.random.default_rng(20)
    # planted: daily Sharpe 0.2 (ann ~3.2), T=800, K=20
    x = _noise(rng, 800, 20)
    x[:, 3] += 0.2 * 0.01
    r = _spa(x, 3, b=400)
    assert r.best_index == 3
    assert r.p_spa_consistent < 0.05 and r.p_rc < 0.05
    # null: K=20, T=400.  Naive best-trial p rejects far above 5%; SPA does not.
    naive = spa_hits = rc_hits = 0
    n_ds = 80
    for i in range(n_ds):
        y = _noise(rng, 400, 20)
        res = ss.spa_test(y, 5.0, 200, np.random.default_rng(1000 + i))
        naive += res.p_individual[res.best_index] <= 0.05
        spa_hits += res.p_spa_consistent <= 0.05
        rc_hits += res.p_rc <= 0.05
    assert naive / n_ds > 0.35  # theory: 1 - 0.95**20 = 0.64
    assert spa_hits / n_ds < 0.16  # nominal 0.05, 80 datasets: very loose
    assert rc_hits / n_ds < 0.16


def test_spa_recentring_choices_with_clearly_bad_trials() -> None:
    rng = np.random.default_rng(30)
    x = _noise(rng, 600, 30)
    x[:, :20] -= 0.1 * 0.01 * 3  # 20 clearly negative trials (t ~ -7)
    r = _spa(x, 2, b=400)
    assert (r.t_stats[:20] < -r.threshold).all()
    # consistent recentring drops the bad trials; the upper choice does not
    assert r.p_spa_lower <= r.p_spa_consistent <= r.p_spa_upper


def test_spa_validation_errors() -> None:
    rng = np.random.default_rng(0)
    good = _noise(rng, 100, 3)
    with pytest.raises(ValueError):
        ss.spa_test(good[:, 0], 5.0, 200, rng)  # 1-D
    with pytest.raises(ValueError):
        ss.spa_test(good[:20], 5.0, 200, rng)  # too few rows
    bad = good.copy()
    bad[5, 1] = np.nan
    with pytest.raises(ValueError):
        ss.spa_test(bad, 5.0, 200, rng)
    bad[5, 1] = np.inf
    with pytest.raises(ValueError):
        ss.spa_test(bad, 5.0, 200, rng)
    with pytest.raises(ValueError):
        ss.spa_test(good, 5.0, 50, rng)  # n_boot too small
    with pytest.raises(ValueError):
        ss.spa_test(good, 0.5, 200, rng)  # block < 1
    with pytest.raises(TypeError):
        ss.spa_test(good, 5.0, 200, 3)  # type: ignore[arg-type]


def test_spa_single_trial_is_defined() -> None:
    r = _spa(_noise(np.random.default_rng(3), 300, 1), 1)
    assert r.n_trials == 1 and 0.0 < r.p_spa_consistent <= 1.0


# ------------------------------------------------------------------ PSR / DSR


def test_psr_closed_form_hand_computed() -> None:
    # Case 1 (normal returns): sr=0.1, sr*=0, n=101, skew=0, kurt=3
    #   radicand = 1 - 0 + (3-1)/4 * 0.01 = 1.005 ; z = 0.1 * sqrt(100) / sqrt(1.005) = 0.997509
    #   Phi(0.997509) = 0.840741  (Phi(1) = 0.841345, phi(1) = 0.241971 -> 0.841345 - 0.00249*0.241971;
    #   cross-checked with the Taylor series of Phi, no erf)
    assert ss.probabilistic_sharpe_ratio(0.1, 0.0, 101, 0.0, 3.0) == pytest.approx(
        0.840741, abs=2e-6
    )
    # Case 2: sr=0.05, sr*=0.02, n=250, skew=-0.5, kurt=5
    #   radicand = 1 + 0.5*0.05 + (4/4)*0.0025 = 1.0275 ; z = 0.03 * sqrt(249) / sqrt(1.0275)
    #   z = 0.467014 ; Phi(z) = 0.679755 (Taylor series)
    z = 0.03 * math.sqrt(249.0) / math.sqrt(1.0275)
    assert z == pytest.approx(0.467014, abs=1e-5)
    assert ss.probabilistic_sharpe_ratio(0.05, 0.02, 250, -0.5, 5.0) == pytest.approx(
        0.679755, abs=2e-6
    )
    # symmetric: sr == benchmark -> exactly 0.5
    assert ss.probabilistic_sharpe_ratio(0.07, 0.07, 500, 0.3, 4.0) == pytest.approx(0.5)


def test_psr_validation() -> None:
    with pytest.raises(ValueError):
        ss.probabilistic_sharpe_ratio(0.1, 0.0, 1, 0.0, 3.0)
    with pytest.raises(ValueError):
        ss.probabilistic_sharpe_ratio(float("nan"), 0.0, 100, 0.0, 3.0)
    with pytest.raises(ValueError):  # radicand <= 0
        ss.probabilistic_sharpe_ratio(10.0, 0.0, 100, 5.0, 1.0)


def test_expected_max_sharpe_matches_monte_carlo_of_normal_maximum() -> None:
    # N = 60 independent standard normals: E[max] ~ 2.32 (Monte Carlo); the BLdP formula
    # is the Gumbel-type approximation to it.
    n = 60
    expected = (1 - ss.EULER_MASCHERONI) * ss.norm_ppf(1 - 1 / n) + ss.EULER_MASCHERONI * ss.norm_ppf(
        1 - 1 / (n * math.e)
    )
    assert ss.expected_max_sharpe(1.0, n) == pytest.approx(expected)
    mc = float(np.mean(np.random.default_rng(7).normal(size=(40000, n)).max(axis=1)))
    assert ss.expected_max_sharpe(1.0, n) == pytest.approx(mc, abs=0.06)
    assert ss.expected_max_sharpe(0.04, n) == pytest.approx(0.2 * expected)  # scales with sqrt(V)
    with pytest.raises(ValueError):
        ss.expected_max_sharpe(1.0, 1)
    with pytest.raises(ValueError):
        ss.expected_max_sharpe(-1.0, 10)


def test_dsr_fields_units_and_consistency() -> None:
    rng = np.random.default_rng(12)
    x = _noise(rng, 1000, 60)
    x[:, 5] += 0.06 * 0.01
    sh = ss.daily_sharpe(x)
    d = ss.deflated_sharpe_ratio(x[:, 5], sh, 60)
    r = x[:, 5]
    assert d.sr_daily == pytest.approx(r.mean() / r.std(ddof=1))
    assert d.sr_annual == pytest.approx(d.sr_daily * ANN)
    assert d.sr0_annual == pytest.approx(d.sr0_daily * ANN)
    c = r - r.mean()
    assert d.skew == pytest.approx(np.mean(c**3) / np.mean(c**2) ** 1.5)
    assert d.kurt == pytest.approx(np.mean(c**4) / np.mean(c**2) ** 2)  # NON-excess, ~3
    assert 2.0 < d.kurt < 4.5
    assert d.var_trial_sharpe_daily == pytest.approx(np.var(sh, ddof=1))
    assert d.sr0_daily == pytest.approx(ss.expected_max_sharpe(np.var(sh, ddof=1), 60))
    assert d.dsr == pytest.approx(
        ss.probabilistic_sharpe_ratio(d.sr_daily, d.sr0_daily, 1000, d.skew, d.kurt)
    )
    assert d.dsr < d.psr_vs_zero  # deflation can only lower the probability here
    assert d.n_trials == 60 and d.periods_per_year == 252.0
    d260 = ss.deflated_sharpe_ratio(r, sh, 60, periods_per_year=260.0)
    assert d260.dsr == d.dsr and d260.sr_annual == pytest.approx(d.sr_daily * math.sqrt(260.0))


def test_dsr_null_rarely_passes_and_planted_effect_passes() -> None:
    rng = np.random.default_rng(13)
    null_hits = planted_hits = 0
    n_ds = 60
    for _ in range(n_ds):
        x = _noise(rng, 600, 60)
        sh = ss.daily_sharpe(x)
        null_hits += ss.deflated_sharpe_ratio(x[:, int(np.argmax(sh))], sh, 60).dsr > 0.95
        y = _noise(rng, 600, 60)
        y[:, 9] += 3.5 / ANN * 0.01  # planted annual Sharpe 3.5
        shy = ss.daily_sharpe(y)
        planted_hits += ss.deflated_sharpe_ratio(y[:, int(np.argmax(shy))], shy, 60).dsr > 0.95
    assert null_hits / n_ds <= 0.08
    assert planted_hits / n_ds >= 0.7


def test_dsr_validation_errors() -> None:
    rng = np.random.default_rng(0)
    r = _noise(rng, 100, 1)[:, 0]
    sh = rng.normal(0, 0.03, size=10)
    with pytest.raises(ValueError):
        ss.deflated_sharpe_ratio(np.zeros(100), sh, 60)  # zero variance
    with pytest.raises(ValueError):
        ss.deflated_sharpe_ratio(r, sh, 1)  # N < 2
    with pytest.raises(ValueError):
        ss.deflated_sharpe_ratio(r[:10], sh, 60)  # too short
    with pytest.raises(ValueError):
        ss.deflated_sharpe_ratio(r, np.array([0.1]), 60)  # one trial Sharpe
    bad = r.copy()
    bad[0] = np.nan
    with pytest.raises(ValueError):
        ss.deflated_sharpe_ratio(bad, sh, 60)
    with pytest.raises(ValueError):
        ss.deflated_sharpe_ratio(r, sh, 60, periods_per_year=0.0)


def test_daily_sharpe_zero_variance_column_is_zero() -> None:
    x = np.column_stack([np.zeros(50), np.full(50, 0.01), np.arange(50.0)])
    s = ss.daily_sharpe(x)
    assert s[0] == 0.0 and s[1] == 0.0 and s[2] > 0 and np.all(np.isfinite(s))


# ------------------------------------------------------------------ PBO (CSCV)


def _pbo_bruteforce(x: np.ndarray, n_blocks: int) -> tuple[float, np.ndarray]:
    """Independent slow reference: explicit loops, np.mean/np.std, rank by counting."""
    t, k = x.shape
    rows = t // n_blocks
    blocks = [x[i * rows : (i + 1) * rows] for i in range(n_blocks)]

    def sharpe(rows_: np.ndarray) -> np.ndarray:
        sd = rows_.std(axis=0, ddof=1)
        out = np.zeros(k)
        for j in range(k):
            if sd[j] > 0 and np.ptp(rows_[:, j]) > 0:
                out[j] = rows_[:, j].mean() / sd[j]
        return out

    logits = []
    for js in itertools.combinations(range(n_blocks), n_blocks // 2):
        rest = [i for i in range(n_blocks) if i not in js]
        is_s = sharpe(np.vstack([blocks[i] for i in js]))
        oos_s = sharpe(np.vstack([blocks[i] for i in rest]))
        star = int(np.argmax(is_s))
        less = int(np.sum(oos_s < oos_s[star]))
        eq = int(np.sum(oos_s == oos_s[star]))
        rank = less + (eq + 1) / 2.0
        w = rank / (k + 1.0)
        logits.append(math.log(w / (1.0 - w)))
    arr = np.array(logits)
    return float(np.mean(arr <= 0)), arr


def test_pbo_matches_bruteforce_reference() -> None:
    rng = np.random.default_rng(50)
    x = _noise(rng, 83, 7)  # 83 rows, S=6 -> 13 rows per block, 5 dropped
    x[:, 4] = 0.0  # include a never-trading trial
    r = ss.pbo_cscv(x, n_blocks=6)
    ref_pbo, ref_logits = _pbo_bruteforce(x, 6)
    assert r.n_splits == 20 and r.rows_per_block == 13 and r.rows_dropped == 5
    assert np.allclose(r.logits, ref_logits, atol=1e-10)
    assert r.pbo == pytest.approx(ref_pbo)


def test_pbo_split_counts_for_s16_and_dropped_rows() -> None:
    x = _noise(np.random.default_rng(51), 1203, 60)
    r = ss.pbo_cscv(x)
    assert r.n_splits == math.comb(16, 8) == 12870
    assert r.logits.shape == (12870,)
    assert r.rows_per_block == 75 and r.rows_dropped == 3 and r.n_blocks == 16
    assert int(r.selection_counts.sum()) == 12870
    assert set(r.logit_summary) >= {"mean", "std", "median", "q05", "q95", "min", "max"}
    # the dropped rows are at the END: changing them must not change anything
    y = x.copy()
    y[-3:] = 99.0
    assert ss.pbo_cscv(y).pbo == r.pbo
    # ... while changing a used row does
    z = x.copy()
    z[0] += 1.0
    assert not np.array_equal(ss.pbo_cscv(z).logits, r.logits)
    assert ss.pbo_cscv(x[:1200]).rows_dropped == 0


def test_pbo_noise_is_near_half_superior_trial_near_zero_overfit_high() -> None:
    rng = np.random.default_rng(52)
    noise, sup, over = [], [], []
    for _ in range(30):
        x = _noise(rng, 480, 30)
        noise.append(ss.pbo_cscv(x).pbo)
        y = _noise(rng, 480, 30)
        y[:, 7] += 0.35 * 0.01  # daily SR 0.35 (ann ~5.5): beats the best of 29 noise trials in every half
        sup.append(ss.pbo_cscv(y).pbo)
        # "overfit" = anti-persistent trials: every trial is +0.3 sd in 8 random blocks and
        # -0.3 sd in the other 8, so the in-sample winner is the out-of-sample loser.
        # (A trial that is merely good in the first half is NOT overfit for CSCV: block
        # shuffling puts good blocks on both sides; the study reports PBO ~0.18 for it.)
        z = _noise(rng, 480, 30)
        for k in range(30):
            sg = np.array([1.0] * 8 + [-1.0] * 8)
            rng.shuffle(sg)
            z[:, k] += np.repeat(sg, 30) * 0.3 * 0.01
        over.append(ss.pbo_cscv(z).pbo)
    assert 0.35 < float(np.mean(noise)) < 0.65
    assert float(np.mean(sup)) < 0.1
    assert float(np.mean(over)) > 0.9


def test_pbo_edge_cases() -> None:
    rng = np.random.default_rng(53)
    x = _noise(rng, 160, 6)
    # all-zero column and a constant column: defined, finite, never NaN
    z = x.copy()
    z[:, 0] = 0.0
    z[:, 1] = 0.001
    r = ss.pbo_cscv(z, n_blocks=8)
    assert np.all(np.isfinite(r.logits)) and 0.0 <= r.pbo <= 1.0
    # Sharpe := 0 for the never-trading column: it can only be 'best' when every IS Sharpe is <= 0
    assert r.selection_counts[0] < 0.2 * r.n_splits
    # all trials identical zero: ranks tie everywhere -> mid-rank -> logit 0 -> PBO = 1
    r0 = ss.pbo_cscv(np.zeros((160, 4)), n_blocks=8)
    assert np.all(r0.logits == 0.0) and r0.pbo == 1.0 and math.isnan(r0.degradation_slope)
    # mean metric
    rm = ss.pbo_cscv(x, n_blocks=8, metric="mean")
    assert rm.metric == "mean" and np.all(np.isfinite(rm.logits))
    # T not divisible by S handled (see dropped-row test); too short / bad args -> errors
    with pytest.raises(ValueError):
        ss.pbo_cscv(x[:30], n_blocks=16)  # < 5 rows per block
    with pytest.raises(ValueError):
        ss.pbo_cscv(x[:, :1], n_blocks=8)  # K = 1: rank is undefined
    with pytest.raises(ValueError):
        ss.pbo_cscv(x, n_blocks=7)
    with pytest.raises(ValueError):
        ss.pbo_cscv(x, n_blocks=0)
    with pytest.raises(ValueError):
        ss.pbo_cscv(x, metric="calmar")  # type: ignore[arg-type]
    bad = x.copy()
    bad[3, 3] = np.nan
    with pytest.raises(ValueError):
        ss.pbo_cscv(bad, n_blocks=8)
    with pytest.raises(ValueError):
        ss.pbo_cscv(x[:, 0], n_blocks=8)  # 1-D


def test_pbo_degradation_regression_sign() -> None:
    rng = np.random.default_rng(54)
    r = ss.pbo_cscv(_noise(rng, 480, 30))
    assert r.degradation_slope < 0.2  # pure noise: IS performance does not carry to OOS
    assert 0.0 <= r.prob_loss <= 1.0 and 0.0 <= r.degradation_r2 <= 1.0


# ------------------------------------------------------------------ bootstrap CI


def test_statistic_helpers() -> None:
    assert ss.stat_mean(np.array([1.0, -1.0, 2.0])) == pytest.approx(2.0 / 3.0)
    assert ss.stat_profit_factor(np.array([1.0, -1.0, 2.0, -1.0])) == pytest.approx(1.5)
    assert ss.stat_profit_factor(np.array([1.0, 2.0])) == math.inf
    assert ss.stat_profit_factor(np.zeros(3)) == 0.0
    # cumulative [0,1,-1,0,-3,2], running peak [0,1,1,1,1,2] -> max DD = 1 - (-3) = 4
    assert ss.stat_max_drawdown(np.array([1.0, -2.0, 1.0, -3.0, 5.0])) == pytest.approx(4.0)
    assert ss.stat_max_drawdown(np.array([1.0, 1.0, 1.0])) == 0.0


def test_bootstrap_ci_basic_and_dependence_widens_interval() -> None:
    rng = np.random.default_rng(60)
    x = 0.1 + _ar1(rng, 300, 0.8)
    blk = ss.bootstrap_ci(x, ss.stat_mean, 12.0, 500, np.random.default_rng(1))
    iid = ss.iid_ci(x, ss.stat_mean, 500, np.random.default_rng(1))
    assert blk.lower < blk.point < blk.upper and iid.lower < iid.point < iid.upper
    assert blk.kind == "stationary" and iid.kind == "iid" and iid.mean_block == 1.0
    assert (blk.upper - blk.lower) > 1.3 * (iid.upper - iid.lower)
    again = ss.bootstrap_ci(x, ss.stat_mean, 12.0, 500, np.random.default_rng(1))
    assert (again.lower, again.upper) == (blk.lower, blk.upper)
    assert blk.n_obs == 300 and blk.level == 0.95


def test_bootstrap_ci_other_statistics_including_infinite_profit_factor() -> None:
    rng = np.random.default_rng(61)
    pnl = rng.normal(0.2, 1.0, size=150)
    pf = ss.bootstrap_ci(pnl, ss.stat_profit_factor, 4.0, 300, rng)
    assert 0 < pf.lower < pf.point < pf.upper
    dd = ss.bootstrap_ci(pnl, ss.stat_max_drawdown, 4.0, 300, rng)
    assert dd.lower >= 0 and dd.lower < dd.upper
    wins = np.abs(rng.normal(1.0, 0.2, size=40))  # no losing trade at all
    inf_ci = ss.bootstrap_ci(wins, ss.stat_profit_factor, 3.0, 200, rng)
    assert inf_ci.upper == math.inf


def test_bootstrap_ci_coverage_small_study() -> None:
    rng = np.random.default_rng(62)
    mu, n_ds, n = 0.1, 150, 100
    cov_blk = cov_iid = 0
    for _ in range(n_ds):
        x = mu + _ar1(rng, n, 0.5)
        b = float(ss.block_length(x))
        cb = ss.bootstrap_ci(x, ss.stat_mean, b, 200, rng)
        ci = ss.iid_ci(x, ss.stat_mean, 200, rng)
        cov_blk += cb.lower <= mu <= cb.upper
        cov_iid += ci.lower <= mu <= ci.upper
    assert cov_blk / n_ds > 0.80  # nominal 0.95; small n, percentile CI under-covers a bit
    assert cov_blk >= cov_iid - 3  # block bootstrap is not worse than iid under dependence


def test_bootstrap_ci_validation() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(size=50)
    with pytest.raises(ValueError):
        ss.bootstrap_ci(x[:5], ss.stat_mean, 3.0, 200, rng)
    with pytest.raises(ValueError):
        ss.bootstrap_ci(x, ss.stat_mean, 3.0, 200, rng, level=1.0)
    with pytest.raises(ValueError):
        ss.bootstrap_ci(x, ss.stat_mean, 3.0, 10, rng)
    with pytest.raises(ValueError):
        ss.bootstrap_ci(x, ss.stat_mean, 0.2, 200, rng)
    with pytest.raises(ValueError):
        ss.bootstrap_ci(np.r_[x[:10], np.nan, x[11:]], ss.stat_mean, 3.0, 200, rng)
    with pytest.raises(ValueError):
        ss.bootstrap_ci(x, lambda a: float("nan"), 3.0, 200, rng)
    with pytest.raises(TypeError):
        ss.iid_ci(x, ss.stat_mean, 200, "rng")  # type: ignore[arg-type]


# ------------------------------------------------------------------ spa_decision


def test_spa_decision_uses_consistent_p_and_alpha_005() -> None:
    rng = np.random.default_rng(70)
    x = _noise(rng, 800, 20)
    x[:, 3] += 0.2 * 0.01  # planted effect: must pass
    res = _spa(x, 3, b=400)
    dec = ss.spa_decision(res)
    assert dec["pass"] is True and dec["alpha"] == 0.05
    assert dec["p_consistent"] == res.p_spa_consistent
    assert dec["p_reality_check"] == res.p_rc
    assert isinstance(dec["note"], str)
    # pure noise must not pass; a p between 0.05 and 0.10 fails at the default alpha
    null = _spa(_noise(rng, 500, 20), 4)
    assert ss.spa_decision(null)["pass"] is (null.p_spa_consistent <= 0.05)
    assert ss.spa_decision(null, alpha=1.0 - 1e-9)["pass"] is True
    from dataclasses import replace

    mid = replace(res, p_spa_consistent=0.07)
    assert ss.spa_decision(mid)["pass"] is False
    assert ss.spa_decision(mid, alpha=0.10)["pass"] is True
    for bad in (0.0, 1.0, -0.1):
        with pytest.raises(ValueError):
            ss.spa_decision(res, alpha=bad)
