"""F9 runner on SYNTHETIC quotes only: fills, costs, risk rules, continuity, look-ahead, calendar clock, freeze lock."""

from __future__ import annotations

import csv
import importlib.util
import json
import math
import os
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from vektorix.backtest import costs as cm
from vektorix.backtest import f6_replay as rp
from vektorix.backtest import f9_events as f9
from vektorix.backtest import f9_runner as run
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import F6Gate, RiskGuard, RiskLimits, ny17_day

REPO = Path(__file__).parents[2]
CALENDAR = REPO / "docs/research/f9/events_2016_2026.csv"
MIN = f9.MIN
WINDOW = ("2016-10", "2019-12")
T0 = int(datetime(2019, 3, 8, 13, 30, tzinfo=UTC).timestamp() * 1000)

# ---- one trade, by hand --------------------------------------------------------------------------------------------


def one_trade(
    path: list[int], symbol: str = "EURUSD", capital: float = 100.0, view: str = "b", stop: int = 109_900,
    spread: int = 2, base: int = 110_000,
) -> tuple[rp.Log, cm.Scenario]:  # fmt: skip
    """A long entered on the first quote; one quote a minute, bid = ``base + path``; the exit is due with the last but one."""
    ts = T0 + 5 * MIN + np.arange(len(path), dtype=np.int64) * MIN
    bid = base + np.array(path, dtype=np.int64)
    sc = run.scenario(symbol)
    flags = frozenset({"TRADE_RISK", "OPEN_RISK"}) if view == "a" else frozenset[str]()
    gate = F6Gate(RiskGuard(capital, RiskLimits(flag_only=flags), day_of=ny17_day))
    rep = run.Replayer(symbol, (ts, bid, bid + spread), cm.Costs(sc), rp.Account(capital), gate)
    gate.attach([rep])
    plan = f9.Plan("NFP", 1, T0, int(ts[-2]))
    rep.step(0, f9.Signal(plan, "ENTRY", 1, 50.0, 40.0, int(ts[0]), base + spread, stop))
    gate.finish()
    return rep.log, sc


def test_time_exit_books_spread_and_slippage_to_the_cent() -> None:
    log, sc = one_trade([0, 100, 200, 300])
    (t,) = log.trades
    assert (
        sc.spread_mult == 3.0
    )  # Cent x2, S2 x1.5: a 2-point quote is traded at 6 points (bid -2, ask +2)
    assert (t.entry_px, t.exit_px, t.exit_reason) == (110_004, 110_198, "TIME_EXIT")
    slip = 10 + 3  # 1 pip + half of the widened spread, on each side
    assert (t.entry_booked, t.exit_booked) == (110_004 + slip, 110_198 - slip)
    steps = math.floor(1.0 / (104 * 0.0001) + 1e-9)  # 1 % of $100 over 104 points of $0.0001 a step
    assert t.steps == steps and not t.min_lot
    assert t.net_usd == pytest.approx((110_185 - 110_017) * steps * 0.0001)


def test_a_jump_over_the_stop_fills_at_the_next_quote() -> None:
    (t,) = one_trade([0, 50, -400, 300, 300])[0].trades
    assert t.exit_reason == "SL" and t.exit_px == 110_000 - 400 - 2 < t.stop_px


def test_wider_quotes_at_the_release_cost_more() -> None:
    calm = one_trade([0, 100, 200, 300])[0].trades[0]
    wide = one_trade([0, 100, 200, 300], spread=12)[0].trades[0]
    r = [t.net_usd / t.initial_risk_usd for t in (calm, wide)]
    assert r[1] < r[0]
    assert (
        abs(wide.entry_booked - wide.entry_px) == 10 + 18 > abs(calm.entry_booked - calm.entry_px)
    )


