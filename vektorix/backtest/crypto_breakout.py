"""Volatility-breakout strategy of CRYPTO_VOL_BREAKOUT_PREREG.md on 1m bars: signals, the nine frozen trials, the trial function.

Look-ahead: signal-timeframe bars are built from COMPLETE groups of 1m bars; the indicator of bar ``t`` uses bars ``<= t`` (channel
and ATR threshold use ``<= t-1``); the entry is the OPEN of the first 1m bar after the signal bar's close. Indicators run over the
whole history (warm-up from the first bar), entries are limited to the requested period, so a block gives the same signals as the
full run. Risk limits and sizing come from the shared ``CryptoGate`` (PR #9), the fills from ``crypto_sim``.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from vektorix.backtest import selection_stats
from vektorix.backtest.crypto_costs import CryptoCosts
from vektorix.backtest.crypto_sim import MINUTE_MS, Bars, simulate_trade
from vektorix.backtest.risk_guard import CryptoGate, LotRules, RiskGuard, RiskLimits
from vektorix.backtest.walk_forward import (
    Block,
    Trade,
    TrialFn,
    TrialRun,
    WalkForwardResult,
    evaluate_blocks,
    span_ms,
    with_dsr,
)

ATR_N = 14
VOL_LOOKBACK = 100
VOL_RATIO = 1.2
CHANDELIER_ATR = 3.0
SESSION_HOURS = range(12, 21)  # signal bars OPENING 12:00 .. 20:59 UTC


@dataclass(frozen=True)
class Params:
    name: str
    tf_min: int = 60
    L: int = 20
    k: float = 0.25
    m: float = 1.5
    r: float | None = 2.0  # TP = r * m * ATR; None = no TP
    T: int = 24  # time exit, signal bars
    trail: bool = False
    vol_filter: bool = False
    session: bool = False
    risk: float = 0.02
    leverage: float = 5.0


BASE = Params("CRY1-h1-base-l20")
TRIALS: tuple[Params, ...] = (
    BASE,
    replace(BASE, name="CRY2-m30-l20", tf_min=30),
    replace(BASE, name="CRY3-m15-l20", tf_min=15),
    replace(BASE, name="CRY4-h1-l40", L=40),
    replace(BASE, name="CRY5-h1-wide-stop", m=2.5, r=1.5),
    replace(BASE, name="CRY6-h1-chandelier", r=None, trail=True, T=48),
    replace(BASE, name="CRY7-h1-vol-filter", vol_filter=True),
    replace(BASE, name="CRY8-h1-aggressive", risk=0.03, leverage=10.0),
    replace(BASE, name="CRY9-h1-us-session", session=True),
)
assert len(TRIALS) == 9


@dataclass(frozen=True)
class SymbolData:
    symbol: str
    bars: Bars
    funding_ts: list[int]
    funding_rate: list[float]


@dataclass(frozen=True)
class TF:
    """Signal-timeframe bars. ``last_1m`` = index of the last 1m bar of each; the entry bar is ``last_1m + 1``."""

    open_ts: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray  # noqa: E741
    c: np.ndarray
    last_1m: np.ndarray


def aggregate(bars: Bars, tf_min: int) -> TF:
    tf_ms = tf_min * MINUTE_MS
    g = bars.ts // tf_ms
    cut = np.flatnonzero(np.diff(g)) + 1
    starts = np.concatenate(([0], cut))
    ends = np.concatenate((cut, [len(g)]))
    full = (ends - starts) == tf_min
    h = np.maximum.reduceat(bars.h, starts)[full]
    lo = np.minimum.reduceat(bars.l, starts)[full]
    s, e = starts[full], ends[full]
    return TF(bars.ts[s], bars.o[s], h, lo, bars.c[e - 1], e - 1)


def wilder_atr(h: np.ndarray, lo: np.ndarray, c: np.ndarray, n: int = ATR_N) -> np.ndarray:
    pc = np.concatenate(([np.nan], c[:-1]))
    tr = np.fmax(np.fmax(h - lo, np.abs(h - pc)), np.abs(lo - pc))
    tr[0] = h[0] - lo[0]
    atr = np.full(len(c), np.nan)
    if len(c) >= n:
        atr[n - 1] = tr[:n].mean()
        for i in range(n, len(c)):
            atr[i] = (atr[i - 1] * (n - 1) + tr[i]) / n
    return atr


@dataclass(frozen=True)
class Signals:
    tf: TF
    atr: np.ndarray
    side: np.ndarray  # int8 per signal bar: +1, -1, 0


def signals(bars: Bars, p: Params) -> Signals:
    tf = aggregate(bars, p.tf_min)
    atr = wilder_atr(tf.h, tf.l, tf.c)
    n = len(tf.c)
    hi_ch = np.full(n, np.nan)
    lo_ch = np.full(n, np.nan)
    if n > p.L:
        hi_ch[p.L :] = sliding_window_view(tf.h, p.L).max(axis=1)[
            : n - p.L
        ]  # max of bars t-L .. t-1
        lo_ch[p.L :] = sliding_window_view(tf.l, p.L).min(axis=1)[: n - p.L]
    atr_prev = np.concatenate(([np.nan], atr[:-1]))
    with np.errstate(invalid="ignore"):
        up = tf.c > hi_ch + p.k * atr_prev
        dn = tf.c < lo_ch - p.k * atr_prev
        ok = np.isfinite(hi_ch) & np.isfinite(atr_prev) & np.isfinite(atr)
        if p.vol_filter and n > VOL_LOOKBACK:
            med = np.full(n, np.nan)
            med[VOL_LOOKBACK:] = np.median(sliding_window_view(atr, VOL_LOOKBACK), axis=1)[
                : n - VOL_LOOKBACK
            ]
            ok &= atr_prev / med > VOL_RATIO
        elif p.vol_filter:
            ok &= False
        if p.session:
            hours = (tf.open_ts // 3_600_000) % 24
            ok &= np.isin(hours, list(SESSION_HOURS))
    side = np.where(ok & up & ~dn, 1, np.where(ok & dn & ~up, -1, 0)).astype(np.int8)
    return Signals(tf, atr, side)


def costs_for(symbol: str, cost_mult: float, **kw: float) -> CryptoCosts:
    base = CryptoCosts.for_symbol(symbol, **kw)
    return replace(
        base,
        taker_fee=base.taker_fee * cost_mult,
        maker_fee=base.maker_fee * cost_mult,
        slip_bps=base.slip_bps * cost_mult,
    )


def make_trial_fn(
    data: Sequence[SymbolData],
    p: Params,
    *,
    start_balance: float,
    cost_mult: float = 1.0,
    view: str = "capped",
    diag: Counter[str] | None = None,
    cost_kw: dict[str, float] | None = None,
) -> TrialFn:
    """``view``: ``capped`` (trades whose loss at the stop exceeds 3 % are rejected; gates the demo stage) or ``flagged`` (all trades)."""
    if view not in ("capped", "flagged"):
        raise ValueError("view must be 'capped' or 'flagged'")
    sig = {d.symbol: signals(d.bars, p) for d in data}
    costs = {d.symbol: costs_for(d.symbol, cost_mult, **(cost_kw or {})) for d in data}
    by_symbol = {d.symbol: d for d in data}
    tf_atr_1m = {}
    for d in (
        data
    ):  # ATR of the signal bar that CLOSES with this 1m bar (NaN elsewhere), for the chandelier
        a = np.full(len(d.bars.ts), np.nan)
        a[sig[d.symbol].tf.last_1m] = sig[d.symbol].atr
        tf_atr_1m[d.symbol] = a
    limits = RiskLimits(
        margin_stop_out=0,
        flag_only=frozenset({"TRADE_RISK", "OPEN_RISK"}) if view == "flagged" else frozenset(),
    )

    def trial(first: str, last: str) -> TrialRun:
        start, end = span_ms(first, last)
        guard = RiskGuard(start_balance, limits)
        rules = {
            s: LotRules(c.step, c.min_qty, p.leverage, 1.0, c.min_notional, mmr=c.mmr)
            for s, c in costs.items()
        }
        gate = CryptoGate(guard, rules, p.risk)
        cut: dict[str, int] = {}
        for d in data:
            cut[d.symbol] = int(np.searchsorted(d.bars.ts, end))
            guard.attach_quotes(
                d.symbol,
                d.bars.ts[: cut[d.symbol]] + MINUTE_MS,
                d.bars.c[: cut[d.symbol]],
                d.bars.c[: cut[d.symbol]],
            )
        events: list[tuple[int, str, int]] = []  # (entry ms, symbol, signal bar)
        for d in data:
            s = sig[d.symbol]
            for k in np.flatnonzero(s.side):
                i = int(s.tf.last_1m[k]) + 1
                if i < cut[d.symbol] and start <= int(d.bars.ts[i]) < end:
                    events.append((int(d.bars.ts[i]), d.symbol, int(k)))
        events.sort()
        busy: dict[str, int] = {}
        trades: list[Trade] = []
        for ts, symbol, t_ in events:
            t = t_
            if busy.get(symbol, -1) > ts:
                continue
            d, s, c = by_symbol[symbol], sig[symbol], costs[symbol]
            bars = Bars(
                d.bars.ts[: cut[symbol]],
                d.bars.o[: cut[symbol]],
                d.bars.h[: cut[symbol]],
                d.bars.l[: cut[symbol]],
                d.bars.c[: cut[symbol]],
            )
            i = int(s.tf.last_1m[t]) + 1
            side, entry, dist = int(s.side[t]), float(bars.o[i]), p.m * float(s.atr[t])
            equity = guard.equity
            qty, why = gate.approve(symbol, ts, side, entry, dist / entry)
            if qty <= 0.0:
                if diag is not None:
                    diag[f"skip:{why}"] += 1
                continue
            sl = entry - side * dist
            tp = None if p.r is None else entry + side * p.r * dist
            tr = trailing(side, tf_atr_1m[symbol], sl) if p.trail else None
            f_rate = [x * cost_mult for x in d.funding_rate]
            res = simulate_trade(
                bars,
                i,
                side,
                qty,
                sl,
                tp,
                c,
                p.leverage,
                d.funding_ts,
                f_rate,
                time_exit_i=i + p.T * p.tf_min,
                sl_updater=tr,
            )
            in_bar = res.reason not in ("sl_gap", "time")
            exit_ms = int(bars.ts[res.exit_i]) + (
                MINUTE_MS if res.reason == "end_of_data" else MINUTE_MS - 1 if in_bar else 0
            )
            reason = "END_OF_FOLD" if res.reason == "end_of_data" else res.reason.upper()
            gate.exited(symbol, exit_ms, res.pnl)
            busy[symbol] = exit_ms
            risk_usd = qty * dist
            if diag is not None:
                diag["trade"] += 1
                if why != "OK":
                    diag["flag:" + why] += 1
            trades.append(
                {
                    "symbol": symbol,
                    "side": side,
                    "qty": qty,
                    "entry_ms": ts,
                    "exit_ms": exit_ms,
                    "entry_px": res.entry_px,
                    "exit_px": res.exit_px,
                    "exit_reason": reason,
                    "gross_usd": res.gross,
                    "fees_usd": res.fees,
                    "slippage_usd": res.slippage,
                    "funding_usd": res.funding,
                    "net_usd": res.pnl,
                    "initial_risk_usd": risk_usd,
                    "risk_pct_equity": 100 * risk_usd / equity,
                    "flags": why,
                }
            )
        guard.finish()
        return TrialRun.from_guard(
            trades, guard, quotes_ms=tuple(d.bars.ts[: cut[d.symbol]] + MINUTE_MS for d in data)
        )

    return trial


def trailing(
    side: int, atr_at_close: np.ndarray, sl0: float
) -> Callable[[int, float, float], float]:
    """Chandelier: best CLOSE of closed signal bars since entry minus 3 ATR; only called results at signal-bar closes count."""
    state: dict[str, float | None] = {"best": None}

    def update(j: int, close: float, sl: float) -> float:
        a = atr_at_close[j]
        if not math.isfinite(a):
            return sl
        b = state["best"]
        b = close if b is None else (max(b, close) if side > 0 else min(b, close))
        state["best"] = b
        return float(b - side * CHANDELIER_ATR * a)

    return update


# ---------------------------------------------------------------------------------------------------------------------
# periods frozen in the pre-registration


IS_WINDOW = ("2020-04-01", "2023-06-30")
OOS_BLOCKS: tuple[tuple[str, str, str], ...] = (
    ("2023H2", "2023-07-01", "2023-12-31"),
    ("2024H1", "2024-01-01", "2024-06-30"),
    ("2024H2", "2024-07-01", "2024-12-31"),
    ("2025H1", "2025-01-01", "2025-06-30"),
    ("2025H2", "2025-07-01", "2025-12-31"),
    ("2026H1", "2026-01-01", "2026-06-30"),
    ("2026-07..11", "2026-07-01", "2026-11-30"),
)
N_TRIALS_TOTAL = 141
N_SHARPES = 9  # registered trials of the crypto hypothesis


def load_symbol(symbol: str, root: str) -> SymbolData:
    import pandas as pd  # local: the module itself is numpy-only

    k = pd.read_parquet(f"{root}/{symbol}_1m.parquet")
    f = pd.read_parquet(f"{root}/{symbol}_funding.parquet")
    ts = (
        (k["ts"].astype("int64") // 1_000_000).to_numpy()
        if k["ts"].dt.unit == "ns"
        else k["ts"].astype("int64").to_numpy()
    )
    if k["ts"].dt.unit == "us":
        ts = k["ts"].astype("int64").to_numpy() // 1000
    if k["ts"].dt.unit == "ms":
        ts = k["ts"].astype("int64").to_numpy()
    fu = f["ts"]
    fts = (fu.astype("int64") // {"ns": 1_000_000, "us": 1000, "ms": 1}[fu.dt.unit]).tolist()
    arr = {c: k[c].to_numpy(dtype=float) for c in ("open", "high", "low", "close")}
    return SymbolData(
        symbol,
        Bars(ts.astype(np.int64), arr["open"], arr["high"], arr["low"], arr["close"]),
        fts,
        f["last_funding_rate"].astype(float).tolist(),
    )


def summary(
    trades: Sequence[Trade], daily_returns: Sequence[float], start_balance: float, max_dd: float
) -> dict[str, Any]:
    """Row values of the mandatory report table (one column)."""
    net = math.fsum(t["net_usd"] for t in trades)
    wins = [t["net_usd"] for t in trades if t["net_usd"] > 0]
    losses = [t["net_usd"] for t in trades if t["net_usd"] < 0]
    r = np.asarray(daily_returns, dtype=float)
    days = max(len(r), 1)
    equity = start_balance * float(np.prod(1 + r)) if len(r) else start_balance
    return {
        "net_usd": net,
        "net_pct": 100 * net / start_balance,
        "final_equity_chained": equity,
        "daily_avg_pct": 100 * float(r.mean()) if len(r) else 0.0,
        "weekly_pct": 100 * ((1 + float(r.mean())) ** 7 - 1) if len(r) else 0.0,
        "monthly_pct": 100 * ((1 + float(r.mean())) ** 30 - 1) if len(r) else 0.0,
        "win_rate_pct": 100 * len(wins) / len(trades) if trades else 0.0,
        "profit_factor": (math.fsum(wins) / -math.fsum(losses)) if losses else None,
        "max_dd_pct": 100 * max_dd,
        "sharpe_annual": float(r.mean() / r.std() * math.sqrt(365))
        if len(r) > 1 and r.std() > 0
        else None,
        "recovery_factor": (net / start_balance) / max_dd if max_dd > 0 else None,
        "expectancy_usd": net / len(trades) if trades else 0.0,
        "trades": len(trades),
        "avg_duration_h": float(
            np.mean([(t["exit_ms"] - t["entry_ms"]) / 3_600_000 for t in trades])
        )
        if trades
        else 0.0,
        "fees_usd": math.fsum(t["fees_usd"] for t in trades),
        "slippage_usd": math.fsum(t["slippage_usd"] for t in trades),
        "funding_usd": math.fsum(t["funding_usd"] for t in trades),
        "calendar_days": days,
    }


def sharpe_of(result: WalkForwardResult) -> float:
    """Per-day Sharpe of one trial's chained daily returns at cost x1.0: the ``trial_sharpes`` entry of that trial."""
    r = np.asarray(result.base.daily_returns, dtype=float)
    return float(selection_stats.daily_sharpe(r[:, None])[0]) if len(r) > 1 and r.std() > 0 else 0.0


