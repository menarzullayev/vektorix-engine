"""F7 pairs trading: entry COUNTS only (prereg-v4 stage 1). No return, P/L or win/loss is computed anywhere in this module.

Two rules, both on closed bars, one open position per pair:

* ``ggr_entries``: the source rule, Gatev, Goetzmann, Rouwenhorst (2006), section 2. Formation 12 months, trading the next 6
  months, daily closes normalised to 1; open when the normalised prices differ by more than 2 formation standard deviations;
  close at the next crossing of the prices or on the last day of the trading period. The paper has no Stop-Loss.
* ``z_entries``: the card of the register (HYPOTHESIS_CARDS_V4 F7, F7_design section 1): rolling OLS beta on H1 log prices,
  z-score of the spread, entry at |z| >= z0 from inside, exit at z = 0 or |z| >= 3.5; optional gates B1, B2a, B2b, B3.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

F = NDArray[np.float64]
Z_STOP = 3.5
MAX_ADF_LAG = 12
BETA_TOLERANCE = (
    0.05  # F7_design 2.1: allowed gap between the realised and the estimated hedge ratio
)


@dataclass(frozen=True)
class Entry:
    i: int  # index of the bar whose close gives the signal
    beta: float
    stop_dist: float  # log-spread distance from the signal close to the stop (|z| = 3.5); nan for the source rule
    sigma: float


def ggr_entries(
    a: F, b: F, month: NDArray[np.int64], first_trading_month: int, renormalise: bool
) -> list[Entry]:
    """Entries of the source rule on daily closes. ``month``: consecutive month number of each day. Trading periods of 6 months
    start at ``first_trading_month``; each needs its full 12 formation months in the data. ``renormalise``: prices are set to 1
    again on the first trading day (the paper does not say; both readings are counted)."""
    out: list[Entry] = []
    m0 = first_trading_month
    while m0 <= month[-1]:
        form = np.flatnonzero((month >= m0 - 12) & (month < m0))
        trade = np.flatnonzero((month >= m0) & (month < m0 + 6))
        m0 += 6
        if not len(trade) or month[form[0]] != m0 - 18:
            continue
        sigma = float(np.std(a[form] / a[form[0]] - b[form] / b[form[0]], ddof=1))
        base = trade[0] if renormalise else form[0]
        s = a[trade] / a[base] - b[trade] / b[base]
        side = 0.0
        for k, v in zip(trade, s, strict=True):
            if side and v * side <= 0:
                side = 0.0
            elif not side and abs(v) > 2 * sigma:
                side = float(np.sign(v))
                out.append(Entry(int(k), 1.0, float("nan"), sigma))
    return out


def s1_z(la: F, lb: F, win: int) -> F:
    """The z of the S1 count (``research/tools/f6_f7_s1_counts.py``), kept only to reproduce its 229. It is NOT the spread's
    z-score: each past bar carries its own beta, so a change of beta times log(GBPUSD) moves the "spread" by itself."""
    x, y = pd.Series(lb), pd.Series(la)
    spread = y - y.rolling(win).cov(x) / x.rolling(win).var() * x
    z: F = ((spread - spread.rolling(win).mean()) / spread.rolling(win).std()).to_numpy()
    return z


def rolling_fit(la: F, lb: F, win: int) -> tuple[F, F, F]:
    """OLS of ``la`` on ``lb`` over the ``win`` closed bars ending at each bar: ``(alpha, beta, sigma of the residuals)``."""
    x, y = pd.Series(lb), pd.Series(la)
    vx = x.rolling(win).var()
    beta = y.rolling(win).cov(x) / vx
    alpha = y.rolling(win).mean() - beta * x.rolling(win).mean()
    sigma = np.sqrt((y.rolling(win).var() - beta**2 * vx).clip(lower=0))
    return alpha.to_numpy(), beta.to_numpy(), sigma.to_numpy()


def crossings(z: F, z0: float) -> NDArray[np.int64]:
    out = np.abs(z) >= z0
    return np.flatnonzero(out & ~np.r_[False, out[:-1]])


def _ols(x: F, y: F) -> tuple[F, F, F]:
    xtx = np.linalg.inv(x.T @ x)
    c = xtx @ x.T @ y
    return c, y - x @ c, xtx


def adf_t(e: F) -> float:
    """ADF t-statistic without constant (the residuals already have mean zero), lag 0..12 by AIC on a common sample."""
    d = np.diff(e)
    p = MAX_ADF_LAG
    y = d[p:]
    cols = [e[p:-1]] + [d[p - k : -k] for k in range(1, p + 1)]
    best, t = np.inf, 0.0
    for lag in range(p + 1):
        x = np.column_stack(cols[: lag + 1])
        c, r, xtx = _ols(x, y)
        rss = float(r @ r)
        aic = len(y) * np.log(rss / len(y)) + 2 * (lag + 1)
        if aic < best:
            best, t = aic, float(c[0] / np.sqrt(rss / (len(y) - lag - 1) * xtx[0, 0]))
    return t


def eg_critical_5pct(n: int) -> float:
    """MacKinnon (2010) response surface: Engle-Granger, 2 variables, constant, 5 % (Table 2; 1/n^3 term < 2e-4)."""
    return -3.33613 - 6.1101 / n - 6.823 / n**2


def gates(la: F, lb: F) -> dict[str, bool]:
    """B1, B2a, B2b, B3 of F7_design section 1.2 on one estimation window that ends at the decision bar."""
    n = len(la)
    x = np.column_stack([np.ones(n), lb])
    c, e, xtx = _ols(x, la)
    u = x * e[:, None]
    s = u.T @ u
    lags = int(4 * (n / 100) ** (2 / 9))  # Newey-West rule of thumb; F7_design does not fix the lag
    for k in range(1, lags + 1):
        g = u[k:].T @ u[:-k]
        s += (1 - k / (lags + 1)) * (g + g.T)
    width = 2 * 1.96 * float(np.sqrt((xtx @ s @ xtx)[1, 1]))
    phi = float(e[1:] @ e[:-1] / (e[:-1] @ e[:-1]))
    tau = -1 / np.log(phi) if 0 < phi < 1 else (0.0 if phi <= 0 else np.inf)
    return {
        "B1": adf_t(e) < eg_critical_5pct(n),
        "B2a": abs(float(c[1]) - 1) <= 0.5,
        "B2b": width <= 0.40,
        "B3": tau <= n / 2,
    }


def z_entries(la: F, lb: F, win: int, z0: float, use_gates: tuple[str, ...] = ()) -> list[Entry]:
    """Entries of the register's rule with one open position. Alpha, beta and sigma are frozen at the entry bar (B4); the position
    ends when the frozen z reaches 0 or 3.5. The card gives no length for its time stop, so none is applied; the number of raw
    crossings is the ceiling for any exit rule."""
    alpha, beta, sigma = rolling_fit(la, lb, win)
    z = (la - alpha - beta * lb) / sigma
    cand = crossings(z, z0)
    out: list[Entry] = []
    free_from = 0
    for i in cand.tolist():
        if i < free_from or abs(z[i]) >= Z_STOP:
            continue
        w = slice(i - win + 1, i + 1)
        if use_gates:
            g = gates(la[w], lb[w])
            if not all(g[k] for k in use_gates):
                continue
        side = float(np.sign(z[i]))
        held = side * (la[i + 1 :] - alpha[i] - beta[i] * lb[i + 1 :]) / sigma[i]
        end = np.flatnonzero((held <= 0) | (held >= Z_STOP))
        free_from = i + 1 + int(end[0]) if len(end) else len(z)
        out.append(
            Entry(i, float(beta[i]), float((Z_STOP - abs(z[i])) * sigma[i]), float(sigma[i]))
        )
    return out


def smallest_loss_at_stop(
    e: Entry, usd_a: float, usd_b: float, max_steps: int = 20
) -> tuple[float, int, int] | None:
    """``(USD loss at the stop, steps of leg A, steps of leg B)`` for the smallest lot pair whose hedge ratio is within
    ``BETA_TOLERANCE`` of beta (spread cost not included). ``usd_a``, ``usd_b``: notional of the minimum lot of each leg. None: beta <= 0 or no pair up to ``max_steps``."""
    if e.beta <= 0:
        return None
    for na in range(1, max_steps + 1):
        nb = round(e.beta * na * usd_a / usd_b)
        if nb >= 1 and abs(nb * usd_b / (na * usd_a) - e.beta) <= BETA_TOLERANCE:
            return na * usd_a * e.stop_dist, na, nb
    return None
