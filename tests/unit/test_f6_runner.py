"""F6 runner end to end on synthetic ticks (parquet written to a temp folder): data -> bars -> plans -> replay -> walk-forward.

No market data, no performance claim: the test checks that the pieces connect, are deterministic and obey the risk rules.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

pytest.importorskip("vektorix.backtest.risk_guard")  # shared risk module (PR #9)

from vektorix.backtest import f6_replay as rp
from vektorix.backtest import f6_runner as run
from vektorix.backtest import risk_guard as rg
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.f1_reference import Spec

FIRST, LAST = "2016-10", "2018-06"


def months(a: str, b: str) -> list[str]:
    out, y, m = [], int(a[:4]), int(a[5:])
    while f"{y:04d}-{m:02d}" <= b:
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def write_synth(root: Path, symbol: str, seed: int) -> None:
    rng = np.random.default_rng(seed)
    (root / symbol).mkdir(parents=True)
    mid = 110_000.0
    for m in months(FIRST, LAST):
        y, mo = int(m[:4]), int(m[5:])
        t0 = int(datetime(y, mo, 1, tzinfo=UTC).timestamp() * 1000)
        t1 = int(datetime(y + (mo == 12), mo % 12 + 1, 1, tzinfo=UTC).timestamp() * 1000)
        ts = np.arange(t0, t1, 60_000, dtype=np.int64)
        ny = pd.to_datetime(ts, unit="ms", utc=True).tz_convert("America/New_York")
        srv_wd = (
            ny + pd.Timedelta(hours=7)
        ).day_of_week  # NY-close server clock: Monday 00:00 = Sunday 17:00 NY
        open_ = np.asarray(srv_wd <= 4)  # the FX week is exactly the five server days
        ts = ts[open_]
        day = ts // 86_400_000
        vol = 3.0 + 9.0 * (np.sin(day / 5.0) ** 2) * (
            0.6 + 0.4 * np.sin(ts / 3.6e6 / 6)
        )  # slow volatility regimes, points per minute
        mid_path = mid + np.cumsum(rng.normal(0, 1, len(ts)) * vol)
        mid = float(mid_path[-1])
        bid = np.rint(mid_path - 5).astype(np.int32)
        ask = bid + 10
        t = pa.table(
            {
                "ts": pa.array(ts, pa.timestamp("ms", tz="UTC")),
                "bid_i": bid,
                "ask_i": ask,
                "flags": np.zeros(len(ts), np.uint16),
            }
        )
        t = t.replace_schema_metadata({"vektorix.price_decimals": "5"})
        pq.write_table(t, root / symbol / f"{m}.parquet")


@pytest.fixture(scope="module")
def root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    r = tmp_path_factory.mktemp("curated")
    write_synth(r, "EURUSD", 7)
    return r


def cfg(
    root: Path, variant: str = "tp1R", view: str = "b", capital: float = 10_000.0
) -> run.RunConfig:
    return run.RunConfig(
        root=root,
        symbol="EURUSD",
        variant=variant,
        capital=capital,
        view=view,
        swap="SWAP0",
        window=(FIRST, LAST),
    )


BLOCKS = [
    wf.Block("2018-01..2018-03", "2018-01", "2018-03"),
    wf.Block("2018-04..2018-06", "2018-04", "2018-06"),
]
ALLOWED = (FIRST, LAST)


def test_data_to_walk_forward_end_to_end_and_deterministic(root: Path) -> None:
    bars, plans = run.signals_for(root, "EURUSD", FIRST, LAST)
    assert (
        len(bars) > 2500 and len(plans) >= 10
    )  # the synthetic regimes do produce compression episodes and breakouts
    a = run.evaluate(cfg(root), BLOCKS, ALLOWED, 2)
    b = run.evaluate(cfg(root), BLOCKS, ALLOWED, 2)
    assert a.base.trades and len(a.base.trades) > 3
    assert a.base.equity_basis == "mtm" and set(a.by_cost) == {1.0, 1.25, 1.5}
    assert [t["entry_ms"] for t in a.base.trades] == [t["entry_ms"] for t in b.base.trades]
    assert a.base.net_usd == b.base.net_usd
    start = wf.span_ms("2018-01", "2018-03")[0]
    assert all(
        t["entry_ms"] >= start for t in a.base.trades
    )  # no entry before the first block: warm-up data only feeds the signals
    assert all(t["exit_reason"] in {"SL", "TP", "TIME_EXIT", "END_OF_FOLD"} for t in a.base.trades)


def test_higher_costs_never_improve_the_result(root: Path) -> None:
    r = run.evaluate(cfg(root, "time"), BLOCKS, ALLOWED, 2)
    assert r.by_cost[1.0].net_usd >= r.by_cost[1.25].net_usd >= r.by_cost[1.5].net_usd


def test_view_a_flags_what_view_b_rejects(root: Path) -> None:
    small_a = run.evaluate(cfg(root, "time", "a", 50.0), BLOCKS, ALLOWED, 2)
    small_b = run.evaluate(cfg(root, "time", "b", 50.0), BLOCKS, ALLOWED, 2)
    assert len(small_a.base.trades) >= len(small_b.base.trades)
    assert (
        len(small_a.base.trades) > len(small_b.base.trades) or len(small_a.base.trades) == 0
    )  # H4 stops do not fit $50


def test_finalize_fills_dsr_for_every_trial_with_a_pool(root: Path) -> None:
    res = {v: run.evaluate(cfg(root, v), BLOCKS, ALLOWED, 2) for v in ("tp1R", "time")}
    out, sharpes = run.finalize(res)
    assert set(sharpes) == {"tp1R", "time"} and all(
        r.dsr is not None and 0.0 <= r.dsr <= 1.0 for r in out.values()
    )
    g = wf.demo_gate(out["tp1R"])
    assert g["ok"] is False and set(g["checks"]) >= {
        "profit_factor",
        "trades",
        "dsr",
    }  # two short blocks can never pass 100 trades


def test_window_outside_the_allowed_range_is_refused(root: Path) -> None:
    with pytest.raises(PermissionError):
        run.evaluate(cfg(root), [wf.Block("x", "2016-01", "2016-03")], ALLOWED, 2)


def test_risk_scale_halves_the_size_after_ten_percent_drawdown(root: Path) -> None:
    from vektorix.backtest.f6_signals import H4_MS, Plan

    t0 = int(datetime(2017, 1, 2, tzinfo=UTC).timestamp() * 1000)
    ts = t0 + np.arange(3 * 24 * 60, dtype=np.int64) * 60_000
    bid = np.full(len(ts), 100_000, dtype=np.int64)
    ask = bid + 10
    bars = np.array([t0 + k * H4_MS for k in range(20)], dtype=np.int64)
    plan = Plan(1, 2, 1, 100_100, 99_900, 99_850)

    def size(drawdown: bool) -> int:
        guard = rg.RiskGuard(1_000.0, day_of=rg.ny17_day)
        if drawdown:
            guard.mark(t0 - 3 * 86_400_000, 1_000.0)
            guard.mark(
                t0 - 2 * 86_400_000, 880.0
            )  # 12 % below the peak, on an earlier day (no daily-loss block)
        spec = Spec(digits=5, contract_size=100_000, s_med=7, start_balance=1_000.0)
        gate = rg.F6Gate(guard)
        rep = rp.Replayer(
            "EURUSD", ts, bid, ask, bars, spec, "time", risk=gate, account=rp.Account(1_000.0)
        )
        gate.attach([rep])
        rep.step(plan)
        gate.finish()
        assert len(rep.log.trades) == 1, rep.log.skips
        return rep.log.trades[0].steps

    assert size(False) == 6 and size(True) == 3  # halved risk, the trade is still taken


def test_parallel_run_equals_sequential_run(root: Path, tmp_path: Path) -> None:
    import dataclasses

    units = [
        run.Unit(f"{v}-{c:g}-{m}", cfg(root, v, "b", c), tuple(BLOCKS), ALLOWED, m, "2018-01", 2)
        for v in ("tp1R", "time")
        for c in (50.0, 10_000.0)
        for m in ("continuous", "blocks")
    ]
    seq = run.run_units(units, workers=1)
    par = run.run_units(
        units, workers=2, cache=tmp_path / "c"
    )  # two spawned processes, signals read from the shared cache
    assert any(f.suffix == ".npz" for f in (tmp_path / "c").iterdir())
    assert [dataclasses.asdict(r) for r in seq] == [dataclasses.asdict(r) for r in par]
    assert any(r.base.trades for r in seq)


def test_signal_cache_gives_identical_plans(root: Path, tmp_path: Path) -> None:
    run.set_cache(None)
    a = run.signals_for(root, "EURUSD", FIRST, LAST)
    run.set_cache(tmp_path / "s")
    b = run.signals_for(root, "EURUSD", FIRST, LAST)  # computed and written
    run.set_cache(tmp_path / "s")
    c = run.signals_for(root, "EURUSD", FIRST, LAST)  # read back
    run.set_cache(None)
    assert a[1] == b[1] == c[1] and np.array_equal(a[0], c[0]) and len(a[1]) > 0


def test_run_script_refuses_an_unknown_trial() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "f6_run_script", Path(__file__).parents[2] / "scripts" / "f6_run.py"
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    args = [
        "--curated",
        "x",
        "--catalog",
        "x",
        "--rates",
        "x",
        "--w1-m-file",
        "x",
        "--out",
        "x",
        "--trials",
        "F6-NOPE-time",
    ]
    assert mod.main(args) == 2


def test_continuous_run_is_one_account_and_independent_of_the_chunk_size(root: Path) -> None:
    c = cfg(root, "time", "b", 10_000.0)
    one = run.make_continuous(c, 1.0, chunk_months=12)("2018-01", "2018-06")  # a single chunk
    many = run.make_continuous(c, 1.0, chunk_months=2)(
        "2018-01", "2018-06"
    )  # three chunks with carried state
    assert [(t.entry_ms, t.exit_ms, t.net_usd, t.exit_reason) for t in one.trades] == [
        (t.entry_ms, t.exit_ms, t.net_usd, t.exit_reason) for t in many.trades
    ]
    assert len(one.trades) > 3 and one.max_dd == many.max_dd and one.halted == many.halted
    blk = [wf.Block("c", "2018-01", "2018-06")]
    ra, rb = (
        wf.evaluate_blocks(
            lambda m, k=k: run.make_continuous(c, m, k),
            blk,
            start_balance=10_000.0,
            n_trials=141,
            n_sharpes=2,
            allowed=ALLOWED,
            day_of=rg.ny17_day,
        )
        for k in (12, 2)
    )
    assert (
        ra.base.daily_returns == rb.base.daily_returns and ra.base.max_dd == rb.base.max_dd
    )  # same account whatever the chunking
    nets = [t.net_usd for t in one.trades]
    assert one.daily_equity[-1][1] == pytest.approx(
        10_000.0 + sum(nets), rel=1e-9
    )  # equity at the end = start + all results
    r = run.evaluate_continuous(c, "2018-01", "2018-06", ALLOWED, 2)
    assert len(r.base.periods) == 1 and r.base.net_usd == pytest.approx(sum(nets))
    blocks_run = run.evaluate(
        c, BLOCKS, ALLOWED
    )  # diagnostics: a fresh account per block, a different (never decisive) series
    assert len(blocks_run.base.periods) == 2


def test_chunks_cover_the_period_exactly() -> None:
    assert run._chunks("2018-01", "2018-06", 2) == [
        ("2018-01", "2018-02"),
        ("2018-03", "2018-04"),
        ("2018-05", "2018-06"),
    ]
    assert run._chunks("2018-01", "2018-05", 2)[-1] == ("2018-05", "2018-05")


def test_report_table_and_journal(root: Path, tmp_path: Path) -> None:
    from vektorix.backtest import f6_report as rep

    r = run.evaluate_continuous(cfg(root, "time", "a", 10_000.0), "2018-01", "2018-06", ALLOWED, 2)
    tb = rep.table(r, 10_000.0, 100_000.0, 5)
    assert tb["trades"] == len(r.base.trades) > 3 and tb["net_profit_usd"] == pytest.approx(
        sum(t["net_usd"] for t in r.base.trades)
    )
    assert tb["net_profit_pct"] == pytest.approx(tb["net_profit_usd"] / 100.0)
    assert (
        0.0 <= tb["win_rate_pct"] <= 100.0
        and tb["max_dd_mtm_pct"] >= 0.0
        and tb["slippage_usd"] > 0.0
    )
    assert (
        tb["avg_duration_h"] > 0 and tb["min_lot_trades_pct"] == 0.0
    )  # $10 000: sizing is never forced up
    n = rep.write_journal(tmp_path / "j.jsonl", r)
    assert n == tb["trades"] and len((tmp_path / "j.jsonl").read_text().splitlines()) == n