def evaluate_trials(
    data: Sequence[SymbolData],
    trials: Sequence[Params],
    blocks: Sequence[Block],
    *,
    start_balance: float,
    view: str = "capped",
    cost_mults: Sequence[float] = (1.0, 1.25, 1.5),
    n_trials: int = N_TRIALS_TOTAL,
    trial_sharpes: Sequence[float] | None = None,
    cost_kw: dict[str, float] | None = None,
    diag: dict[str, Counter[str]] | None = None,
) -> tuple[dict[str, WalkForwardResult], list[float]]:
    """Run ``trials`` on ``blocks`` (one account per call: pass ONE symbol in ``data`` for the separate BTC / ETH accounts).

    Returns ``(results by trial name, sharpes of these trials)``. With ``trial_sharpes`` given (the Sharpes of all nine trials,
    taken in-sample) the DSR is filled from them; without, the DSR stays None and the demo gate fails.
    """
    out: dict[str, WalkForwardResult] = {}
    for p in trials:
        g = None if diag is None else diag.setdefault(p.name, Counter())
        out[p.name] = evaluate_blocks(
            lambda m, p=p, g=g: make_trial_fn(  # type: ignore[misc]
                data,
                p,
                start_balance=start_balance,
                cost_mult=m,
                view=view,
                diag=g if m == 1.0 else None,
                cost_kw=cost_kw,
            ),
            blocks,
            start_balance=start_balance,
            n_trials=n_trials,
            n_sharpes=N_SHARPES,
            cost_mults=cost_mults,
            days="all",
        )
    sharpes = [sharpe_of(r) for r in out.values()]
    if trial_sharpes is not None:
        out = {k: with_dsr(r, trial_sharpes) for k, r in out.items()}
    return out, sharpes
