"""F10 plans, replay, account rules and the run lock on synthetic ticks only. No market data, no performance claim."""

from __future__ import annotations

import ast
import importlib.util
import json
import subprocess
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f6_replay as rp
from vektorix.backtest import f6_runner as f6
from vektorix.backtest import f10_runner as run
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.risk_guard import F6Gate, RiskGuard, ny17_day

MIN = 60_000
MONDAY = date(2020, 1, 13)
E0, X0 = run.ny_ms(MONDAY, 3), run.ny_ms(MONDAY + timedelta(days=4), 16)

_s = importlib.util.spec_from_file_location("f10_run", Path(__file__).resolve().parents[2] / "scripts/f10_run.py")
assert _s and _s.loader
cli = importlib.util.module_from_spec(_s)
_s.loader.exec_module(cli)


def bars(close: dict[date, float], width: float = 1000.0) -> pd.DataFrame:
    c = pd.Series({(d - run.EPOCH).days: v for d, v in close.items()})
    return pd.DataFrame({"high": c + width / 2, "low": c - width / 2, "close": c})


def weekdays(a: date, n: int) -> list[date]:
    return [d for d in (a + timedelta(days=i) for i in range(n)) if d.weekday() < 5]


def inputs() -> tuple[dict[date, float], pd.DataFrame, list[pd.DataFrame]]:
    days = weekdays(date(2019, 11, 4), 90)
    y = {d: 0.5 + 0.01 * ((d.toordinal() // 7) % 3) for d in days}
    gold = bars(dict.fromkeys(days, 1500000.0))
    fx = [bars({d: 100_000.0 + 10 * i for i, d in enumerate(days)}) for _ in range(2)]
    return y, gold, fx


def test_side_is_against_the_yield_and_dollar_filter_compares_the_same_weeks() -> None:
    ps = run.plans(*inputs())
    assert len(ps) > 5
    y = inputs()[0]
    for p in ps:
        m = run.EPOCH + timedelta(days=p.day)
        assert m.weekday() == 0 and p.entry_ms == run.ny_ms(m, 3) and p.exit_ms == run.ny_ms(m + timedelta(days=4), 16)
        change = y[m - timedelta(days=3)] - y[m - timedelta(days=10)]
        assert p.side == (-1 if change > 0 else 1)
        assert p.usd_agrees == (change < 0)  # EURUSD and GBPUSD rise all the time: the dollar falls
        assert p.atr == 1000.0


def test_plan_ignores_everything_from_the_entry_day_on() -> None:
    y, gold, fx = inputs()
    ps = run.plans(y, gold, fx)
    p = ps[3]
    cut = run.EPOCH + timedelta(days=p.day)
    y2 = {d: (v if d < cut else 9.0 + d.day) for d, v in y.items()}
    gold2, fx2 = gold.copy(), [b.copy() for b in fx]
    for b in (gold2, *fx2):
        b.loc[p.day :] *= 3.0
    q = run.plans(y2, gold2, fx2)
    assert q[:4] == ps[:4] and q != ps


def test_unchanged_or_missing_week_gives_no_plan() -> None:
    y, gold, fx = inputs()
    flat = dict.fromkeys(y, 0.5)
    assert run.plans(flat, gold, fx) == []
    gone = {d: v for d, v in y.items() if d.isocalendar()[1] != 51}
    days = {p.day for p in run.plans(gone, gold, fx)}
    assert not days & {(date(2019, 12, 23) - run.EPOCH).days, (date(2019, 12, 30) - run.EPOCH).days}


def quotes(path: dict[int, int], spread: int = 100) -> run.Quotes:
    """Minute ticks from the entry minute to a day after the exit; ``path``: minute -> bid from then on."""
    ts = np.arange(E0 - 60 * MIN, X0 + 1440 * MIN, MIN, dtype=np.int64)
    bid = np.full(len(ts), 1_500_000, dtype=np.int64)
    for k, v in sorted(path.items()):
        bid[ts >= E0 + k * MIN] = v
    return ts, bid, bid + spread


def replay(q: run.Quotes, side: int = 1, atr: float = 10_000.0, k: float = 1.0, capital: float = 100.0, end: int = X0 + 10**9,
           spec: run.Spec = run.SPEC, costs: cost_model.Costs = cost_model.ZERO) -> tuple[rp.Log, RiskGuard]:  # fmt: skip
    guard = RiskGuard(capital, day_of=ny17_day)
    gate = F6Gate(guard)
    r = run.Replayer(k, spec, rp.Account(capital), gate)
    r.load(q, costs, end)
    r.step(run.Plan((MONDAY - run.EPOCH).days, E0, X0, side, True, atr))
    gate.finish()
    return r.log, guard


@pytest.mark.parametrize("side", [1, -1])
def test_time_exit_and_usd_result(side: int) -> None:
    log, guard = replay(quotes({100: 1_505_000}), side)
    (t,) = log.trades
    fill, out = (1_500_100, 1_505_000) if side > 0 else (1_500_000, 1_505_100)
    assert (t.entry_ms, t.exit_ms, t.exit_reason) == (E0, X0, "TIME_EXIT")
    assert (t.entry_px, t.exit_px, t.dist, t.steps) == (fill, out, 10_000, 10)  # 1 USD risk / 0.10 USD at 0.01 oz
    assert t.net_usd == pytest.approx(side * (out - fill) / 1000 * 0.10)
    assert guard.balance == pytest.approx(100 + t.net_usd)


@pytest.mark.parametrize(("side", "gap"), [(1, 1_480_000), (-1, 1_520_000)])
def test_stop_fills_at_the_tick_not_at_the_level(side: int, gap: int) -> None:
    log, _ = replay(quotes({50: gap, 51: 1_500_000}), side)
    (t,) = log.trades
    assert t.exit_reason == "SL" and t.exit_ms == E0 + 50 * MIN
    assert t.exit_px == (gap if side > 0 else gap + 100)
    assert t.net_usd < -t.initial_risk_usd


def test_stop_distance_follows_the_variant_and_the_lot_is_cut() -> None:
    a, b = (replay(quotes({}), k=k)[0].trades[0] for k in (1.0, 2.0))
    assert (a.dist, b.dist, a.steps, b.steps) == (10_000, 20_000, 10, 5)
    assert a.initial_risk_usd == pytest.approx(1.0) and b.initial_risk_usd == pytest.approx(1.0)


def test_minimum_lot_is_forced_up_to_3_percent_and_rejected_above() -> None:
    ok = replay(quotes({}), atr=140_000.0, capital=50.0)[0]  # 1.40 USD at 0.01 oz, limit 1.50
    no = replay(quotes({}), atr=160_000.0, capital=50.0)[0]
    assert ok.trades[0].min_lot and ok.trades[0].steps == 1
    assert not no.trades and no.skips[0][2] == "SKIPPED_RISK:TRADE_RISK"


def test_margin_must_be_covered_when_the_stop_is_hit() -> None:
    thin = replace(run.SPEC, leverage=1.5)  # 0.10 oz x 1500 / 1.5 = 100 USD margin on a 100 USD account
    log, _ = replay(quotes({}), spec=thin)
    assert not log.trades and log.skips[0][2] == "SKIPPED_RISK:MARGIN"


def test_swap_is_charged_but_never_earned() -> None:
    sc = replace(cost_model.ZERO.scenario, swap_long=-50.0, swap_short=50.0)
    costs = cost_model.Costs(sc, *cost_model.rollovers(E0, X0))
    (long,), (short,) = (replay(quotes({}), s, costs=costs)[0].trades for s in (1, -1))
    assert long.swap_usd == pytest.approx(-50.0 * 6 * long.steps * 1e-5)  # Monday .. Thursday nights, Wednesday three times
    assert short.swap_usd == 0.0


def test_no_market_and_holiday_exit() -> None:
    ts, bid, ask = quotes({})
    late = ts >= E0 + 25 * 60 * MIN
    assert replay((ts[late], bid[late], ask[late]))[0].skips[0][2] == "NO_MARKET"
    closed = (ts < X0 - 600 * MIN) | (ts >= X0 + 700 * MIN)
    (t,) = replay((ts[closed], bid[closed], ask[closed]))[0].trades
    assert t.exit_ms == X0 + 700 * MIN and t.exit_reason == "TIME_EXIT"


def write_ticks(root: Path, months: list[str], seed: int = 3) -> None:
    rng, mid = np.random.default_rng(seed), 1_500_000.0
    (root / "XAUUSD").mkdir(parents=True)
    for m in months:
        a, b = wf.span_ms(m, m)
        ts = np.arange(a, b, 5 * MIN, dtype=np.int64)
        srv = run.ny_close_server_ms_np(ts)
        ts = ts[((srv // 86_400_000 + 3) % 7 < 5) & (srv % 86_400_000 >= 3_600_000)]
        path = mid + np.cumsum(rng.normal(0, 600, len(ts)))
        mid = float(path[-1])
        bid = np.rint(path).astype(np.int32)
        t = pa.table({"ts": pa.array(ts, pa.timestamp("ms", tz="UTC")), "bid_i": bid, "ask_i": bid + 100,
                      "flags": np.zeros(len(ts), np.uint16)})  # fmt: skip
        pq.write_table(t.replace_schema_metadata({"vektorix.price_decimals": "3"}), root / "XAUUSD" / f"{m}.parquet")


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[run.Plan]]:
    root = tmp_path_factory.mktemp("curated")
    write_ticks(root, ["2019-12", "2020-01", "2020-02", "2020-03", "2020-04", "2020-05"])
    weeks, m = [], date(2020, 1, 6)
    while m < date(2020, 5, 1):
        side = 1 if m.toordinal() % 2 else -1
        weeks.append(run.Plan((m - run.EPOCH).days, run.ny_ms(m, 3), run.ny_ms(m + timedelta(days=4), 16), side, side > 0, 9_000.0))
        m += timedelta(days=7)
    return root, weeks


WIN = ("2020-01", "2020-04")


def cfg(root: Path, view: str = "b", capital: float = 100.0) -> f6.RunConfig:
    return f6.RunConfig(root=root, symbol="XAUUSD", variant="time", capital=capital, view=view, swap="SWAP0")


def test_end_to_end_costs_dsr_and_gate(world: tuple[Path, list[run.Plan]]) -> None:
    root, weeks = world
    res = {t: run.evaluate(cfg(root), weeks, t, WIN, WIN) for t in run.TRIALS}
    n = {t: len(r.base.trades) for t, r in res.items()}
    assert n["F10-XAUUSD-all-s1"] == len(weeks) > n["F10-XAUUSD-usd-s1"] > 0
    for r in res.values():
        assert r.by_cost[1.0].net_usd > r.by_cost[1.25].net_usd > r.by_cost[1.5].net_usd
        assert r.base.equity_basis == "mtm"
        t = r.base.trades[0]
        assert t["spread_entry"] == 240  # 100 x 1.6 (Cent) x 1.5 (stress)
        assert t["entry_booked"] - t["entry_px"] == t["side"] * 360  # slippage 1.5 x spread
    final, sharpes = f6.finalize(res)
    assert len(sharpes) == 4 and all(r.dsr is not None for r in final.values())
    assert wf.demo_gate(final["F10-XAUUSD-all-s1"])["ok"] is False  # far below 100 trades


def test_position_over_a_month_end_is_marked_without_a_break(world: tuple[Path, list[run.Plan]]) -> None:
    """The account equity of the monthly reading equals a direct valuation on one array of ticks."""
    root, _ = world
    m = date(2020, 1, 27)  # held over 1 February, a Saturday: the new month has no tick for a day and a half
    p = run.Plan((m - run.EPOCH).days, run.ny_ms(m, 3), run.ny_ms(m + timedelta(days=7), 16), 1, True, 300_000.0)
    out = run.make_trial(cfg(root, "a", 10_000.0), [p], 1.0)("2020-01", "2020-02")
    (t,) = out.trades
    ts, bid0, ask0 = (np.concatenate(c) for c in zip(*(run._month(root, x) for x in ("2020-01", "2020-02")), strict=True))
    bid, _ = cost_model.stress_ticks(bid0, ask0, 1.5)
    want = rp.drawdowns([(replace(t, entry_tick=int(np.searchsorted(ts, t.entry_ms)), exit_tick=int(np.searchsorted(ts, t.exit_ms))),
                          ts, bid, bid, 1e-5)], 10_000.0)  # fmt: skip
    assert out.max_dd == pytest.approx(want["dd_mtm"], abs=1e-6) and want["dd_mtm"] > 0


def test_month_borders_do_not_change_the_trades(world: tuple[Path, list[run.Plan]]) -> None:
    root, weeks = world
    whole = run.make_trial(cfg(root), weeks, 2.0)(*WIN).trades
    ts, bid, ask = (np.concatenate(c) for c in zip(*(run._month(root, f"2020-0{i}") for i in range(1, 6)), strict=True))
    guard = RiskGuard(100.0, day_of=ny17_day)
    gate = F6Gate(guard)
    r = run.Replayer(2.0, run.SPEC, rp.Account(100.0), gate)
    costs, _, b, a = f6._costs_view(cfg(root), ts, bid, ask, 1.0)
    r.load((ts, b, a), costs, wf.span_ms(*WIN)[1])
    for p in weeks:
        r.step(p)
    key = lambda t: (t.entry_ms, t.exit_ms, t.entry_px, t.exit_px, t.steps, t.net_usd)  # noqa: E731
    assert [key(t) for t in whole] == [key(t) for t in r.log.trades] and len(whole) > 10


# ---- the lock (same rules as F9) -----------------------------------------------------------------------------------

REPO = Path(__file__).resolve().parents[2]
Frozen = tuple[Path, Path, dict[str, Any], dict[str, str]]


@pytest.fixture
def frozen(tmp_path: Path) -> Frozen:
    """A small repository with the frozen files committed, a valid approval of that commit, and the right inputs."""
    repo = tmp_path / "repo"
    for n in cli.FROZEN:
        (repo / n).parent.mkdir(parents=True, exist_ok=True)
        (repo / n).write_bytes((REPO / n).read_bytes())
    git = ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "core.autocrlf=false"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "x"]):
        subprocess.run([*git, *args], check=True, capture_output=True)
    sha = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    files = {n: cli.digest((repo / n).read_bytes()) for n in cli.FROZEN}
    record = {"audit": {"decision": "APPROVED", "commit": sha}, "files": files}
    return repo, tmp_path / "FREEZE.json", record, json.loads((repo / cli.INPUTS).read_text(encoding="utf-8"))


def ask(frozen: Frozen, record: object, given: dict[str, str] | None = None) -> str:
    repo, path, _, right = frozen
    path.write_text(json.dumps(record), encoding="utf-8")
    return str(cli.refusal(path, right if given is None else given, repo))


def test_only_the_exact_approval_of_the_frozen_commit_opens_the_lock(frozen: Frozen) -> None:
    repo, path, good, right = frozen
    assert "not frozen" in cli.refusal(path, right, repo)
    assert ask(frozen, good) == ""
    sha = good["audit"]["commit"]
    bad_audits: list[object] = [
        "", "yes", "APPROVED", "NOT approved", None, True, [], {},
        {"decision": "APPROVED"}, {"commit": sha}, {"decision": "APPROVED", "commit": sha, "note": "but fix x"},
        *({"decision": d, "commit": sha} for d in ("NOT APPROVED", "NOT approved", "approved", "Approved", " APPROVED", "yes", "", None, True)),
        *({"decision": "APPROVED", "commit": c} for c in (sha[:7], sha.upper() + "0", sha + "\n", "0" * 40, "HEAD", "", None)),
    ]  # fmt: skip
    for audit in bad_audits:
        assert ask(frozen, {**good, "audit": audit}), f"accepted {audit!r}"
    record: object
    for record in ([], "x", {}, {"audit": good["audit"]}, {**good, "files": {}}):
        assert ask(frozen, record), f"accepted {record!r}"


def test_a_changed_file_or_input_closes_the_lock(frozen: Frozen) -> None:
    repo, _, good, right = frozen
    name = "vektorix/backtest/trials.py"
    original = (repo / name).read_bytes()
    (repo / name).write_bytes(original.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    assert ask(frozen, good) == ""  # line ends alone are not a change
    (repo / name).write_bytes(original + b"# edited\n")
    assert "differs from the approved commit" in ask(frozen, good)
    # a new hash in the record does not help: the approved commit has the old file
    files = {**good["files"], name: cli.digest(original + b"# edited\n")}
    assert "differs from the approved commit" in ask(frozen, {**good, "files": files})
    (repo / name).write_bytes(original)
    first = next(iter(right))
    for given in ({**right, first: "0"}, {**right, "extra.csv": "0"}, {k: v for k, v in right.items() if k != first}):
        assert "input files differ" in ask(frozen, good, given)


def test_every_module_the_run_uses_is_frozen() -> None:
    """The import statements of the script, followed through the research modules (package ``__init__`` files are not used)."""
    todo, seen = ["scripts/f10_run.py"], set()
    while todo:
        name = todo.pop()
        seen.add(name)
        for node in ast.walk(ast.parse((REPO / name).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                found = [str(node.module), *(f"{node.module}.{a.name}" for a in node.names)]
            else:
                continue
            files = (m.replace(".", "/") + ".py" for m in found if m.startswith("vektorix"))
            todo += [f for f in files if (REPO / f).is_file() and f not in seen]
    assert seen == {n for n in cli.FROZEN if n.endswith(".py")}


def test_yield_vintage_comparison_sees_changes_and_gaps() -> None:
    s = importlib.util.spec_from_file_location("vint", REPO / "scripts/f10_yield_vintages.py")
    assert s and s.loader
    vint = importlib.util.module_from_spec(s)
    s.loader.exec_module(vint)
    a, b, c, d = (date(2020, 1, n) for n in (2, 3, 6, 7))
    out = vint.compare({a: 0.1, b: 0.2, c: 0.3}, {a: 0.1, c: 0.31, d: 0.4})
    assert out == {"changed": ["2020-01-06"], "only_in_vintage": ["2020-01-03"], "only_in_present_file": []}


def test_registry_file_matches_the_code() -> None:
    assert json.loads((cli.DOCS / "TRIAL_REGISTRY_v4_F10.json").read_text(encoding="utf-8")) == cli.registry()
