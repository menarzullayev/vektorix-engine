"""Selection-bias controls for the best of N pre-registered strategy trials.

Pure functions, no I/O, no market data.  Every random function takes an explicit
``rng: np.random.Generator``.  numpy + ``math`` only (scipy is NOT a dependency).

Contents
--------
1. :func:`stationary_bootstrap_indices`   Politis & Romano (1994)
2. :func:`politis_white_block_length`     Politis & White (2004), Patton-Politis-White (2009)
   :func:`block_length`, :func:`spa_block_length`
3. :func:`spa_test`                       White (2000) Reality Check, Hansen (2005) SPA
4. :func:`probabilistic_sharpe_ratio`, :func:`deflated_sharpe_ratio`
                                          Bailey & Lopez de Prado (2012, 2014)
5. :func:`pbo_cscv`                       Bailey, Borwein, Lopez de Prado & Zhu (2017)
6. :func:`bootstrap_ci`, :func:`iid_ci`   percentile CI for ONE strategy's trade PnL

Unit conventions
----------------
Inputs are DAILY net returns.  A "Sharpe" inside a formula is always the PER-DAY
(non-annualised) ratio ``mean/std``.  Annualised values are reported next to it and are
never used inside a formula: ``sr_annual = sr_daily * sqrt(periods_per_year)``.

Every function validates shapes / NaN / Inf / sample size and raises ``ValueError``
(or ``TypeError`` for a wrong ``rng``) instead of returning garbage.

Verification status.  Politis-White and the SPA statistic / omega / recentring rules were
cross-checked against ``arch`` 9.0.0 (``optimal_block_length``, ``SPA``; source read, see
the docstrings).  Items still reconstructed from memory and NOT checked against any
source (arch has no equivalent) are marked ``UNVERIFIED AGAINST SOURCE``: the DSR/PSR
formulas and the CSCV/PBO details.  Numerical behaviour of everything is checked by
simulation in ``tests/unit/test_selection_stats.py``.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final, Literal

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]

EULER_MASCHERONI: Final[float] = 0.5772156649015329
_MIN_BLOCK_ROWS: Final[int] = 5  # PBO: minimum rows per CSCV block

# --------------------------------------------------------------------------------------
# input validation helpers
# --------------------------------------------------------------------------------------


def _check_rng(rng: np.random.Generator) -> None:
    if not isinstance(rng, np.random.Generator):
        raise TypeError("rng must be a numpy.random.Generator (e.g. np.random.default_rng(seed))")


def _as_1d(x: object, name: str, min_obs: int) -> FloatArray:
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim != 1:
        raise ValueError(f"{name} must be 1-D, got shape {arr.shape}")
    if arr.shape[0] < min_obs:
        raise ValueError(f"{name} needs at least {min_obs} observations, got {arr.shape[0]}")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains NaN or Inf")
    return arr


def _as_2d(x: object, name: str, min_rows: int, min_cols: int = 1) -> FloatArray:
    arr = np.asarray(x, dtype=np.float64)
    if arr.ndim != 2:
        raise ValueError(f"{name} must be 2-D (rows x trials), got shape {arr.shape}")
    if arr.shape[0] < min_rows:
        raise ValueError(f"{name} needs at least {min_rows} rows, got {arr.shape[0]}")
    if arr.shape[1] < min_cols:
        raise ValueError(f"{name} needs at least {min_cols} columns, got {arr.shape[1]}")
    if not np.all(np.isfinite(arr)):
        raise ValueError(f"{name} contains NaN or Inf")
    return arr


# --------------------------------------------------------------------------------------
# normal distribution (no scipy)
# --------------------------------------------------------------------------------------


def norm_cdf(x: float) -> float:
    """Standard normal CDF via ``math.erfc`` (full double precision)."""
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


_ACKLAM_A: Final = (
    -3.969683028665376e01,
    2.209460984245205e02,
    -2.759285104469687e02,
    1.383577518672690e02,
    -3.066479806614716e01,
    2.506628277459239e00,
)
_ACKLAM_B: Final = (
    -5.447609879822406e01,
    1.615858368580409e02,
    -1.556989798598866e02,
    6.680131188771972e01,
    -1.328068155288572e01,
)
_ACKLAM_C: Final = (
    -7.784894002430293e-03,
    -3.223964580411365e-01,
    -2.400758277161838e00,
    -2.549732539343734e00,
    4.374664141464968e00,
    2.938163982698783e00,
)
_ACKLAM_D: Final = (
    7.784695709041462e-03,
    3.224671290700398e-01,
    2.445134137142996e00,
    3.754408661907416e00,
)


def norm_ppf(p: float) -> float:
    """Standard normal quantile.

    Acklam's rational approximation (relative error ~1e-9) followed by ONE Halley
    refinement step against ``math.erfc``, giving ~1e-15 accuracy.  Checked in the unit
    tests against tabulated quantiles (e.g. ppf(0.975) = 1.959963984540054).
    """
    if not 0.0 < p < 1.0:
        raise ValueError(f"p must be in (0, 1), got {p}")
    a, b, c, d = _ACKLAM_A, _ACKLAM_B, _ACKLAM_C, _ACKLAM_D
    p_low = 0.02425
    if p < p_low:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    elif p <= 1.0 - p_low:
        q = p - 0.5
        r = q * q
        x = (
            (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5])
            * q
            / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0)
        )
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    # Halley refinement
    e = norm_cdf(x) - p
    u = e * math.sqrt(2.0 * math.pi) * math.exp(x * x / 2.0)
    return x - u / (1.0 + x * u / 2.0)


# --------------------------------------------------------------------------------------
# 1. stationary bootstrap
# --------------------------------------------------------------------------------------


def stationary_bootstrap_indices(
    n: int, mean_block: float, size: int, rng: np.random.Generator
) -> IntArray:
    """Politis & Romano (1994) stationary bootstrap index matrix.

    For each of ``size`` replicates build ``I_1..I_n`` on the circle ``{0..n-1}``:
    ``I_1 ~ Uniform``; for ``t > 1`` with probability ``p = 1/mean_block`` start a new
    block (``I_t ~ Uniform``), otherwise continue (``I_t = (I_{t-1} + 1) mod n``).  Block
    lengths are therefore geometric with mean ``mean_block`` and the resampled series is
    stationary.  ``mean_block == 1`` gives the i.i.d. bootstrap.

    Returns an ``(size, n)`` int64 array of positions into the original series.
    """
    _check_rng(rng)
    if n < 1:
        raise ValueError(f"n must be >= 1, got {n}")
    if size < 1:
        raise ValueError(f"size must be >= 1, got {size}")
    if not math.isfinite(mean_block) or mean_block < 1.0:
        raise ValueError(f"mean_block must be a finite number >= 1, got {mean_block}")
    p = 1.0 / mean_block
    starts = rng.integers(0, n, size=(size, n), dtype=np.int64)
    new_block = rng.random((size, n)) < p
    new_block[:, 0] = True
    pos = np.arange(n, dtype=np.int64)
    last_start_pos = np.maximum.accumulate(np.where(new_block, pos, 0), axis=1)
    base = np.take_along_axis(starts, last_start_pos, axis=1)
    out: IntArray = (base + pos - last_start_pos) % n
    return out


# --------------------------------------------------------------------------------------
# 2. Politis-White automatic block length
# --------------------------------------------------------------------------------------


def _autocov(x: FloatArray, max_lag: int) -> FloatArray:
    """Biased sample autocovariances gamma_hat(0..max_lag), divisor n."""
    n = x.shape[0]
    xc = x - x.mean()
    out = np.empty(max_lag + 1, dtype=np.float64)
    for k in range(max_lag + 1):
        out[k] = float(np.dot(xc[: n - k], xc[k:])) / n
    return out


def politis_white_block_length(x: object) -> float:
    """Optimal MEAN block length of the STATIONARY bootstrap, Politis & White (2004)
    with the Patton, Politis & White (2009) correction.  Returns a float (not rounded).

    Cross-checked against ``arch.bootstrap.optimal_block_length(x)["stationary"]``
    (arch 9.0.0, source read): same flat-top window, same ``D_SB = 2 g(0)^2``, same
    constants, same cap and the same lag-search convention below.  Originally this
    function tested lags ``m+1..m+K_N`` for insignificance; arch (and, per its docs,
    Patton's code) tests lags ``m..m+K_N-1`` and uses ``M = 2*max(m_hat, 1)``.  Ours was
    changed to arch's rule (it gave blocks 0-27% shorter for small bandwidths).  The
    autocorrelation used in the significance test is normalised exactly as in arch
    (cross-product over the root of the two shifted sub-sample sums of squares).

    Formulas implemented:

    * ``gamma(k)``  biased sample autocovariance (divisor n); ``|rho(k)|`` as described above.
    * Flat-top lag window ``lambda(t) = 1`` for ``|t| <= 1/2``, ``2(1 - |t|)`` for
      ``1/2 < |t| < 1``, ``0`` otherwise.
    * Bandwidth: ``K_N = max(5, ceil(sqrt(log10 n)))``, ``c = 2``,
      ``m_max = ceil(sqrt(n)) + K_N``.  ``m_hat`` = smallest integer ``m >= 1`` such that
      ``|rho(j)| < c * sqrt(log10(n) / n)`` for the ``K_N`` lags ``j = m..m+K_N-1``
      (``m + K_N <= m_max``); if none exists ``M = m_max``, otherwise
      ``M = min(2 * m_hat, m_max)``.
    * ``G_hat = sum_{k=-M..M} lambda(k/M) |k| gamma(k)``;
      ``g_hat(0) = sum_{k=-M..M} lambda(k/M) gamma(k)`` (long-run variance);
      for the stationary bootstrap ``D_SB = 2 g_hat(0)^2`` (the 2009 correction).
    * ``b_opt = (2 G_hat^2 / D_SB)^(1/3) * n^(1/3)``, capped at
      ``ceil(min(3 sqrt(n), n/3))``.

    For AR(1) with coefficient phi, ``G/g(0) = 2 phi / (1 - phi^2)`` so the exact
    asymptotic optimum is ``b = (2 phi / (1 - phi^2))^(2/3) n^(1/3)``.

    Degenerate cases: a constant series, or ``g_hat(0) <= 0`` (possible with a flat-top
    window), returns ``1.0`` (i.i.d. bootstrap); results below 1 are raised to 1.
    Needs at least 20 observations.
    """
    arr = _as_1d(x, "x", 20)
    n = arr.shape[0]
    if float(np.ptp(arr)) == 0.0:
        return 1.0
    k_n = max(5, math.ceil(math.sqrt(math.log10(n))))
    m_max = min(math.ceil(math.sqrt(n)) + k_n, n - 1)
    gam = _autocov(arr, m_max)
    if gam[0] <= 0.0:
        return 1.0
    # |rho(j)| for the significance test, normalised as in arch (cross-product divided by
    # the root of the two shifted sub-sample sums of squares); index j-1 holds lag j
    xc = arr - arr.mean()
    rho = np.empty(m_max, dtype=np.float64)
    for j in range(1, m_max + 1):
        v1 = float(np.dot(xc[j + 1 :], xc[j + 1 :]))
        v2 = float(np.dot(xc[: -(j + 1)], xc[: -(j + 1)]))
        rho[j - 1] = abs(float(np.dot(xc[j:], xc[: n - j]))) / math.sqrt(v1 * v2)
    band = 2.0 * math.sqrt(math.log10(n) / n)
    sig = rho >= band
    big_m = m_max
    for m in range(1, m_max - k_n + 1):
        if not sig[m - 1 : m - 1 + k_n].any():  # lags m .. m + k_n - 1
            big_m = min(2 * m, m_max)
            break
    lags = np.arange(1, big_m + 1, dtype=np.float64)
    t = lags / big_m
    lam = np.where(t <= 0.5, 1.0, 2.0 * (1.0 - t))
    g_cap = 2.0 * float(np.sum(lam * lags * gam[1 : big_m + 1]))
    g0 = gam[0] + 2.0 * float(np.sum(lam * gam[1 : big_m + 1]))
    if g0 <= 0.0:
        return 1.0
    d_sb = 2.0 * g0 * g0
    b = (2.0 * g_cap * g_cap / d_sb) ** (1.0 / 3.0) * n ** (1.0 / 3.0)
    b_max = math.ceil(min(3.0 * math.sqrt(n), n / 3.0))
    return float(min(max(b, 1.0), float(b_max)))


def block_length(x: object, minimum: int = 5) -> int:
    """Politis-White mean block length rounded to an integer, floored at ``minimum``.

    VALIDATION_PLAN 14.3: "rounded to an integer, bounded below by 5 trades".
    """
    if minimum < 1:
        raise ValueError(f"minimum must be >= 1, got {minimum}")
    b = politis_white_block_length(x)
    return max(round(b), minimum)


def spa_block_length(returns: object, minimum: int = 5) -> int:
    """Common block length for a (T, K) return matrix: median of the per-column
    :func:`block_length` over non-constant columns (all trials share one set of
    bootstrap indices, so one number is needed).  A convention of this module, not of the
    papers.
    """
    mat = _as_2d(returns, "returns", 20)
    vals = [block_length(mat[:, k], minimum) for k in range(mat.shape[1]) if np.ptp(mat[:, k]) > 0]
    if not vals:
        return minimum
    return max(round(float(np.median(vals))), minimum)


# --------------------------------------------------------------------------------------
# 3. Reality Check / SPA
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SpaResult:
    """Result of :func:`spa_test`.  All p-values are one-sided, H0: no trial beats 0."""

    n_obs: int
    n_trials: int
    mean_block: float
    n_boot: int
    mean_returns: FloatArray  # d_bar_k (per day)
    omega: FloatArray  # bootstrap std of sqrt(T) d_bar_k (0 for degenerate columns)
    t_stats: FloatArray  # studentised sqrt(T) d_bar_k / omega_k (0 for degenerate)
    degenerate: NDArray[np.bool_]  # constant columns; excluded from every max
    best_index: int  # argmax of t_stats
    threshold: float  # sqrt(2 log log T) used by mu_c
    t_rc: float
    t_spa: float
    p_rc: float
    p_spa_lower: float
    p_spa_consistent: float
    p_spa_upper: float
    p_individual: FloatArray  # unadjusted studentised bootstrap p_k (1.0 for degenerate)


def _boot_means(
    returns: FloatArray, idx: IntArray, chunk: int = 250
) -> FloatArray:
    """Bootstrap column means for every replicate using the SAME indices for all trials.

    ``counts[b, t]`` = how often row ``t`` appears in replicate ``b``; the replicate mean
    is ``counts @ returns / T`` (one matmul instead of a (B, T, K) gather).
    """
    b_total, t_obs = idx.shape
    out = np.empty((b_total, returns.shape[1]), dtype=np.float64)
    for s in range(0, b_total, chunk):
        sub = idx[s : s + chunk]
        nb = sub.shape[0]
        flat = (np.arange(nb, dtype=np.int64)[:, None] * t_obs + sub).ravel()
        counts = np.bincount(flat, minlength=nb * t_obs).reshape(nb, t_obs).astype(np.float64)
        out[s : s + nb] = counts @ returns / t_obs
    return out


def spa_test(
    returns: object, mean_block: float, n_boot: int, rng: np.random.Generator
) -> SpaResult:
    """White (2000) Reality Check and Hansen (2005) SPA test against benchmark 0.

    ``returns`` is a ``(T days, K trials)`` matrix of daily NET returns; performance of
    trial k relative to the benchmark is simply ``d[t, k] = returns[t, k]`` (larger is
    better).  ``H0: max_k E[d_k] <= 0``.  All trials are resampled with the SAME
    stationary-bootstrap indices (``mean_block``, ``n_boot`` replicates).

    Definitions (Hansen 2005).  Cross-checked against ``arch.bootstrap.SPA`` 9.0.0 with
    ``studentize=True, nested=False`` on 80 datasets: the studentised statistic, omega
    (arch: kernel long-run variance implied by the stationary bootstrap, equal to the
    B -> infinity limit of our bootstrap variance), the three recentring rules and the
    ``sqrt(2 log log T)`` threshold agree.  ONE DIFFERENCE, deliberate: arch studentises
    each bootstrap replicate with that replicate's own kernel variance (Gotze-Kunsch),
    so its bootstrap distribution contains the estimation noise of omega; this module
    uses the single full-sample omega for every replicate, as in Hansen's text.  arch's
    p-values are therefore larger and its size closer to nominal (see ``spa_decision``).

    * ``d_bar_k`` = mean of column k;  ``d_bar*_{k,b}`` = mean in bootstrap replicate b.
    * Studentisation: ``omega_k^2 = (1/B) sum_b T (d_bar*_{k,b} - d_bar_k)^2``
      (bootstrap variance of ``sqrt(T) d_bar_k``, as in Hansen).
    * ``t_k = sqrt(T) d_bar_k / omega_k``;  ``T_SPA = max(max_k t_k, 0)``.
    * Recentred bootstrap statistic:
      ``Z*_{k,b} = sqrt(T)(d_bar*_{k,b} - d_bar_k + mu_k) / omega_k`` and
      ``T*_b = max(max_k Z*_{k,b}, 0)``; the three choices of ``mu_k``:

      - lower      ``mu_l = min(d_bar_k, 0)``
      - consistent ``mu_c = d_bar_k * 1{ t_k <= -sqrt(2 log log T) }``  (poor trials are
        recentred to their own negative mean, all other trials to 0; this is the
        ``-sqrt((omega^2 / T) 2 log log T)`` threshold of Hansen written in t-units)
      - upper      ``mu_u = 0``  (studentised, least favourable configuration)

      ``mu_l <= mu_c <= mu_u`` so ``p_lower <= p_consistent <= p_upper`` for each dataset.
    * White's Reality Check is the NON-studentised version with ``mu = 0``:
      ``T_RC = max_k sqrt(T) d_bar_k``, ``T*_RC = max_k sqrt(T)(d_bar*_k - d_bar_k)``.
    * p-value ``= (1 + #{T*_b >= T}) / (B + 1)`` (the +1 keeps p > 0 and is marginally
      conservative; Hansen uses the plain proportion).
    * Individual (unadjusted) p-value of trial k: ``(1 + #{Z*_{k,b}|mu=0 >= t_k})/(B+1)``,
      i.e. the same bootstrap WITHOUT the max over trials.

    Zero-variance columns (all-zero = a trial that never trades, or any constant column)
    cannot be studentised; they get ``omega = 0``, ``t = 0``, contribute ``0`` to every
    max (so they can never "win"), and ``p_individual = 1``.  No NaN is produced.
    """
    _check_rng(rng)
    mat = _as_2d(returns, "returns", 30)
    t_obs, k_tr = mat.shape
    if n_boot < 100:
        raise ValueError(f"n_boot must be >= 100, got {n_boot}")
    idx = stationary_bootstrap_indices(t_obs, mean_block, n_boot, rng)

    dbar = mat.mean(axis=0)
    degenerate: NDArray[np.bool_] = np.ptp(mat, axis=0) == 0.0
    boot = _boot_means(mat, idx)  # (B, K)
    dev = np.sqrt(t_obs) * (boot - dbar)  # sqrt(T)(d* - dbar)
    omega = np.sqrt((dev**2).mean(axis=0))
    omega = np.where(degenerate, 0.0, omega)
    safe = np.where(degenerate, 1.0, omega)
    if np.any(omega[~degenerate] <= 0.0):  # pragma: no cover - defensive
        raise ValueError("bootstrap variance is zero for a non-constant column")

    t_k = np.where(degenerate, 0.0, np.sqrt(t_obs) * dbar / safe)
    z = np.where(degenerate, 0.0, dev / safe)  # (B, K)
    threshold = math.sqrt(2.0 * math.log(math.log(t_obs)))
    best = int(np.argmax(t_k))
    t_spa = max(float(t_k.max()), 0.0)

    def p_spa(shift_dbar: FloatArray) -> float:
        s = np.where(degenerate, 0.0, np.sqrt(t_obs) * shift_dbar / safe)
        stat_b = np.maximum((z + s).max(axis=1), 0.0)
        return (1.0 + float(np.sum(stat_b >= t_spa))) / (n_boot + 1.0)

    p_lower = p_spa(np.minimum(dbar, 0.0))
    p_cons = p_spa(np.where(t_k <= -threshold, dbar, 0.0))
    p_upper = p_spa(np.zeros_like(dbar))

    nd = ~degenerate
    if nd.any():
        t_rc = float(np.sqrt(t_obs) * np.max(dbar[nd]))
        rc_boot = dev[:, nd].max(axis=1)
        p_rc = (1.0 + float(np.sum(rc_boot >= t_rc))) / (n_boot + 1.0)
    else:
        t_rc, p_rc = 0.0, 1.0

    p_ind = (1.0 + np.sum(z >= t_k[None, :], axis=0)) / (n_boot + 1.0)
    p_ind = np.where(degenerate, 1.0, p_ind)

    return SpaResult(
        n_obs=t_obs,
        n_trials=k_tr,
        mean_block=float(mean_block),
        n_boot=n_boot,
        mean_returns=dbar,
        omega=omega,
        t_stats=t_k,
        degenerate=degenerate,
        best_index=best,
        threshold=threshold,
        t_rc=t_rc,
        t_spa=t_spa,
        p_rc=p_rc,
        p_spa_lower=p_lower,
        p_spa_consistent=p_cons,
        p_spa_upper=p_upper,
        p_individual=p_ind.astype(np.float64),
    )


def spa_decision(result: SpaResult, alpha: float = 0.05) -> dict[str, object]:
    """Gate decision from a :class:`SpaResult`: pass iff ``p_spa_consistent <= alpha``.

    Why ``alpha`` defaults to 0.05 and not the 0.10 of the plan: simulation (K = 60,
    T = 1200, block from :func:`spa_block_length`, n_boot = 500, 1000 datasets per
    design, all trials truly null) shows the rejection rate of SPA-consistent is
    ABOVE its nominal level in finite samples, because the full-sample omega carries
    estimation noise that the bootstrap distribution does not reproduce.  Measured rate of
    ``p_consistent <= 0.05`` / ``<= 0.10`` (binomial se about 0.007 / 0.010):

    * iid normal                          0.075 / 0.126   (re-runs: 0.058-0.075 / 0.126-0.131)
    * AR(0.3) + cross-correlation 0.5     0.091 / 0.151   (re-run: 0.079 / 0.149)
    * Student-t(4) iid                    0.062 / 0.112
    * GARCH(1,1), persistence .97, t(5)   0.039 / 0.095
    * GARCH + cross-corr .5 + AR(0.1)     0.058 / 0.097
    * trials flat on 80% of days, t(4)    0.046 / 0.108
    * mixed (20 flat, 20 negative, 20 GARCH)  0.044 / 0.102
    * 40 of 60 trials with negative mean  0.045 / 0.102 (iid), 0.041 / 0.093 (dependent)

    So at alpha = 0.05 the real size is at most about 9% in every design tried (worst:
    the dependent Gaussian design); at alpha = 0.10 it is 10-15%.  White's Reality Check is
    returned next to it for reference; it is more conservative (0.02-0.08 at 0.05) but also
    over-rejects under dependence (0.078).  The decision does NOT use it.
    ``arch.bootstrap.SPA`` (per-replicate studentisation) measured 0.056 / 0.109 (iid),
    0.052 / 0.106 (dependent) and 0.050 / 0.101 (GARCH + corr + AR): nominal.  Not
    implemented here by decision; it is the known remedy if a stricter gate is not enough.

    The returned dict has keys ``pass`` (bool), ``p_consistent``, ``p_reality_check``,
    ``alpha`` and ``note``.
    """
    if not 0.0 < alpha < 1.0:
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    ok = bool(result.p_spa_consistent <= alpha)
    note = (
        f"SPA-consistent p {result.p_spa_consistent:.4f} "
        f"{'<=' if ok else '>'} alpha {alpha}; finite-sample size of this test exceeds its "
        "nominal level (see spa_decision docstring); RC p reported for reference only"
    )
    return {
        "pass": ok,
        "p_consistent": result.p_spa_consistent,
        "p_reality_check": result.p_rc,
        "alpha": alpha,
        "note": note,
    }


# --------------------------------------------------------------------------------------
# 4. PSR / DSR
# --------------------------------------------------------------------------------------


def probabilistic_sharpe_ratio(
    sr: float, sr_benchmark: float, n_obs: int, skew: float, kurt: float
) -> float:
    """Probabilistic Sharpe Ratio, Bailey & Lopez de Prado (2012):

    ``PSR(SR*) = Phi( (SR - SR*) sqrt(n - 1) / sqrt(1 - skew*SR + (kurt - 1)/4 * SR^2) )``

    ``sr`` and ``sr_benchmark`` are PER-PERIOD (here per-day) Sharpe ratios, ``n_obs`` the
    number of return observations, ``skew`` the skewness and ``kurt`` the NON-excess
    kurtosis (normal = 3) of the returns.  The radicand must be positive.
    """
    if n_obs < 2:
        raise ValueError(f"n_obs must be >= 2, got {n_obs}")
    for name, v in (("sr", sr), ("sr_benchmark", sr_benchmark), ("skew", skew), ("kurt", kurt)):
        if not math.isfinite(v):
            raise ValueError(f"{name} must be finite, got {v}")
    rad = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if rad <= 0.0:
        raise ValueError(f"PSR variance term is non-positive ({rad}); inputs are inconsistent")
    z = (sr - sr_benchmark) * math.sqrt(n_obs - 1.0) / math.sqrt(rad)
    return norm_cdf(z)


def expected_max_sharpe(var_sharpe: float, n_trials: int) -> float:
    """Expected maximum of ``n_trials`` independent per-period Sharpe ratios under H0
    (true SR = 0), Bailey & Lopez de Prado (2014):

    ``SR0 = sqrt(V) * ( (1 - g) Phi^-1(1 - 1/N) + g Phi^-1(1 - 1/(N e)) )``,
    ``g`` = Euler-Mascheroni constant, ``V`` = variance of the N trial Sharpes
    (per-period), ``N`` = number of independent trials (supplied by the caller).
    """
    if n_trials < 2:
        raise ValueError(f"n_trials must be >= 2, got {n_trials}")
    if not math.isfinite(var_sharpe) or var_sharpe < 0.0:
        raise ValueError(f"var_sharpe must be finite and >= 0, got {var_sharpe}")
    g = EULER_MASCHERONI
    q = (1.0 - g) * norm_ppf(1.0 - 1.0 / n_trials) + g * norm_ppf(
        1.0 - 1.0 / (n_trials * math.e)
    )
    return math.sqrt(var_sharpe) * q


@dataclass(frozen=True)
class DsrResult:
    """Result of :func:`deflated_sharpe_ratio`.  ``*_daily`` are per-day, ``*_annual``
    are ``daily * sqrt(periods_per_year)``; only the daily values enter the formulas."""

    n_obs: int
    n_trials: int
    periods_per_year: float
    sr_daily: float
    sr_annual: float
    skew: float
    kurt: float  # non-excess
    sr0_daily: float  # expected max Sharpe under H0
    sr0_annual: float
    var_trial_sharpe_daily: float
    psr_vs_zero: float  # PSR against SR* = 0 (no deflation)
    dsr: float  # PSR against SR* = sr0_daily


def deflated_sharpe_ratio(
    returns_selected: object,
    sharpe_of_all_trials: object,
    n_trials: int,
    periods_per_year: float = 252.0,
) -> DsrResult:
    """Deflated Sharpe Ratio, Bailey & Lopez de Prado (2014): ``DSR = PSR(SR0)``.

    * ``returns_selected``: DAILY returns of the selected (best) trial, length n.
    * ``sharpe_of_all_trials``: the PER-DAY (non-annualised) Sharpe ratios of the trials;
      their sample variance (ddof = 1) is ``V`` in ``SR0``.  Pass the Sharpes of ALL
      trials that were tried, not only the profitable ones.
    * ``n_trials``: ``N``, the number of independent trials behind the selection (60 for
      the pre-registered registry).  It is supplied by the caller, NOT inferred from
      ``len(sharpe_of_all_trials)`` (trials may be correlated; passing a smaller
      effective N is the caller's explicit, reportable choice).
    * Sharpe = mean/std (ddof = 1) of the selected returns; skewness ``m3/m2^1.5`` and
      NON-excess kurtosis ``m4/m2^2`` with biased central moments.
    * ``periods_per_year`` only converts the reported annualised values (252 default;
      a 5-day FX week is ~260).  It never enters the DSR.

    Caveat (also in the plan 14.7): independence of the N trials is assumed; correlated
    trials make the true expected maximum smaller, so the DSR is conservative.
    """
    r = _as_1d(returns_selected, "returns_selected", 30)
    sh = _as_1d(sharpe_of_all_trials, "sharpe_of_all_trials", 2)
    if periods_per_year <= 0 or not math.isfinite(periods_per_year):
        raise ValueError("periods_per_year must be positive and finite")
    n = r.shape[0]
    sd = float(r.std(ddof=1))
    if sd == 0.0:
        raise ValueError("returns_selected has zero variance; Sharpe ratio is undefined")
    sr = float(r.mean()) / sd
    c = r - r.mean()
    m2 = float(np.mean(c**2))
    skew = float(np.mean(c**3)) / m2**1.5
    kurt = float(np.mean(c**4)) / m2**2
    var_sh = float(np.var(sh, ddof=1))
    sr0 = expected_max_sharpe(var_sh, n_trials)
    ann = math.sqrt(periods_per_year)
    return DsrResult(
        n_obs=n,
        n_trials=n_trials,
        periods_per_year=float(periods_per_year),
        sr_daily=sr,
        sr_annual=sr * ann,
        skew=skew,
        kurt=kurt,
        sr0_daily=sr0,
        sr0_annual=sr0 * ann,
        var_trial_sharpe_daily=var_sh,
        psr_vs_zero=probabilistic_sharpe_ratio(sr, 0.0, n, skew, kurt),
        dsr=probabilistic_sharpe_ratio(sr, sr0, n, skew, kurt),
    )


def daily_sharpe(returns: object) -> FloatArray:
    """Per-day Sharpe (mean/std, ddof = 1) of every column of a (T, K) matrix; columns
    with zero variance get 0.0 (never NaN).  Helper to build ``sharpe_of_all_trials``."""
    mat = _as_2d(returns, "returns", 2)
    sd = mat.std(axis=0, ddof=1)
    mean = mat.mean(axis=0)
    const = np.ptp(mat, axis=0) == 0.0
    out = np.where(const, 0.0, mean / np.where(const, 1.0, sd))
    return out.astype(np.float64)


# --------------------------------------------------------------------------------------
# 5. PBO via CSCV
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PboResult:
    """Result of :func:`pbo_cscv`."""

    pbo: float  # share of splits with logit <= 0
    n_splits: int  # C(S, S/2)
    n_blocks: int
    rows_per_block: int
    rows_dropped: int  # remainder rows removed from the END
    n_trials: int
    metric: str
    logits: FloatArray  # one per split
    logit_summary: dict[str, float] = field(default_factory=dict)
    prob_loss: float = float("nan")  # share of splits where OOS metric of selected < 0
    degradation_slope: float = float("nan")  # OLS slope of OOS metric on IS metric
    degradation_intercept: float = float("nan")
    degradation_r2: float = float("nan")
    selection_counts: IntArray = field(default_factory=lambda: np.zeros(0, dtype=np.int64))


def pbo_cscv(
    returns: object,
    n_blocks: int = 16,
    metric: Literal["sharpe", "mean"] = "sharpe",
) -> PboResult:
    """Probability of Backtest Overfitting by combinatorially symmetric cross-validation,
    Bailey, Borwein, Lopez de Prado & Zhu (2017).

    Procedure (algorithm as remembered, UNVERIFIED AGAINST SOURCE in its details):

    1. Cut the ``T`` rows into ``S = n_blocks`` contiguous blocks of ``T // S`` rows; the
       remainder rows are dropped from the END (their number is returned).
    2. For each of the ``C(S, S/2)`` choices of ``S/2`` blocks (the in-sample half J; the
       complementary blocks form the out-of-sample half; all C(S,S/2) splits are used,
       so each partition appears twice with roles swapped) compute the performance
       metric of every trial on J and on its complement.
    3. ``n*`` = in-sample best trial (``argmax``; ties -> lowest index).
    4. Its out-of-sample relative rank ``w = r / (K + 1)`` where ``r`` in 1..K is its rank
       among the K OOS metrics (ascending, ties get the mid-rank).
    5. ``logit = ln(w / (1 - w))``;  ``PBO = share of splits with logit <= 0``.

    ``metric``: ``"sharpe"`` = per-day mean/std (ddof = 1) over the concatenated blocks of
    the half; a half in which a trial is constant (e.g. an all-zero column: never trades)
    gets Sharpe := 0.0, never NaN/Inf.  ``"mean"`` = mean daily return.

    Also returned: summary of the logit distribution, ``prob_loss`` (share of splits where
    the selected trial's OOS metric is negative) and the performance-degradation
    regression OOS ~ a + slope * IS of the selected trial (slope is NaN if the IS metric
    is constant).  Needs K >= 2 trials, even ``n_blocks`` >= 2 and >= 5 rows per block.
    Fully vectorised; runs all splits at once.
    """
    mat = _as_2d(returns, "returns", 2 * _MIN_BLOCK_ROWS, 2)
    if metric not in ("sharpe", "mean"):
        raise ValueError(f"metric must be 'sharpe' or 'mean', got {metric!r}")
    if n_blocks < 2 or n_blocks % 2 != 0:
        raise ValueError(f"n_blocks must be an even integer >= 2, got {n_blocks}")
    t_all, k_tr = mat.shape
    rows = t_all // n_blocks
    if rows < _MIN_BLOCK_ROWS:
        raise ValueError(
            f"need >= {_MIN_BLOCK_ROWS} rows per block: T={t_all}, n_blocks={n_blocks}"
        )
    used = rows * n_blocks
    dropped = t_all - used
    x = mat[:used]
    col_mean = x.mean(axis=0)
    xc = (x - col_mean).reshape(n_blocks, rows, k_tr)
    xr = x.reshape(n_blocks, rows, k_tr)
    blk_sum = xc.sum(axis=1)  # (S, K) centred sums
    blk_sq = (xc**2).sum(axis=1)
    blk_min = xr.min(axis=1)
    blk_max = xr.max(axis=1)

    half = n_blocks // 2
    combos = np.array(list(itertools.combinations(range(n_blocks), half)), dtype=np.int64)
    n_splits = combos.shape[0]
    mask = np.zeros((n_splits, n_blocks), dtype=bool)
    mask[np.arange(n_splits)[:, None], combos] = True
    comp = np.nonzero(~mask)[1].reshape(n_splits, half)
    n_half = float(half * rows)

    def half_metric(block_idx: IntArray, sel: NDArray[np.bool_]) -> FloatArray:
        s1 = sel.astype(np.float64) @ blk_sum  # (C, K)
        if metric == "mean":
            return np.asarray(s1 / n_half + col_mean, dtype=np.float64)
        s2 = sel.astype(np.float64) @ blk_sq
        var = (s2 - s1 * s1 / n_half) / (n_half - 1.0)
        const = blk_max[block_idx].max(axis=1) == blk_min[block_idx].min(axis=1)
        ok = (~const) & (var > 0.0)
        mean = s1 / n_half + col_mean
        sr = np.where(ok, mean / np.sqrt(np.where(ok, var, 1.0)), 0.0)
        return np.asarray(sr, dtype=np.float64)

    is_m = half_metric(combos, mask)
    oos_m = half_metric(comp, ~mask)

    star = np.argmax(is_m, axis=1)
    rowi = np.arange(n_splits)
    v = oos_m[rowi, star]
    less = np.sum(oos_m < v[:, None], axis=1).astype(np.float64)
    eq = np.sum(oos_m == v[:, None], axis=1).astype(np.float64)
    rank = less + (eq + 1.0) / 2.0  # mid-rank in 1..K
    w = rank / (k_tr + 1.0)
    logits = np.log(w / (1.0 - w))
    pbo = float(np.mean(logits <= 0.0))

    is_sel = is_m[rowi, star]
    var_is = float(np.var(is_sel))
    if var_is > 0.0:
        slope = float(np.cov(is_sel, v, bias=True)[0, 1]) / var_is
        icpt = float(v.mean()) - slope * float(is_sel.mean())
        var_oos = float(np.var(v))
        r2 = (float(np.cov(is_sel, v, bias=True)[0, 1]) ** 2 / (var_is * var_oos)) if var_oos > 0 else 0.0
    else:
        slope = icpt = r2 = float("nan")

    qs = np.quantile(logits, [0.05, 0.25, 0.5, 0.75, 0.95])
    summary = {
        "mean": float(logits.mean()),
        "std": float(logits.std()),
        "min": float(logits.min()),
        "q05": float(qs[0]),
        "q25": float(qs[1]),
        "median": float(qs[2]),
        "q75": float(qs[3]),
        "q95": float(qs[4]),
        "max": float(logits.max()),
    }
    return PboResult(
        pbo=pbo,
        n_splits=int(n_splits),
        n_blocks=n_blocks,
        rows_per_block=rows,
        rows_dropped=dropped,
        n_trials=k_tr,
        metric=metric,
        logits=logits.astype(np.float64),
        logit_summary=summary,
        prob_loss=float(np.mean(v < 0.0)),
        degradation_slope=slope,
        degradation_intercept=icpt,
        degradation_r2=r2,
        selection_counts=np.bincount(star, minlength=k_tr).astype(np.int64),
    )


# --------------------------------------------------------------------------------------
# 6. bootstrap CI for one strategy's trade sequence
# --------------------------------------------------------------------------------------

Statistic = Callable[[FloatArray], float]


def stat_mean(x: FloatArray) -> float:
    """Expectancy: mean PnL per trade."""
    return float(np.mean(x))


def stat_profit_factor(x: FloatArray) -> float:
    """Gross profit / gross loss.  No losing trade: ``+inf`` if there is any profit,
    ``0.0`` if the sequence is all zeros."""
    gp = float(x[x > 0].sum())
    gl = float(-x[x < 0].sum())
    if gl == 0.0:
        return math.inf if gp > 0.0 else 0.0
    return gp / gl


def stat_max_drawdown(x: FloatArray) -> float:
    """Maximum drawdown (a non-negative number, in PnL units) of the cumulative sum,
    with the starting level 0 counted as a peak."""
    cum = np.concatenate(([0.0], np.cumsum(x)))
    peak = np.maximum.accumulate(cum)
    return float(np.max(peak - cum))


@dataclass(frozen=True)
class BootstrapCI:
    """Percentile bootstrap interval of one statistic."""

    point: float
    lower: float
    upper: float
    level: float
    n_boot: int
    mean_block: float
    kind: str  # "stationary" or "iid"
    n_obs: int


def bootstrap_ci(
    trade_pnl: object,
    statistic: Statistic,
    mean_block: float,
    n_boot: int,
    rng: np.random.Generator,
    level: float = 0.95,
) -> BootstrapCI:
    """Stationary-bootstrap percentile CI of ``statistic`` for ONE strategy's trade PnL
    sequence (in trade order).  ``statistic`` maps a 1-D array to a float
    (see :func:`stat_mean`, :func:`stat_profit_factor`, :func:`stat_max_drawdown`).

    The interval is formed from order statistics of the sorted bootstrap values
    (``method="lower"`` for the lower and ``"higher"`` for the upper end, i.e. never
    interpolating), so ``+inf`` values (profit factor without losses) are handled and the
    interval is marginally conservative.  A NaN or -inf statistic raises.
    """
    _check_rng(rng)
    x = _as_1d(trade_pnl, "trade_pnl", 10)
    if not 0.0 < level < 1.0:
        raise ValueError(f"level must be in (0, 1), got {level}")
    if n_boot < 100:
        raise ValueError(f"n_boot must be >= 100, got {n_boot}")
    n = x.shape[0]
    idx = stationary_bootstrap_indices(n, mean_block, n_boot, rng)
    samples = x[idx]
    vals = np.empty(n_boot, dtype=np.float64)
    for b in range(n_boot):
        vals[b] = statistic(samples[b])
    point = float(statistic(x))
    if np.any(np.isnan(vals)) or math.isnan(point) or np.any(vals == -np.inf):
        raise ValueError("statistic returned NaN or -inf")
    alpha = 1.0 - level
    lo = float(np.quantile(vals, alpha / 2.0, method="lower"))
    hi = float(np.quantile(vals, 1.0 - alpha / 2.0, method="higher"))
    kind = "iid" if mean_block == 1.0 else "stationary"
    return BootstrapCI(
        point=point,
        lower=lo,
        upper=hi,
        level=level,
        n_boot=n_boot,
        mean_block=float(mean_block),
        kind=kind,
        n_obs=n,
    )


def iid_ci(
    trade_pnl: object,
    statistic: Statistic,
    n_boot: int,
    rng: np.random.Generator,
    level: float = 0.95,
) -> BootstrapCI:
    """I.i.d. bootstrap percentile CI (``mean_block = 1``), for the side-by-side
    comparison asked for in VALIDATION_PLAN 14.3 (must not influence acceptance)."""
    return bootstrap_ci(trade_pnl, statistic, 1.0, n_boot, rng, level)