@pytest.mark.parametrize("stop", [109_997, 109_993])
def test_margin_must_still_be_covered_at_the_stop(stop: int) -> None:
    # 7 points of stop: the margin is above $100. 11 points: it is $99.99, below the balance but not after a $1 loss
    log, _ = one_trade([0, 1, 2, 3], stop=stop)
    assert [s[2] for s in log.skips] == ["SKIPPED_MARGIN"] and not log.trades


def test_minimum_lot_over_three_percent_is_dropped_in_view_b_only() -> None:
    # the smallest gold position loses $0.10 at a $10 stop: 3.3 % of $3
    kw = {"symbol": "XAUUSD", "capital": 3.0, "base": 1_800_000, "stop": 1_790_000, "spread": 160}
    assert one_trade([0, 1, 2, 3], view="b", **kw)[0].skips[0][2] == "SKIPPED_RISK:TRADE_RISK"  # type: ignore[arg-type]
    (t,) = one_trade([0, 1, 2, 3], view="a", **kw)[0].trades  # type: ignore[arg-type]
    assert t.min_lot


def test_short_mirrors_long() -> None:
    ts = T0 + 5 * MIN + np.arange(4, dtype=np.int64) * MIN
    bid = 110_000 - np.array([0, 100, 200, 300], dtype=np.int64)
    gate = F6Gate(RiskGuard(100.0, day_of=ny17_day))
    costs = cm.Costs(run.scenario("EURUSD"))
    rep = run.Replayer("EURUSD", (ts, bid, bid + 2), costs, rp.Account(100.0), gate)
    gate.attach([rep])
    plan = f9.Plan("NFP", 1, T0, int(ts[2]))
    rep.step(0, f9.Signal(plan, "ENTRY", -1, -50.0, 40.0, int(ts[0]), 110_000, 110_102))
    (t,) = rep.log.trades
    assert (t.side, t.entry_px, t.exit_px, t.exit_reason) == (-1, 109_998, 109_804, "TIME_EXIT")
    assert (
        t.net_usd == pytest.approx((t.entry_booked - t.exit_booked) * t.steps * 0.0001)
        and t.net_usd > 0
    )


# ---- end to end on written months ----------------------------------------------------------------------------------


def write_quotes(root: Path, follow: float, seed: int = 1, bump_after: int | None = None) -> None:
    """Quotes every 5 s from -15 to +75 min of each EURUSD tier-1 release. The price jumps at the release and then keeps
    ``follow`` x the jump over the next hour. ``bump_after``: every quote later than this moment is moved by 700 points."""
    rng = np.random.default_rng(seed)
    start, end = wf.span_ms(*WINDOW)
    months: dict[str, list[tuple[np.ndarray, np.ndarray]]] = {}
    for p in f9.plans(f9.load_events(CALENDAR), "EURUSD", (1,)):
        jump = float(rng.choice([-1, 1]) * rng.uniform(100, 400))
        noise = rng.normal(0, 3, 90 * 12)
        if not start <= p.t0 < end:
            continue
        ts = p.t0 + np.arange(-15 * MIN, 75 * MIN, 5_000, dtype=np.int64)
        after = np.clip((ts - p.t0) / f9.HOLD_MS, 0, 1)
        mid = 110_000 + np.where(ts > p.t0, jump * (1 + follow * after), 0.0) + noise
        if bump_after is not None:
            mid = mid + np.where(ts > bump_after, 700.0, 0.0)
        months.setdefault(str(np.datetime64(p.t0, "ms").astype("datetime64[M]")), []).append(
            (ts, np.rint(mid))
        )
    (root / "EURUSD").mkdir(parents=True)
    for m, parts in months.items():
        ts, order = np.unique(np.concatenate([a for a, _ in parts]), return_index=True)
        mid = np.concatenate([b for _, b in parts])[order].astype(np.int32)
        t = pa.table({"ts": pa.array(ts, pa.timestamp("ms", tz="UTC")), "bid_i": mid - 3, "ask_i": mid + 3,
                      "flags": np.zeros(len(ts), np.uint16)})  # fmt: skip
        pq.write_table(
            t.replace_schema_metadata({"vektorix.price_decimals": "5"}),
            root / "EURUSD" / f"{m}.parquet",
        )


