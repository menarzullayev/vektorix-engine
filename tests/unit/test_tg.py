"""TG channel family: synthetic tests only."""

from __future__ import annotations

import importlib.util
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from vektorix.backtest import costs as cost_model
from vektorix.backtest import tg_runner as run
from vektorix.backtest import tg_signals as sig

REPO = Path(__file__).resolve().parents[2]
T0 = 1_577_923_200_000  # 2020-01-02 00:00 UTC
MIN = sig.MIN_MS


def walk(n: int = 120_000, seed: int = 7) -> SimpleNamespace:
    """M1 bars of a random walk with trends."""
    rng = np.random.default_rng(seed)
    drift = np.repeat(rng.normal(0, 2e-5, n // 1000 + 1), 1000)[:n]
    c = 1.2 + np.cumsum(drift + rng.normal(0, 8e-5, n))
    o = np.r_[c[0], c[:-1]]
    b = SimpleNamespace(t=T0 + np.arange(n) * MIN, o=o, c=c, spr=np.full(n, 5e-5), v=rng.integers(1, 200, n).astype(float))
    b.h = np.maximum(o, c) + np.abs(rng.normal(0, 4e-5, n))
    b.l = np.minimum(o, c) - np.abs(rng.normal(0, 4e-5, n))
    b.end = b.t + MIN
    return b


def head(b: SimpleNamespace, n: int) -> SimpleNamespace:
    return SimpleNamespace(**{k: v[:n] for k, v in vars(b).items()})


def test_45_trials() -> None:
    assert len(sig.TRIALS) == run.N_SHARPES == 45 and run.N_TRIALS == 141 + 45


def market(symbol: str, n: int = 100_000) -> SimpleNamespace:
    """``walk`` with changing volatility, at the price scale of the instrument."""
    rng = np.random.default_rng(11)
    b = walk(n)
    swell = np.repeat(rng.choice([1.0, 3.0, 6.0], n // 700 + 1), 700)[:n]
    c = 1.2 + np.cumsum(np.diff(b.c, prepend=b.c[0]) * swell)
    o = np.r_[c[0], c[:-1]]
    k = sig.SYMS[symbol].pip / 1e-4
    b.o, b.c = o * k, c * k
    b.h = (np.maximum(o, c) + np.abs(rng.normal(0, 4e-5, n)) * swell) * k
    b.l = (np.minimum(o, c) - np.abs(rng.normal(0, 4e-5, n)) * swell) * k
    b.spr = b.spr * k
    return b


def known(plans: list[sig.Plan], now: int) -> list[sig.Plan]:
    """What the plans say with the data up to ``now``: later signal exits and expiries are not known yet."""
    return [
        sig.replace(p, exit_ms=p.exit_ms if p.exit_ms <= now else sig.NEVER, expires=min(p.expires, now))
        for p in plans
        # a limit plan is dated by the minute that fills it, known when that minute closes
        if p.t + (MIN if p.limit is not None else 0) <= now
    ]


@pytest.mark.parametrize("trial", [t for t, (n, _) in sig.TRIALS.items() if n != "turtle20"])
def test_cutting_the_data_at_any_bar_keeps_earlier_signals(trial: str) -> None:
    name, symbol = sig.TRIALS[trial]
    m1 = market(symbol)
    full = sig.plans(name, symbol, m1, 1.6)
    assert full, "vacuous: the synthetic market gives this trial no signal"
    step = sig.STRATEGIES[name][0] * MIN
    at = [p.t + (MIN if p.limit is not None else 0) for p in full]
    cuts = {*at[:: max(len(at) // 20, 1)], *((T0 // step + k) * step for k in range(1, len(m1.t) * MIN // step, max(len(m1.t) * MIN // step // 10, 1)))}
    for now in sorted(cuts):
        part = head(m1, int(np.searchsorted(m1.end, now, "right")))
        if len(part.t) > 500:
            assert known(sig.plans(name, symbol, part, 1.6), now) == known(full, now), now


@pytest.mark.parametrize("symbol", sig.ALL)
def test_turtle_levels_use_earlier_days_only(symbol: str) -> None:
    m1 = market(symbol, 200_000)
    full = run.turtle_days(m1, symbol, warmup=60)
    for n in (150_000, 175_432, 199_000):
        part = run.turtle_days(head(m1, n), symbol, warmup=60)
        assert part and part == full[: len(part)]


def quotes(mid: list[int], spread: int = 10) -> run.Chunk:
    ts = T0 + np.arange(len(mid), dtype=np.int64) * MIN
    bid = np.array(mid, dtype=np.int64)
    return run.Chunk(ts, bid, bid + spread, None)


def account(c: run.Chunk, capital: float = 100.0) -> run.Account:
    return run.Account("EURUSD", capital, cost_model.ZERO, (c.ts, c.bid, c.ask))


def play(c: run.Chunk, plans: list[sig.Plan], cuts: tuple[int, ...] = ()) -> run.Account:
    a = account(c)
    r = run.PlanRun(a, plans)
    edges = [0, *cuts, len(c.ts)]
    for i, j in zip(edges, edges[1:], strict=False):
        part = run.Chunk(c.ts[i:j], c.bid[i:j], c.ask[i:j], None)
        r.month(part, int(c.ts[i]), int(c.ts[j - 1]) + 1)
    r.finish(part)
    return a


def test_stop_target_and_signal_exit() -> None:
    c = quotes([110_000, 110_000, 110_300, 110_700, 110_000, 109_400, 109_000, 110_000, 110_000, 110_000])
    plans = [
        sig.Plan(T0, 1, stop_dist=500, tp_r=1.0),  # fill 110010, target 110510
        sig.Plan(T0 + 4 * MIN, 1, stop_dist=500, tp_dist=900),  # fill 110010, stop 109510: gap fill at the bid of that tick
        sig.Plan(T0 + 7 * MIN, -1, stop_dist=500, exit_ms=T0 + 9 * MIN),
    ]
    a = play(c, plans)
    assert [(t.exit_reason, t.exit_px) for t in a.trades] == [("TP", 110_510), ("SL", 109_400), ("SIGNAL", 110_010)]
    step = 1_000 * 0.01 / 1e5
    assert a.trades[0].steps == int(0.01 * 100 / (500 * step))
    assert a.guard.balance == pytest.approx(100 + sum(t.net_usd for t in a.trades))


@pytest.mark.parametrize("cuts", [(2,), (3, 5, 8)])
def test_month_boundary_changes_nothing(cuts: tuple[int, ...]) -> None:
    c = quotes([110_000, 110_000, 110_100, 110_050, 109_900, 110_000, 110_200, 110_600, 110_600, 110_600, 110_600])
    plans = [sig.Plan(T0, 1, stop_dist=500, tp_r=1.0), sig.Plan(T0 + 9 * MIN, -1, stop_dist=300)]
    assert play(c, plans, cuts).trades == play(c, plans).trades


def test_signal_without_a_tick_in_its_month_waits_for_the_next() -> None:
    c = quotes([110_000] * 6)
    c.ts[3:] += 10 * MIN  # nothing between the signal and the next chunk's first tick
    a = play(c, [sig.Plan(T0 + 4 * MIN, 1, stop_dist=500)], cuts=(3,))
    assert [t.entry_ms for t in a.trades] == [int(c.ts[3])]


def test_skips_while_open_and_reverses_on_signal() -> None:
    c = quotes([110_000] * 10)
    plans = sig.reversing([sig.Plan(T0, 1, stop_dist=500), sig.Plan(T0 + 2 * MIN, 1, stop_dist=500), sig.Plan(T0 + 4 * MIN, -1, stop_dist=500)])
    a = play(c, [plans[0], plans[1], plans[2]])
    assert [(t.side, t.exit_reason) for t in a.trades] == [(1, "SIGNAL"), (-1, "END_OF_TEST")]
    assert [s[2] for s in a.skips] == ["SKIPPED_OPEN_POSITION"]


def test_limit_order() -> None:
    c = quotes([110_300, 110_300, 110_100, 109_980, 110_400])
    plan = sig.Plan(T0, 1, limit=110_000, stop_level=109_500, tp_r=1.0, expires=T0 + 5 * MIN)
    a = play(c, [plan])
    assert (a.trades[0].entry_px, a.trades[0].entry_ms) == (110_000, T0 + 3 * MIN)
    b = play(c, [sig.replace(plan, expires=T0 + 2 * MIN)])
    assert not b.trades and b.skips[0][2] == "LIMIT_NOT_REACHED"


def test_three_percent_cap_refuses_the_forced_minimum_lot() -> None:
    c = quotes([110_000] * 4)
    a = play(c, [sig.Plan(T0, 1, stop_dist=50_000)])  # $5 at the minimum lot on $100
    assert not a.trades and a.skips[0][2] == "SKIPPED_RISK:TRADE_RISK"


def test_turtle_adds_units_and_exits_on_the_channel() -> None:
    mid = [110_000, 110_101, 110_200, 110_300, 110_400, 110_500, 109_000, 109_000]
    c = quotes(mid)
    day = run.Day(0, T0, {10: 110_100, 20: 110_100, 55: 111_000}, {10: 109_100, 20: 108_000, 55: 108_000}, 200)
    a = account(c, 10_000.0)
    r = run.TurtleRun(a, [day])
    r.month(c, T0, T0 + 10**9)
    assert [(t.side, t.exit_reason) for t in a.trades] == [(1, "SL")] * 4
    assert {t.exit_px for t in a.trades} == {109_000}
    assert r.ghost is None and not r.units


def test_run_is_locked() -> None:
    spec = importlib.util.spec_from_file_location("tg_run", REPO / "scripts/tg_run.py")
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert m.lock().refusal(m.DOCS / "FREEZE.json", {}, REPO)
    registered = json.loads((m.DOCS / "TRIAL_REGISTRY_v4_TG.json").read_text(encoding="utf-8"))
    assert registered == json.loads(json.dumps(m.registry()))


def test_report_stage_runs_to_the_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``main`` from finished runs to ``report.json``; only the lock and the tick replay are replaced."""
    spec = importlib.util.spec_from_file_location("tg_run", REPO / "scripts/tg_run.py")
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    c = quotes([110_000, 110_000, 109_000, 110_000, 110_700, 110_700])
    plans = [sig.Plan(T0, 1, stop_dist=500), sig.Plan(T0 + 3 * MIN, 1, stop_dist=500, tp_r=1.0)]

    def fake(a: object, symbol: str) -> dict[tuple[str, float], object]:
        out = {}
        for cap in run.CAPITALS:
            done = {}
            for mult in run.MULTS:
                acc = account(c, cap)
                r = run.PlanRun(acc, plans)
                r.month(c, T0, T0 + 10**9)
                done[mult] = acc.result()
            res = run.evaluate(done, cap)
            out.update({(t, cap): res for t, (_, s) in sig.TRIALS.items() if s == symbol})
        return out

    monkeypatch.setattr(m, "lock", lambda: SimpleNamespace(digest=lambda b: "", refusal=lambda *a: None))
    monkeypatch.setattr(m, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(m, "one_symbol", fake)
    (tmp_path / "INGESTION_MANIFEST.v4.json").write_text("{}")
    f = str(tmp_path / "INGESTION_MANIFEST.v4.json")
    args = ["--curated", str(tmp_path), "--catalog", f, "--rates", f, "--w1-m-file", f, "--out-dir", str(tmp_path / "out")]
    assert m.main(args) == 0
    report = json.loads((tmp_path / "out/report.json").read_text(encoding="utf-8"))
    for key, cap in (("50-b", 50.0), ("100-b", 100.0)):
        trials = report["runs"][key]["trials"]
        assert set(trials) == set(sig.TRIALS)
        one = trials["TG-nr-XAUUSD"]
        assert one["resting_stop"] is False and one["worst_trade_usd"] < 0 and one["journal_rows"]
        assert one["worst_trade_pct_of_deposit"] == pytest.approx(100 * one["worst_trade_usd"] / cap)
