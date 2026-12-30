"""Unit tests: crypto breakout signals and trial function on synthetic 1m data (no real market data)."""

from __future__ import annotations

from collections import Counter

import numpy as np
import pytest

from vektorix.backtest.crypto_breakout import (
    BASE,
    TRIALS,
    SymbolData,
    aggregate,
    evaluate_trials,
    make_trial_fn,
    signals,
    summary,
    wilder_atr,
)
from vektorix.backtest.crypto_sim import Bars
from vektorix.backtest.walk_forward import Block, demo_gate, evaluate_blocks

T0 = 1_704_067_200_000  # 2024-01-01 00:00 UTC
DAYS = 90


def synth(seed: int = 7, start_px: float = 40_000.0) -> SymbolData:
    rng = np.random.default_rng(seed)
    n = DAYS * 1440
    drift = np.repeat(rng.normal(0, 4e-5, n // 600 + 1), 600)[:n]
    vol = np.repeat(rng.choice([2e-4, 4e-4, 9e-4], n // 600 + 1), 600)[:n]
    c = start_px * np.exp(np.cumsum(drift + rng.normal(0, 1, n) * vol))
    o = np.concatenate(([start_px], c[:-1]))
    wick = np.abs(rng.normal(0, 1, n)) * vol * c
    h, lo = np.maximum(o, c) + wick, np.minimum(o, c) - wick
    ts = T0 + 60_000 * np.arange(n, dtype=np.int64)
    fts = (T0 + 8 * 3_600_000 * np.arange(1, DAYS * 3 + 1)).tolist()
    return SymbolData("BTCUSDT", Bars(ts, o, h, lo, c), fts, [0.0001] * len(fts))


def test_nine_frozen_trials() -> None:
    assert [t.name[:4] for t in TRIALS] == [f"CRY{i}" for i in range(1, 10)]
    assert TRIALS[7].risk == 0.03 and TRIALS[7].leverage == 10.0 and TRIALS[5].r is None


def test_aggregate_matches_manual() -> None:
    d = synth()
    tf = aggregate(d.bars, 60)
    b = d.bars
    assert len(tf.c) == DAYS * 24
    assert tf.o[1] == b.o[60] and tf.c[1] == b.c[119]
    assert tf.h[1] == b.h[60:120].max() and tf.l[1] == b.l[60:120].min() and tf.last_1m[1] == 119


def test_wilder_atr_first_value_is_mean_tr() -> None:
    h, lo, c = np.array([2.0, 3, 4]), np.array([1.0, 1, 2]), np.array([1.5, 2, 3])
    atr = wilder_atr(h, lo, c, 2)
    assert np.isnan(atr[0]) and atr[1] == pytest.approx((1.0 + 2.0) / 2)
    assert atr[2] == pytest.approx((atr[1] + 2.0) / 2)


def test_signals_do_not_look_ahead() -> None:
    d = synth()
    cut = 40 * 1440
    full = signals(d.bars, BASE)
    b = d.bars
    part = signals(Bars(b.ts[:cut], b.o[:cut], b.h[:cut], b.l[:cut], b.c[:cut]), BASE)
    n = len(part.side)
    assert n == cut // 60 and (full.side[:n] == part.side).all()
    assert np.allclose(full.atr[:n], part.atr, equal_nan=True) and full.side.any()


def test_trial_runs_through_walk_forward_and_costs_hurt() -> None:
    d = synth()
    blocks = [Block("a", "2024-01-20", "2024-02-20"), Block("b", "2024-02-21", "2024-03-25")]
    diag: Counter[str] = Counter()
    res = evaluate_blocks(
        lambda m: make_trial_fn([d], BASE, start_balance=1000.0, cost_mult=m, diag=diag),
        blocks,
        start_balance=1000.0,
        n_trials=141,
        n_sharpes=9,
        days="all",
    )
    base, hi = res.by_cost[1.0], res.by_cost[1.5]
    assert len(base.trades) > 5 and diag["trade"] > 5
    assert hi.net_usd < base.net_usd
    assert all(t["exit_ms"] >= t["entry_ms"] for t in base.trades)
    assert set(demo_gate(res)["checks"]) == {
        "profit_factor",
        "trades",
        "dsr",
        "cost_x1.25_profitable",
        "max_dd",
        "not_halted",
        "cost_x1.25_not_halted",
    }
    s = summary(base.trades, base.daily_returns, 1000.0, base.max_dd)
    assert s["trades"] == len(base.trades) and s["fees_usd"] > 0 and s["slippage_usd"] > 0


def test_small_account_views_differ_on_forced_min_lot() -> None:
    d = synth()
    p = TRIALS[4]  # CRY5: wide stop, min lot loses more than 3 % of $50
    n = {}
    for view in ("capped", "flagged"):
        run = make_trial_fn([d], p, start_balance=50.0, view=view)("2024-02-01", "2024-03-20")
        n[view] = [t for t in run.trades if t["flags"] != "OK"], len(run.trades)
    assert n["flagged"][1] > n["capped"][1] and n["capped"][0] == [] and n["flagged"][0]
    assert all(t["risk_pct_equity"] > 3.0 for t in n["flagged"][0])


def test_evaluate_trials_exposes_sharpes_and_dsr() -> None:
    d = synth()
    blocks = [Block("a", "2024-01-20", "2024-03-25")]
    res, sh = evaluate_trials([d], TRIALS, blocks, start_balance=1000.0, cost_mults=(1.0,))
    assert len(sh) == 9 and all(
        r.dsr is None for r in res.values()
    )  # no trial_sharpes given: no DSR
    few, _ = evaluate_trials(
        [d], TRIALS[:1], blocks, start_balance=1000.0, cost_mults=(1.0,), trial_sharpes=sh[:3]
    )
    assert next(iter(few.values())).dsr is None  # fewer than the 9 registered Sharpes
    res2, _ = evaluate_trials(
        [d], TRIALS[:1], blocks, start_balance=1000.0, cost_mults=(1.0,), trial_sharpes=sh
    )
    r = next(iter(res2.values()))
    assert r.n_trials == 141 and r.dsr is not None and 0.0 <= r.dsr <= 1.0


def test_every_trial_runs_on_synthetic() -> None:
    d = synth()
    for p in TRIALS:
        run = make_trial_fn([d], p, start_balance=1000.0)("2024-02-01", "2024-03-20")
        assert all(t["initial_risk_usd"] > 0 for t in run.trades), p.name


def test_entry_is_the_open_after_the_signal_bar_closes() -> None:
    d = synth()
    p = BASE
    s = signals(d.bars, p)
    run = make_trial_fn([d], p, start_balance=1000.0)("2024-02-01", "2024-03-20")
    closes = {
        int(s.tf.open_ts[k]) + 60 * 60_000 for k in np.flatnonzero(s.side)
    }  # signal bar close = entry bar open
    assert run.trades and all(t["entry_ms"] in closes for t in run.trades)