@pytest.fixture(scope="module")
def roots(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    out = {}
    for name, follow in (("trend", 1.0), ("reversal", -2.0)):
        out[name] = tmp_path_factory.mktemp(name)
        write_quotes(out[name], follow)
    return out


@pytest.fixture(autouse=True)
def every_month_exists(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(run, "WINDOW", WINDOW)


def cfg(root: Path, capital: float = 100.0, view: str = "b") -> run.RunConfig:
    return run.RunConfig(root, CALENDAR, "EURUSD", capital, view, WINDOW)


def test_entries_and_exits_keep_the_clock_of_the_rule(roots: dict[str, Path]) -> None:
    r = run.evaluate(cfg(roots["trend"]))
    _, sig = run.prepared(roots["trend"], CALENDAR, "EURUSD", WINDOW)
    by_entry = {s.entry_ms: s for s in sig if s.status == "ENTRY"}
    assert len(r.base.trades) > 15
    for t in r.base.trades:
        p = by_entry[t["entry_ms"]].plan
        assert p.t0 + 5 * MIN <= t["entry_ms"] <= p.t0 + 6 * MIN
        assert t["entry_ms"] < t["exit_ms"] <= p.exit_by + 5_000
        assert not (p.truncated and t["exit_ms"] > p.t0 + 45 * MIN)
        assert t["swap_usd"] == 0.0


def test_money_moves_the_right_way_and_costs_hurt(roots: dict[str, Path]) -> None:
    up, down = run.evaluate(cfg(roots["trend"])), run.evaluate(cfg(roots["reversal"]))
    assert up.base.net_usd > 0 > down.base.net_usd
    nets = [up.by_cost[c].net_usd for c in (1.0, 1.25, 1.5)]
    assert nets[0] > nets[1] > nets[2]


def test_one_continuous_account_per_deposit(roots: dict[str, Path]) -> None:
    for capital in (50.0, 100.0):
        base = run.evaluate(cfg(roots["trend"], capital)).base
        balance = capital
        for t in base.trades:
            assert (
                t["initial_risk_usd"] <= 0.01 * balance + 1e-9
            )  # sized on the balance carried so far
            balance += t["net_usd"]
        assert base.daily_equity[-1][1] == pytest.approx(balance)
        assert len(base.periods) == 1 and base.equity_basis == "mtm"


def test_a_losing_run_is_cut_by_the_guard_and_fails_the_gate(roots: dict[str, Path]) -> None:
    r = run.evaluate(cfg(roots["reversal"]))
    assert r.base.max_dd >= 0.10  # deep enough for the halved risk
    first, last = r.base.trades[0], r.base.trades[-1]
    assert last["initial_risk_usd"] < 0.6 * first["initial_risk_usd"]
    gate = wf.demo_gate(wf.with_dsr(r, [0.0, 0.1, 0.2]))
    assert not gate["ok"] and not gate["checks"]["profit_factor"]


def test_dsr_needs_all_three_registered_trials(roots: dict[str, Path]) -> None:
    r = run.evaluate(cfg(roots["trend"]))
    assert (r.n_trials, r.n_sharpes) == (141, 3)
    assert wf.with_dsr(r, [0.1, 0.2]).dsr is None
    assert wf.with_dsr(r, [0.1, 0.2, 0.0]).dsr is not None


def test_no_look_ahead_future_quotes_never_change_a_decision(
    roots: dict[str, Path], tmp_path: Path
) -> None:
    _, sig = run.prepared(roots["trend"], CALENDAR, "EURUSD", WINDOW)
    entries = [s for s in sig if s.status == "ENTRY"]
    pick = entries[len(entries) // 2]
    write_quotes(tmp_path, 1.0, bump_after=pick.entry_ms)
    _, other = run.prepared(tmp_path, CALENDAR, "EURUSD", WINDOW)
    k = sig.index(pick)
    assert other[: k + 1] == sig[: k + 1]  # every decision up to and including this entry
    a, b = (run.evaluate(cfg(x)).base.trades for x in (roots["trend"], tmp_path))
    done = [t for t in a if t["exit_ms"] < pick.entry_ms]
    assert done and list(b[: len(done)]) == done  # and every trade closed before it
    changed = next(t for t in b if t["entry_ms"] == pick.entry_ms)
    assert changed["exit_px"] != next(t for t in a if t["entry_ms"] == pick.entry_ms)["exit_px"]


def test_exit_quote_after_a_closed_market_is_read_from_the_next_month(tmp_path: Path) -> None:
    (tmp_path / "EURUSD").mkdir()
    t0 = int(datetime(2019, 5, 31, 23, 30, tzinfo=UTC).timestamp() * 1000)
    later = int(datetime(2019, 6, 3, 1, tzinfo=UTC).timestamp() * 1000)
    for m, ts in (
        ("2019-05", t0 + np.arange(0, 20) * MIN),
        ("2019-06", later + np.arange(0, 9) * MIN),
    ):
        n = len(ts)
        t = pa.table({"ts": pa.array(ts.astype(np.int64), pa.timestamp("ms", tz="UTC")),
                      "bid_i": np.full(n, 9, np.int32), "ask_i": np.full(n, 12, np.int32),
                      "flags": np.zeros(n, np.uint16)})  # fmt: skip
        pq.write_table(
            t.replace_schema_metadata({"vektorix.price_decimals": "5"}),
            tmp_path / "EURUSD" / f"{m}.parquet",
        )
    plan = f9.Plan("NFP", 1, t0, t0 + f9.HOLD_MS)
    ts, _, _ = run.event_ticks(tmp_path, "EURUSD", [plan], ("2019-05", "2019-06"))
    assert ts[-1] == later and len(ts) < 20 + 2 and np.all(np.diff(ts) > 0)


# ---- the calendar clock ---------------------------------------------------------------------------------------------


def test_every_release_time_is_local_time_converted_with_dst() -> None:
    rows = list(csv.DictReader(CALENDAR.open(encoding="utf-8")))
    local = {"NFP": {"08:30"}, "CPI": {"08:30"}, "GDP_ADV": {"08:30"}, "FOMC": {"14:00"}, "ECB": {"13:45", "14:15"},
             "BOE": {"12:00", "12:02", "07:00"}}  # fmt: skip
    for r in rows:
        want = datetime.fromisoformat(f"{r['local_date']}T{r['local_time']}").replace(
            tzinfo=ZoneInfo(r["tz"])
        )
        assert datetime.fromisoformat(r["utc"]) == want
        if r["scheduled"] == "1" and r["event"] in local:
            assert r["local_time"] in local[r["event"]]
    utc = {(r["event"], r["local_date"]): r["utc"][11:16] for r in rows}
    assert (utc["NFP", "2017-11-03"], utc["NFP", "2017-12-08"]) == (
        "12:30",
        "13:30",
    )  # US summer, winter
    # weeks in which only one side of the Atlantic is on summer time
    assert (utc["FOMC", "2022-03-16"], utc["BOE", "2022-03-17"]) == ("18:00", "12:00")
    assert (utc["ECB", "2022-10-27"], utc["FOMC", "2022-11-02"]) == ("12:15", "18:00")
    assert (utc["ECB", "2022-06-09"], utc["ECB", "2022-07-21"]) == (
        "11:45",
        "12:15",
    )  # the ECB moved by 30 min


def test_known_exceptions_to_the_usual_release_times() -> None:
    rows = {
        (r["event"], r["local_date"]): r for r in csv.DictReader(CALENDAR.open(encoding="utf-8"))
    }
    got = {d: (rows["BOE", d]["local_time"], rows["BOE", d]["scheduled"]) for d in
           ("2020-01-30", "2020-05-07", "2020-06-18", "2020-08-06", "2020-09-17", "2020-11-05", "2020-12-17", "2025-05-08")}  # fmt: skip
    assert got["2020-08-06"] == got["2020-11-05"] == ("07:00", "1")
    assert got["2020-05-07"][1] == "0"  # 07:00 not confirmed by the Bank: not traded
    assert got["2025-05-08"] == ("12:02", "1")
    assert {got[d] for d in ("2020-01-30", "2020-06-18", "2020-09-17", "2020-12-17")} == {
        ("12:00", "1")
    }
    assert [d for (e, d), r in rows.items() if e == "BOE" and r["local_time"] != "12:00"] == [
        "2020-05-07", "2020-08-06", "2020-11-05", "2025-05-08"]  # fmt: skip
    # emergency decisions of 2020 are kept in the list but never traded
    assert [d for (e, d), r in rows.items() if e == "FOMC" and r["scheduled"] == "0"] == [
        "2020-03-03", "2020-03-15", "2020-03-23"]  # fmt: skip
    assert not any(
        e in ("ECB", "BOE") and d in ("2020-03-11", "2020-03-18", "2020-03-19", "2022-06-15")
        for e, d in rows
    )
    # the ECB moved from 13:45 to 14:15 with the decision of 2022-07-21
    assert {r["local_time"] for (e, d), r in rows.items() if e == "ECB" and d < "2022-07-21"} == {
        "13:45"
    }
    assert {r["local_time"] for (e, d), r in rows.items() if e == "ECB" and d >= "2022-07-21"} == {
        "14:15"
    }
    # the archive stamp of BEA was a day early; releases delayed by the shutdowns of 2018-19 and 2025-26
    assert ("GDP_ADV", "2018-10-26") in rows and ("GDP_ADV", "2018-10-25") not in rows
    for key in (("GDP_ADV", "2019-02-28"), ("GDP_ADV", "2025-12-23"), ("GDP_ADV", "2026-02-20"), ("NFP", "2025-11-20"),
                ("NFP", "2025-12-16"), ("NFP", "2026-02-11"), ("CPI", "2025-10-24"), ("CPI", "2025-12-18")):  # fmt: skip
        assert rows[key]["scheduled"] == "1"
    assert not any(e == "NFP" and d.startswith("2025-10") for e, d in rows)


def test_the_calendar_carries_times_only_no_forecast_and_no_figure() -> None:
    with CALENDAR.open(encoding="utf-8") as fh:
        header = next(csv.reader(fh))
    assert header == [
        "event",
        "local_date",
        "local_time",
        "tz",
        "utc",
        "next_comm_utc",
        "scheduled",
        "source",
    ]


# ---- the lock -------------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def script() -> ModuleType:
    s = importlib.util.spec_from_file_location("f9_run", REPO / "scripts/f9_run.py")
    assert s and s.loader
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod


@pytest.fixture
def frozen(script: ModuleType, tmp_path: Path) -> tuple[Path, Path, dict[str, Any]]:
    """A small repository with the frozen files committed, and a valid approval of that commit."""
    repo = tmp_path / "repo"
    for n in script.FROZEN:
        (repo / n).parent.mkdir(parents=True, exist_ok=True)
        (repo / n).write_bytes((REPO / n).read_bytes())
    git = [
        "git",
        "-C",
        str(repo),
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@example.com",
        "-c",
        "core.autocrlf=false",
    ]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
        subprocess.run([*git, *args], check=True, capture_output=True)
    sha = subprocess.run(
        [*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()
    files = {n: script.digest((repo / n).read_bytes()) for n in script.FROZEN}
    record = {"audit": {"decision": "APPROVED", "commit": sha}, "files": files}
    return repo, tmp_path / "FREEZE.json", record


def ask(script: ModuleType, frozen: tuple[Path, Path, dict[str, Any]], record: object) -> str:
    repo, path, _ = frozen
    path.write_text(json.dumps(record), encoding="utf-8")
    return str(script.refusal(path, repo))


def test_only_the_exact_approval_of_the_frozen_commit_opens_the_lock(
    script: ModuleType, frozen: tuple[Path, Path, dict[str, Any]]
) -> None:
    repo, path, good = frozen
    assert "not frozen" in script.refusal(path, repo)
    assert ask(script, frozen, good) == ""
    sha = good["audit"]["commit"]
    bad_audits: list[object] = [
        "", "yes", "APPROVED", "NOT approved", None, True, [], {},
        {"decision": "APPROVED"}, {"commit": sha}, {"decision": "APPROVED", "commit": sha, "note": "but fix x"},
        *({"decision": d, "commit": sha} for d in ("NOT APPROVED", "NOT approved", "approved", "Approved", " APPROVED", "yes", "", None, True)),
        *({"decision": "APPROVED", "commit": c} for c in (sha[:7], sha.upper() + "0", sha + "\n", "0" * 40, "HEAD", "", None)),
    ]  # fmt: skip
    for audit in bad_audits:
        assert ask(script, frozen, {**good, "audit": audit}), f"accepted {audit!r}"
    record: object
    for record in ([], "x", {}, {"audit": good["audit"]}, {**good, "files": {}}):
        assert ask(script, frozen, record), f"accepted {record!r}"


def test_a_changed_file_closes_the_lock(
    script: ModuleType, frozen: tuple[Path, Path, dict[str, Any]]
) -> None:
    repo, _, good = frozen
    name = "vektorix/backtest/f9_runner.py"
    original = (repo / name).read_bytes()
    (repo / name).write_bytes(original.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert ask(script, frozen, good) == ""  # line ends alone are not a change
    (repo / name).write_bytes(original + b"# edited\n")
    assert "differs from the approved commit" in ask(script, frozen, good)
    # a new hash in the record does not help: the approved commit has the old file
    files = {**good["files"], name: script.digest(original + b"# edited\n")}
    assert "differs from the approved commit" in ask(script, frozen, {**good, "files": files})


def test_every_research_module_the_run_loads_is_frozen(script: ModuleType) -> None:
    code = "import runpy,sys;runpy.run_path('scripts/f9_run.py');print(*(m for m in sys.modules if m.startswith('vektorix.backtest.')))"
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    out = subprocess.run(
        [sys.executable, "-c", code], cwd=REPO, env=env, check=True, capture_output=True, text=True
    )
    package_init = {
        "clock",
        "data",
        "engine",
        "ict_adapter",
        "runner",
        "strategy",
    }  # loaded by vektorix.backtest itself, unused here
    loaded = {m.rsplit(".", 1)[1] for m in out.stdout.split()} - package_init
    assert {f"vektorix/backtest/{m}.py" for m in loaded} <= set(script.FROZEN)


def test_trials_are_the_three_registered_ones() -> None:
    reg = json.loads(
        (REPO / "docs/research/f9/TRIAL_REGISTRY_v4_F9.json").read_text(encoding="utf-8")
    )
    ids = {
        t["id"]: (t["instrument"], t["tiers"], t["entry_delay_min"], t["k"]) for t in reg["trials"]
    }
    assert ids == {i: (s, list(run.TIERS), run.T_MIN, run.K) for i, s in run.TRIALS.items()}
    assert reg["n_sharpes"] == run.N_SHARPES and reg["dsr_n"] == run.N_TRIALS


def test_costs_scale_together() -> None:
    a, b = run.scenario("EURUSD"), run.scenario("EURUSD", 1.25)
    assert (b.spread_mult, b.slip_spread_mult) == (1.25 * a.spread_mult, 1.25 * a.slip_spread_mult)
    assert b.slip_points == 12 and replace(a, name="") != replace(b, name="")
    assert run.scenario("XAUUSD").slip_spread_mult == 1.5
