"""GM family: synthetic tests only."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from vektorix.backtest import gm_runner as run
from vektorix.backtest import tg_runner as tg
from vektorix.backtest import tg_signals as sig

REPO = Path(__file__).resolve().parents[2]
T0 = 1_577_923_200_000  # 2020-01-02 00:00 UTC, a Thursday
MIN = sig.MIN_MS


def market(n: int = 20_000, spread: float = 0.001) -> SimpleNamespace:
    rng = np.random.default_rng(3)
    swell = np.repeat(rng.choice([0.3, 1.0, 3.0], n // 500 + 1), 500)[:n]
    c = 1500 + np.cumsum(rng.normal(0, 0.3, n) * swell)
    o = np.r_[c[0], c[:-1]]
    b = SimpleNamespace(t=T0 + np.arange(n) * MIN, o=o, c=c, spr=np.full(n, spread), v=np.ones(n))
    b.h = np.maximum(o, c) + np.abs(rng.normal(0, 0.1, n)) * swell
    b.l = np.minimum(o, c) - np.abs(rng.normal(0, 0.1, n)) * swell
    b.end = b.t + MIN
    return b


def head(b: SimpleNamespace, n: int) -> SimpleNamespace:
    return SimpleNamespace(**{k: v[:n] for k, v in vars(b).items()})


def test_six_trials_and_the_heavy_cost() -> None:
    assert len(run.TRIALS) == run.N_SHARPES == 6 and run.N_TRIALS == 186 + 6
    assert pytest.approx(9.6) == run.HEAVY


@pytest.mark.parametrize("name", run.RULES)
def test_cutting_the_data_keeps_earlier_plans(name: str) -> None:
    m1 = market()
    full = run.plans(name, 1.0, m1)
    assert full
    for n in (5_000, 11_111, 19_000):
        now = int(m1.end[n - 1])
        assert run.plans(name, 1.0, head(m1, n)) == [p for p in full if p.t <= now]


def test_directions() -> None:
    n = 300
    c = np.r_[np.full(n - 1, 100.0), 110.0]
    b = SimpleNamespace(o=c, h=c, l=c, c=c)
    assert [int(run.sides(k, b)[-1]) for k in run.RULES] == [1, -1, 1]


def test_cost_filter_entry_hours_and_exit() -> None:
    m1 = market()
    assert not run.plans("momentum", 1.0, market(spread=10.0))
    plans = run.plans("momentum", 2.0, m1)
    atr = sig.atr(m1, 14)
    for p in plans:
        i = int(np.searchsorted(m1.end, p.t))
        assert run.HEAVY * m1.spr[i] <= 0.10 * 5 * atr[i]
        assert p.stop_dist == pytest.approx(5 * atr[i] / 0.001) and p.tp_r == 2.0
        assert (p.t % run.DAY_MS) // MIN < 20 * 60 + 45
        assert p.exit_ms == p.t // run.DAY_MS * run.DAY_MS + (20 * 60 + 45) * MIN
        assert (p.t // run.DAY_MS + 3) % 7 < 5


def _script() -> object:
    spec = importlib.util.spec_from_file_location("gm_run", REPO / "scripts/gm_run.py")
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_run_is_locked_and_the_registry_matches() -> None:
    m = _script()
    assert m.lock().refusal(m.DOCS / "FREEZE.json", {}, REPO)
    registered = json.loads((m.DOCS / "TRIAL_REGISTRY_v4_GM.json").read_text(encoding="utf-8"))
    assert registered == json.loads(json.dumps(m.registry()))
    assert all((REPO / f).is_file() for f in m.FROZEN)


def test_report_stage_runs_to_the_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``main`` from finished runs to ``report.json``; only the lock and the tick replay are replaced."""
    m = _script()
    ts = T0 + np.arange(6, dtype=np.int64) * MIN
    bid = np.array([1_500_000, 1_500_000, 1_497_000, 1_500_000, 1_503_000, 1_503_000], dtype=np.int64)
    c = tg.Chunk(ts, bid, bid + 100, None)
    plans = [sig.Plan(T0, 1, stop_dist=1000), sig.Plan(T0 + 3 * MIN, 1, stop_dist=1000, tp_r=1.0)]

    def fake(cfg: object, log: object) -> dict[tuple[str, float, float, str], object]:
        out = {}
        for t in run.TRIALS:
            for cap in run.CAPITALS:
                for view, mults in (("full", run.MULTS), ("recent", (1.0,))):
                    for mult in mults:
                        a = tg.Account("XAUUSD", cap, m.run.tg.cost_model.ZERO, (c.ts, c.bid, c.ask))
                        r = tg.PlanRun(a, plans)
                        r.month(c, T0, T0 + 10**9)
                        out[t, cap, mult, view] = a.result()
        return out

    monkeypatch.setattr(m, "lock", lambda: SimpleNamespace(digest=lambda b: "", refusal=lambda *a: None))
    monkeypatch.setattr(m.run, "run_all", fake)
    (tmp_path / "INGESTION_MANIFEST.v4.json").write_text("{}")
    f = str(tmp_path / "INGESTION_MANIFEST.v4.json")
    args = ["--curated", str(tmp_path), "--catalog", f, "--rates", f, "--w1-m-file", f, "--out-dir", str(tmp_path / "out")]
    assert m.main(args) == 0
    report = json.loads((tmp_path / "out/report.json").read_text(encoding="utf-8"))
    one = report["runs"]["50-b"]["trials"]["GM-ema-2R"]
    assert one["journal_rows"] == 2 and one["recent"]["trades"] == 2
