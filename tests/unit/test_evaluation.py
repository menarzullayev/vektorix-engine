"""The acceptance table of the in-sample wave, tested on SYNTHETIC result sets with answers that are known by construction.

Evidence layers (none of them is a round trip of the module's own arithmetic):
* fake ``trial_run.py --mode full`` outputs (JSON + gz logs + runner state) written through the real ``rows`` / ``cell``
  helpers from scripted trade lists, so every gate has a trial that passes and a trial that fails for exactly that
  reason; the reason is stated next to each scenario and is hand-computable;
* pure functions (drawdown fractions, loss fraction, seeds, the daily matrix identity) on tiny inputs with hand numbers;
* the file-level integrity failures (tampered hash, cost row rewritten with consistent hashes, missing job, wrong window);
* determinism (byte-identical JSON), independence of the evaluation order, the incomplete-set refusal and the wave rule
  that a failing SPA leaves no finalist.

Money in the scripted trades: 100 lot steps of a 5-digit symbol with contract 100 000 are 1 USD per point. A trade is
scripted by its NET USD in the SS06A view; the fills are placed ``net + 20`` points in the trade's favour (SS06A slips
10 points on entry and on exit). The SS06B view of the same trade pays 7 USD commission on 1 lot, so its net is
``net - 7``. All trades hold less than a day and close before the day-end quote, except the one scripted open trade.
"""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
import json
import shutil
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np
import pytest

from vektorix.backtest import costs as cm
from vektorix.backtest import evaluation as ev
from vektorix.backtest import metrics as mx
from vektorix.backtest import report_guard as rg
from vektorix.backtest import selection_stats as ss

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, rel: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


trial_run: Any = _load("trial_run_under_test_ev", "scripts/trial_run.py")  # the real file writer
is_evaluate: Any = _load("is_evaluate_under_test", "scripts/is_evaluate.py")

H = 3_600_000
DAY = 86_400_000
DAY0 = int(datetime(2017, 4, 3, tzinfo=UTC).timestamp()) * 1000  # a Monday
KEY0 = 17_000  # arbitrary New-York-day number of day 0
N_DAYS = 1_100
MONTHS = ("2017-04", "2021-12")
SALT = "unit-test"
START = 10_000.0
TAIL: dict[str, tuple[int, ...]] = {"turtle": (), "nr": (0, 0, 0, 0)}
ACC = ev.View()
SS06B = replace(ACC, cost="SS06B")
P2 = replace(ACC, policy="P2")
P3 = replace(ACC, policy="P3")
WINDOWS = {"tier": "A (2017-04..2026-10)", "is": "2017-04..2021-12", "oos": "2022-01..2024-12", "holdout": "2025-01..2026-10",
           "tier_b_stress": "2016-01..2017-03 (separate table, never used for acceptance)"}


def mix(n_win: int, win: int, n_loss: int, loss: int, seed: int = 1) -> list[int]:
    """``n_win`` trades of +win USD and ``n_loss`` of -loss USD in a fixed pseudo-random order."""
    xs = [win] * n_win + [-loss] * n_loss
    return [int(x) for x in np.random.default_rng(seed).permutation(xs)]


class Scn(NamedTuple):
    p0: list[int]  # net USD per trade (SS06A view) of the acceptance, SS06B and (by default) P2 / P3 jobs
    p2: list[int] | None = None
    p3: list[int] | None = None
    open_first: bool = False  # the first trade is open at the day-end quote of day 0 (marked 21% below its entry)


GOOD = mix(150, 100, 150, 50)  # 300 trades, PF 2.0, expectancy 25, every loss is 0.5% of the balance


def fat_loss_trades() -> list[int]:
    """300 large trades (+500 / -400 USD: 5% and 4% of the balance) in an order that happened to be kind: the real day-end
    drawdown is 15.7%, while random re-orderings of the same trades fall by 34% at the 95th percentile (searched seed)."""
    return mix(155, 500, 145, 400, 6)


#: id -> (strategy, instrument, scenario). The reason each trial fails (or passes) is in the comment.
SCENARIOS: dict[str, tuple[str, str, Scn]] = {
    # F1 TURTLE EURUSD
    "T-F1-V1": ("TURTLE", "EURUSD", Scn(mix(500, 121, 500, 100, 2))),  # 1000 trades, PF 121/100 = 1.21: just above G2; passes everything
    "T-F1-V2": ("TURTLE", "EURUSD", Scn(mix(500, 119, 500, 100, 2))),  # PF 1.19: fails G2 only (expectancy 9.5, SS06B 2.5 > 0)
    "T-F1-V3": ("TURTLE", "EURUSD", Scn(mix(75, 100, 75, 50))),  # 150 trades < 200: fails G1 only
    "T-F1-V4": ("TURTLE", "EURUSD", Scn(mix(150, 15, 150, 5))),  # expectancy 5 USD; SS06B pays 7 more: -2 < 0: fails G3 only
    # F2 TURTLE GBPUSD
    "T-F2-V1": ("TURTLE", "GBPUSD", Scn([100, *mix(150, 100, 149, 50, seed=2)], open_first=True)),  # open trade marked -2100 of 10 000: 21% > 20
    "T-F2-V2": ("TURTLE", "GBPUSD", Scn(mix(100, 125, 100, 100))),  # 200 trades (G1 boundary), PF 1.25, t about 1.6: lower bound < 0
    "T-F2-V3": ("TURTLE", "GBPUSD", Scn(fat_loss_trades())),  # real DD 15.7% < 20 (G4 ok), Monte Carlo DD95 about 34% > 30 (G8)
    "T-F2-V4": ("TURTLE", "GBPUSD", Scn(GOOD)),  # passes everything
    # F3 NR EURUSD
    "T-F3-V1": ("NR", "EURUSD", Scn(GOOD, p2=mix(150, 50, 150, 100))),  # P0 expectancy +25, P2 -25: the sign flips
    "T-F3-V2": ("NR", "EURUSD", Scn(mix(150, 140, 150, 100), p2=mix(150, 124, 150, 100))),  # PF 1.40 vs 1.24: difference 0.16 > 0.15
    "T-F3-V3": ("NR", "EURUSD", Scn(mix(150, 140, 150, 100), p2=mix(150, 126, 150, 100))),  # PF 1.40 vs 1.26: difference 0.14: stable
    "T-F3-V4": ("NR", "EURUSD", Scn(GOOD, p3=mix(150, 50, 150, 100))),  # P0 and P2 agree, P3 flips the sign: veto
    # F4 NR GBPUSD
    "T-F4-V1": ("NR", "GBPUSD", Scn(mix(150, 150, 150, 100))),  # PF 1.5, but the family is [1.50, 0.99, 0.95]: median 0.99
    "T-F4-V2": ("NR", "GBPUSD", Scn(mix(150, 99, 150, 100))),  # PF 0.99
    "T-F4-V3": ("NR", "GBPUSD", Scn(mix(150, 95, 150, 100))),  # PF 0.95
}
ALL_PASS = {"T-F1-V1", "T-F2-V4", "T-F3-V3"}
FAILS_ONLY: dict[str, str] = {"T-F1-V2": "G2", "T-F1-V3": "G1", "T-F1-V4": "G3", "T-F2-V1": "G4", "T-F2-V2": "G5", "T-F2-V3": "G8",
                              "T-F3-V1": "G6", "T-F3-V2": "G6", "T-F4-V1": "G7", "T-F3-V4": "G6"}


# ---------------------------------------------------------------------------------------------------------------------
# fake result sets


def write_registry(path: Path, specs: list[tuple[str, str, str]]) -> str:
    trials = [{"id": i, "strategy": s, "instrument": ins, "variant": {}} for i, s, ins in specs]
    path.write_text(json.dumps({"registry_version": "test", "windows": WINDOWS, "trial_count": len(trials), "trials": trials}), encoding="utf-8")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_dayends(root: Path, n_days: int = N_DAYS) -> None:
    """Day-end quotes at 15:00 UTC; GBPUSD has no quote on every 7th day (so the day union matters); on day 0 its bid is
    2 100 points below the entry of the scripted open trade."""
    for symbol in ("EURUSD", "GBPUSD"):
        for mult in (1.0, 1.5):
            days = [d for d in range(n_days) if not (symbol == "GBPUSD" and d % 7 == 3)]
            ts = np.array([DAY0 + d * DAY + 15 * H for d in days], dtype=np.int64)
            bid = np.full(len(days), 109_999, dtype=np.int64)
            if symbol == "GBPUSD":
                bid[0] = 107_910  # long booked at 110 010 (10 points of slip): (107 910 - 110 010) * 100 * 0.01 = -2100 USD
            ev.save_dayends(ev.dayends_path(root, symbol, mult),
                            ev.DayEnds(symbol, mult, MONTHS[0], MONTHS[1], ts, bid, bid + 2, KEY0 + np.array(days, dtype=np.int64)))


def scripted_logs(module: str, view: ev.View, nets: list[int], open_first: bool) -> dict[str, list[str]]:
    steps, slip = 100, (0 if view.cost == "BASE" else 10)
    commission = cm.Costs(cm.scenario(view.cost, view.swap, "EURUSD")).commission_usd(steps, 0.01)
    events: list[tuple[Any, ...]] = []
    costs: list[tuple[Any, ...]] = []
    for i, net in enumerate(nets):
        op = open_first and i == 0
        side = "S" if (i % 2 == 1 and not op) else "L"
        sgn = 1 if side == "L" else -1
        t_in = DAY0 + i * DAY + (10 if op else 1) * H
        t_out = DAY0 + i * DAY + (16 if op else 2) * H
        entry = 110_000
        exit_px = entry + sgn * (net + 20)
        stop = entry - sgn * 500
        events.append((2 * i, t_in, "ENTRY", side, entry, stop, steps, "SIGNAL", *TAIL[module]))
        events.append((2 * i + 1, t_out, "EXIT", side, exit_px, stop, steps, "TP" if net > 0 else "SL", *TAIL[module]))
        costs.append((2 * i + 1, slip, slip, 0, 0.0, commission))
    bars = [(DAY0, 110_000, 110_100, 109_900, 110_000)]
    return {"events": trial_run.rows(events), "bars": trial_run.rows(bars), "costs": trial_run.rows(costs)}


def write_log_files(res: Path, name: str, meta: dict[str, Any], lines: dict[str, list[str]]) -> None:
    meta["log_files"] = {}
    for tag, ls in lines.items():
        with gzip.open(f"{res / name}.{tag}.csv.gz", "wt", encoding="ascii", newline="\n") as fh:
            fh.write("\n".join(ls) + "\n")
        meta["log_files"][tag] = {"file": f"{name}.{tag}.csv.gz", "rows": len(ls), "sha256_of_rows": hashlib.sha256("\n".join(ls).encode()).hexdigest()}
    meta["log_sha256"] = hashlib.sha256("\n".join([*lines["events"], "#", *lines["bars"], "#", *lines["costs"]]).encode()).hexdigest()
    (res / f"{name}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")


def write_job(root: Path, reg_sha: str, trial: str, module: str, symbol: str, view: ev.View, nets: list[int], open_first: bool = False,
              n_days: int = N_DAYS, window: str = "is", state: str = "done") -> str:
    name = ev.job_name(trial, view)
    res = root / "res"
    res.mkdir(parents=True, exist_ok=True)
    meta: dict[str, Any] = {"trial": trial, "param_hash": None, "strategy": module, "symbol": symbol, "tf": "H1", "months": list(MONTHS),
                            "window": window, "policy": view.policy, "gold_heavy": view.gold_heavy, "cost": view.cost, "swap": view.swap,
                            "engine": view.engine, "mode": "full", "start_balance": START, "registry_sha256": reg_sha, "error": None,
                            "ticks": 0, "digits": 5, "first_ms": DAY0 + 15 * H, "last_ms": DAY0 + (n_days - 1) * DAY + 15 * H, "seconds": 0.0}
    write_log_files(res, name, meta, scripted_logs(module, view, nets, open_first))
    state_dir = root / "_runner" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / f"{name}.json").write_text(json.dumps({"name": name, "status": state}), encoding="utf-8")
    return name


def build_set(root: Path, scenarios: dict[str, tuple[str, str, Scn]], n_days: int = N_DAYS) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    reg_path = root / "registry.json"
    reg_sha = write_registry(reg_path, [(i, s, ins) for i, (s, ins, _) in scenarios.items()])
    write_dayends(root, n_days)
    for tid, (strategy, symbol, scn) in scenarios.items():
        module = ev.STRATEGY_MODULE[strategy]
        for view in (ACC, SS06B, P2, P3):
            nets = scn.p0 if view in (ACC, SS06B) else (scn.p2 if view == P2 and scn.p2 is not None else scn.p3 if view == P3 and scn.p3 is not None else scn.p0)
            write_job(root, reg_sha, tid, module, symbol, view, nets, scn.open_first, n_days)
    return reg_path


def params(**kw: Any) -> ev.Params:
    return ev.Params(**{"n_boot": 1000, "seed_salt": SALT, **kw})


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    root = tmp_path_factory.mktemp("wave")
    return root, build_set(root, SCENARIOS)


@pytest.fixture(scope="module")
def rs(base: tuple[Path, Path]) -> ev.ResultSet:
    return ev.load_result_set(base[0], base[1], params())


@pytest.fixture(scope="module")
def result(rs: ev.ResultSet) -> dict[str, Any]:
    return ev.evaluate_set(rs)


def failed(res: dict[str, Any], trial: str) -> list[str]:
    return [g for g in ev.GATES if not res["trials"][trial]["gates"][g]["passed"]]


def gate(res: dict[str, Any], trial: str, g: str) -> dict[str, Any]:
    out: dict[str, Any] = res["trials"][trial]["gates"][g]
    return out


# ---------------------------------------------------------------------------------------------------------------------
# the scripted set itself behaves as designed


def test_every_scripted_job_is_clean_and_matches_its_hand_numbers(rs: ev.ResultSet) -> None:
    assert len(rs.jobs) == 4 * len(SCENARIOS) and not rs.stray
    assert all(j.usable for j in rs.jobs.values()), {n: j.failures for n, j in rs.jobs.items() if j.failures}
    m = rs.jobs[ev.job_name("T-F1-V1", ACC)].metrics
    assert m is not None
    # 500 wins of 121 and 500 losses of 100: PF 60 500 / 50 000 = 1.21, expectancy (60 500 - 50 000) / 1000 = 10.5
    assert m["n_trades"] == 1000 and m["profit_factor"] == pytest.approx(1.21) and m["expectancy_usd"] == pytest.approx(10.5)
    b = rs.jobs[ev.job_name("T-F1-V1", SS06B)].metrics
    assert b is not None and b["expectancy_usd"] == pytest.approx(10.5 - 7.0)  # commission of 1 lot is 7 USD per trade


def test_load_run_checked_agrees_with_metrics_load_run(rs: ev.ResultSet, base: tuple[Path, Path]) -> None:
    root = base[0]
    de = ev.load_dayends(ev.dayends_path(root, "EURUSD", 1.5))
    tf = ev.month_start_ms("2017-04")
    ref = mx.load_run(root / "res" / f"{ev.job_name('T-F1-V3', ACC)}.json", de.ts, de.bid, de.ask, trade_from_ms=tf, check_cost_model=True)
    mine = rs.jobs[ev.job_name("T-F1-V3", ACC)]
    assert mine.metrics == ref.metrics and mine.reconciliation is not None and mine.reconciliation["ok"] and ref.reconciliation.ok


# ---------------------------------------------------------------------------------------------------------------------
# gates: one scenario that passes and one that fails for exactly that reason


@pytest.mark.parametrize("trial", sorted(ALL_PASS))
def test_trials_that_pass_every_gate_are_candidates(result: dict[str, Any], trial: str) -> None:
    assert failed(result, trial) == [] and result["trials"][trial]["candidate"] is True


@pytest.mark.parametrize(("trial", "gate_id"), sorted(FAILS_ONLY.items()))
def test_each_failing_scenario_fails_exactly_its_gate(result: dict[str, Any], trial: str, gate_id: str) -> None:
    assert failed(result, trial) == [gate_id]
    assert result["trials"][trial]["first_failed"] == gate_id and result["trials"][trial]["label"] == ev.GATE_LABEL[gate_id]


def test_g1_boundary_and_g2_boundary_values(result: dict[str, Any]) -> None:
    assert gate(result, "T-F2-V2", "G1")["value"] == 200 and gate(result, "T-F2-V2", "G1")["passed"]  # exactly 200 trades pass
    assert gate(result, "T-F1-V3", "G1")["value"] == 150 and not gate(result, "T-F1-V3", "G1")["passed"]
    assert gate(result, "T-F1-V1", "G2")["value"] == pytest.approx(1.21) and gate(result, "T-F1-V1", "G2")["passed"]
    assert gate(result, "T-F1-V2", "G2")["value"] == pytest.approx(1.19) and not gate(result, "T-F1-V2", "G2")["passed"]


def test_g3_negative_expectancy_is_the_commission_effect(result: dict[str, Any]) -> None:
    assert gate(result, "T-F1-V4", "G3")["value"] == pytest.approx(-2.0)  # (500-ish wins of 15 and losses of 5): 5 - 7
    assert gate(result, "T-F1-V4", "G2")["passed"] and gate(result, "T-F1-V1", "G3")["value"] == pytest.approx(3.5)


def test_g4_equity_drawdown_is_invisible_in_the_balance_curve(result: dict[str, Any], rs: ev.ResultSet) -> None:
    assert gate(result, "T-F2-V1", "G4")["value"] == pytest.approx(21.0)  # (10 000 - 7 900) / 10 000
    m = rs.jobs[ev.job_name("T-F2-V1", ACC)].metrics
    assert m is not None and m["max_balance_dd_pct"] < 5.0  # the balance curve sees only runs of 50 USD losses
    assert gate(result, "T-F2-V4", "G4")["passed"]


def test_g5_lower_bound_sign(result: dict[str, Any]) -> None:
    low = gate(result, "T-F2-V2", "G5")["value"]
    assert low["point"] == pytest.approx(12.5) and low["lower"] < 0 < low["upper"]  # mean (100 * 125 - 100 * 100) / 200
    assert gate(result, "T-F1-V1", "G5")["value"]["lower"] > 0
    assert gate(result, "T-F2-V2", "G2")["passed"], "PF 1.25 itself is fine: only the interval fails"


def test_g6_sign_flip_pf_difference_and_p3_veto(result: dict[str, Any]) -> None:
    flip = gate(result, "T-F3-V1", "G6")["value"]
    assert flip["p0"]["expectancy"] == pytest.approx(25.0) and flip["p2"]["expectancy"] == pytest.approx(-25.0) and not flip["stable_p0_p2"]
    far, near = gate(result, "T-F3-V2", "G6")["value"], gate(result, "T-F3-V3", "G6")["value"]
    assert far["pf_difference_p0_p2"] == pytest.approx(0.16) and not far["stable_p0_p2"]  # 1.40 vs 1.24
    assert near["pf_difference_p0_p2"] == pytest.approx(0.14) and near["stable_p0_p2"] and not near["p3_veto"]  # 1.40 vs 1.26
    veto = gate(result, "T-F3-V4", "G6")["value"]
    assert veto["stable_p0_p2"] and veto["p3_veto"] and "veto" in gate(result, "T-F3-V4", "G6")["note"]


def test_p3_alone_can_never_rescue_a_trial(rs: ev.ResultSet) -> None:
    """P3 (NON_CAUSAL) is a veto only: with a failing P0 / P2 pair a perfect P3 does not make G6 pass."""
    v = rs.trial_views("T-F3-V1")
    good_p3 = rs.jobs[ev.job_name("T-F1-V1", ACC)]  # any usable job: its numbers stand in for a perfect P3
    out = ev.gate_g6(v.acceptance, v.p2, good_p3)
    assert not out["passed"] and out["value"]["stable_p0_p2"] is False
    with pytest.raises(rg.NonCausalPolicyError):
        rg.require_causal("P3", "headline")


def test_g7_family_median_099(result: dict[str, Any]) -> None:
    g7 = gate(result, "T-F4-V1", "G7")
    assert g7["value"]["median_pf"] == pytest.approx(0.99) and g7["value"]["n_positive_expectancy"] == 1 and g7["value"]["n_members"] == 3
    assert gate(result, "T-F4-V1", "G2")["passed"] and failed(result, "T-F4-V1") == ["G7"]
    assert gate(result, "T-F1-V1", "G7")["passed"]
    assert sorted(g7["value"]["members"]) == ["T-F4-V1", "T-F4-V2", "T-F4-V3"]  # family = same strategy and instrument only


def test_g8_fat_loss_tail(result: dict[str, Any], rs: ev.ResultSet) -> None:
    g8 = gate(result, "T-F2-V3", "G8")["value"]
    real = gate(result, "T-F2-V3", "G4")["value"]
    assert real < 20.0  # the real day-end drawdown is below the G4 limit ...
    # ... but resampled orderings of the same 145 losses of 4% each cluster them: 6 in a row already is 22%, 10 is 34%
    assert g8["dd95"] > 0.30 and not gate(result, "T-F2-V3", "G8")["passed"]
    assert gate(result, "T-F2-V4", "G8")["value"]["dd95"] < 0.30 and gate(result, "T-F2-V4", "G8")["passed"]
    assert rs.jobs[ev.job_name("T-F2-V3", ACC)].max_loss_fraction is not None


def test_label_precedence_first_failed_gate_names_the_trial_but_every_column_is_computed(result: dict[str, Any]) -> None:
    t = result["trials"]["T-F4-V2"]  # PF 0.99, expectancy -0.5: fails G2, G3, G5 and G7 at once
    assert failed(result, "T-F4-V2")[:3] == ["G2", "G3", "G5"] and "G7" in failed(result, "T-F4-V2")
    assert t["first_failed"] == "G2" and t["label"] == "REJECTED"
    for g in ("G5", "G6", "G7", "G8"):
        assert t["gates"][g]["value"] is not None, f"{g} must be computed although an earlier gate failed"
    table = {"G0": "UNEXPLAINED", "G1": "INSUFFICIENT SAMPLE", "G2": "REJECTED", "G3": "REJECTED", "G4": "REJECTED", "G5": "NOT PROVEN",
             "G6": "DATA-SENSITIVE", "G7": "NO PLATEAU", "G8": "REJECTED"}
    assert {g: ev.label_of(g, "FINALIST") for g in ev.GATES} == table
    assert ev.label_of(None, "FINALIST") == "FINALIST" and ev.label_of(None, "NOT PROVEN") == "NOT PROVEN"
    assert result["trials"]["T-F4-V1"]["label_class"] == "REJECTED"  # "NO PLATEAU (REJECTED)"
    assert result["trials"]["T-F1-V3"]["label"] == "INSUFFICIENT SAMPLE"


# ---------------------------------------------------------------------------------------------------------------------
# wave level


def test_daily_matrix_is_the_union_of_days_and_compounds_to_the_final_equity(rs: ev.ResultSet) -> None:
    days, ids, mat, substituted = ev.build_wave_matrix(rs)
    assert substituted == [] and ids == sorted(SCENARIOS) and mat.shape == (len(days), 15)
    eur, gbp = ids.index("T-F1-V3"), ids.index("T-F2-V4")
    assert len(days) == N_DAYS  # EURUSD has every day, GBPUSD misses every 7th one: the union is all days
    missing_gbp = [i for i, d in enumerate(days) if (d - KEY0) % 7 == 3]
    assert missing_gbp and all(mat[i, gbp] == 0.0 for i in missing_gbp), "a day without a quote is a zero return"
    for t, (_, _, scn) in SCENARIOS.items():
        col = mat[:, ids.index(t)]
        # all trades close before the last day end: the compounded daily returns are the final equity over the start
        assert np.prod(1.0 + col) - 1.0 == pytest.approx(sum(scn.p0) / START, abs=1e-9)
    first = SCENARIOS["T-F1-V3"][2].p0[0]
    assert mat[0, eur] == pytest.approx(first / START)  # day 0: the first trade over the start balance


def test_zero_trade_trial_is_an_all_zero_column_and_empty_logs_load(tmp_path: Path) -> None:
    sc = {"T-A-1": ("TURTLE", "EURUSD", Scn(mix(100, 100, 100, 50))), "T-A-2": ("TURTLE", "EURUSD", Scn(mix(100, 90, 100, 50, 5))),
          "T-A-3": ("TURTLE", "EURUSD", Scn(mix(100, 80, 100, 50, 6))), "T-B-0": ("NR", "GBPUSD", Scn([]))}
    reg = build_set(tmp_path, sc, n_days=400)
    rset = ev.load_result_set(tmp_path, reg, params())
    z = rset.jobs[ev.job_name("T-B-0", ACC)]
    assert z.usable and z.metrics is not None and z.metrics["n_trades"] == 0 and z.net_usd is not None and len(z.net_usd) == 0
    stock = mx.load_run(tmp_path / "res" / f"{z.name}.json", [DAY0 + 15 * H], [1], [2])  # the stock reader accepts an empty log too
    assert stock.trades == []
    _days, ids, mat, subst = ev.build_wave_matrix(rset)
    assert subst == [] and not mat[:, ids.index("T-B-0")].any() and mat[:, ids.index("T-A-1")].any()
    res = ev.evaluate_set(rset)
    assert res["wave"]["matrix"]["all_zero_columns"] == ["T-B-0"]
    assert failed(res, "T-B-0")[:1] == ["G1"] and res["trials"]["T-B-0"]["label"] == "INSUFFICIENT SAMPLE"
    assert gate(res, "T-B-0", "G2")["value"] is None and gate(res, "T-B-0", "G5")["passed"] is False
    assert res["wave"]["dsr"]["T-B-0"]["computed"] is False and res["wave"]["spa"]["computed"] is True
    assert res["wave"]["spa"]["degenerate_columns"] == ["T-B-0"]


def test_wave_controls_are_consistent_with_the_trial_labels(result: dict[str, Any]) -> None:
    w = result["wave"]
    assert w["candidates"] == sorted(ALL_PASS) and w["spa"]["computed"] and w["pbo"]["computed"]
    assert w["pbo"]["n_splits"] == 12_870 and w["spa"]["alpha"] == 0.05 and w["dsr"]["T-F1-V1"]["computed"]
    assert w["n_trials_dsr"] == 15 and set(w["sharpe"]["per_trial_daily"]) == set(SCENARIOS)
    expect = [t for t in w["candidates"] if w["spa"]["pass"] and w["pbo"]["pass"] and w["dsr"][t]["pass"]]
    assert w["finalists"] == expect
    # with this seed the wave controls pass (SPA p about 0.001, PBO about 0.09) and only T-F2-V4 has a DSR above 0.95
    assert w["spa"]["pass"] and w["pbo"]["pass"] and w["finalists"] == ["T-F2-V4"]
    assert result["trials"]["T-F2-V4"]["label"] == "FINALIST" and result["trials"]["T-F2-V4"]["wave_failures"] == []
    for t in ("T-F1-V1", "T-F3-V3"):
        assert result["trials"][t]["label"] == "NOT PROVEN" and result["trials"][t]["wave_failures"] == ["DSR"]
        assert w["dsr"][t]["dsr"] < 0.95
    assert w["dsr"]["T-F2-V4"]["dsr"] > 0.95


def test_a_failing_spa_leaves_no_finalist_even_if_every_gate_passes(rs: ev.ResultSet, monkeypatch: pytest.MonkeyPatch) -> None:
    real = ss.spa_decision

    def fail(result: Any, alpha: float = 0.05) -> dict[str, object]:
        return {**real(result, alpha), "pass": False}

    monkeypatch.setattr(ss, "spa_decision", fail)
    res = ev.evaluate_set(rs)
    assert res["wave"]["spa"]["pass"] is False and res["wave"]["finalists"] == []
    for t in ALL_PASS:  # G0-G8 all passed, the label is still NOT PROVEN
        assert failed(res, t) == [] and res["trials"][t]["candidate"] and res["trials"][t]["label"] == "NOT PROVEN"
        assert "SPA" in res["trials"][t]["wave_failures"]
    assert not any(res["trials"][t]["finalist"] for t in res["trials"])


def _crafted_wave(spa: bool, pbo: bool, dsr_ok: set[str]) -> Any:
    def crafted(matrix: Any, ids: list[str], n_trials: int, n_boot: int, salt: str) -> dict[str, Any]:
        return {"spa": {"computed": True, "pass": spa}, "pbo": {"computed": True, "pass": pbo},
                "dsr": {t: {"computed": True, "dsr": 0.99 if t in dsr_ok else 0.5, "pass": t in dsr_ok} for t in ids}}
    return crafted


def test_finalist_needs_spa_pbo_and_its_own_dsr(rs: ev.ResultSet, monkeypatch: pytest.MonkeyPatch) -> None:
    cand = sorted(ALL_PASS)
    monkeypatch.setattr(ev, "wave_controls", _crafted_wave(True, True, {"T-F1-V1", "T-F2-V4"}))
    res = ev.evaluate_set(rs)
    assert res["wave"]["finalists"] == ["T-F1-V1", "T-F2-V4"]
    assert res["trials"]["T-F1-V1"]["label"] == "FINALIST" and res["trials"]["T-F3-V3"]["label"] == "NOT PROVEN"
    assert res["trials"]["T-F3-V3"]["wave_failures"] == ["DSR"]
    assert res["trials"]["T-F1-V2"]["label"] == "REJECTED", "a gate failure is never rescued by the wave"
    monkeypatch.setattr(ev, "wave_controls", _crafted_wave(True, False, set(cand)))
    assert ev.evaluate_set(rs)["wave"]["finalists"] == [] and ev.evaluate_set(rs)["trials"]["T-F1-V1"]["wave_failures"] == ["PBO"]
    assert ev.finalists(cand, {"spa": {"pass": True}, "pbo": {"pass": True}, "dsr": {t: {"pass": True} for t in cand}}) == cand
    assert ev.finalists(cand, {"spa": {"pass": False}, "pbo": {"pass": True}, "dsr": {t: {"pass": True} for t in cand}}) == []


# ---------------------------------------------------------------------------------------------------------------------
# bootstrap pieces, by hand


def test_seed_derivation_is_the_documented_sha256_and_distinct_per_purpose() -> None:
    want = int.from_bytes(hashlib.sha256(b"salt|T-X|G5").digest()[:8], "big")
    assert ev.derive_seed("salt", "T-X", "G5") == want
    assert len({ev.derive_seed("salt", "T-X", "G5"), ev.derive_seed("salt", "T-X", "G8"), ev.derive_seed("salt", "T-Y", "G5"),
                ev.derive_seed("other", "T-X", "G5"), ev.derive_seed("salt", "WAVE", "SPA")}) == 5


def test_results_do_not_depend_on_the_order_in_which_trials_are_evaluated(rs: ev.ResultSet) -> None:
    ids = rs.registry.ids()
    fam = rs.registry.families()
    by_id = {t["id"]: t for t in rs.registry.trials}

    def run(order: list[str]) -> dict[str, Any]:
        out = {}
        for tid in order:
            t = by_id[tid]
            family = {m: rs.by_trial[m].get(rs.accept) for m in fam[(t["strategy"], t["instrument"])]}
            out[tid] = ev.evaluate_trial_gates(tid, rs.trial_views(tid), family, rs.params, rs.missing[tid])
        return out

    forward = run(ids)
    backward = run(list(reversed(ids)))
    shuffled = run([ids[i] for i in np.random.default_rng(7).permutation(len(ids))])
    assert forward == backward == shuffled


def test_bootstrap_expectancy_ci_by_hand() -> None:
    same = ev.bootstrap_expectancy_ci([5.0] * 30, 5, 200, np.random.default_rng(0))
    assert same["lower"] == same["upper"] == same["point"] == 5.0  # every resample of a constant is that constant
    neg = ev.bootstrap_expectancy_ci([-1.0, -3.0] * 15, 5, 500, np.random.default_rng(0))
    assert neg["point"] == -2.0 and neg["upper"] < 0 and -3.0 <= neg["lower"] <= neg["upper"] <= -1.0
    again = ev.bootstrap_expectancy_ci([-1.0, -3.0] * 15, 5, 500, np.random.default_rng(0))
    assert again == neg


def test_monte_carlo_drawdown_by_hand() -> None:
    # every trade loses 10% of the balance before it: whichever trades a path draws, 5 of them leave 0.9 ** 5 = 0.59049
    nets, bal = [], 10_000.0
    for _ in range(5):
        nets.append(-0.1 * bal)
        bal *= 0.9
    out = ev.monte_carlo_drawdown(nets, 10_000.0, 5, 300, np.random.default_rng(1))
    assert out["computable"] and out["dd95"] == pytest.approx(1 - 0.9**5) and out["p_ruin"] == 0.0 and out["dd_max"] == pytest.approx(1 - 0.9**5)
    gain = ev.monte_carlo_drawdown([100.0] * 20, 10_000.0, 5, 300, np.random.default_rng(1))
    assert gain["dd95"] == 0.0 and gain["p_ruin"] == 0.0
    ruin = ev.monte_carlo_drawdown([-6_000.0, -3_000.0], 10_000.0, 1, 100, np.random.default_rng(1))
    assert ruin["computable"] and ruin["p_ruin"] == 1.0  # fractions -0.6 and -0.75: any 2-draw path falls by at least 0.6
    dead = ev.monte_carlo_drawdown([-10_000.0, -5.0], 10_000.0, 1, 100, np.random.default_rng(1))
    assert dead["computable"] is False


def test_largest_loss_fraction_by_hand() -> None:
    # 100 won, then -50 of 10 100, then -200 of 10 050: the second loss is 200 / 10 050
    assert ev.largest_loss_fraction([100.0, -50.0, -200.0], 10_000.0) == pytest.approx(200.0 / 10_050.0)
    assert ev.largest_loss_fraction([10.0, 20.0], 10_000.0) == 0.0
    assert ev.largest_loss_fraction([-10_000.0, -1.0], 10_000.0) is None
    assert ev.daily_returns([10_100.0, 10_100.0, 9_999.0], 10_000.0) == pytest.approx([0.01, 0.0, 9_999.0 / 10_100.0 - 1.0])


def test_g7_treats_unusable_members_as_pf_zero_and_not_positive(rs: ev.ResultSet) -> None:
    good = rs.jobs[ev.job_name("T-F2-V4", ACC)]
    out = ev.gate_g7("x", {"a": good, "b": None, "c": None})
    assert out["value"]["median_pf"] == 0.0 and out["value"]["n_positive_expectancy"] == 1 and not out["passed"]
    assert "counted as PF 0" in out["note"]
    two = ev.gate_g7("x", {"a": good, "b": rs.jobs[ev.job_name("T-F1-V4", ACC)]})  # PF 2.0 and 3.0
    assert two["passed"] and two["value"]["median_pf"] == pytest.approx(2.5)  # even count: mean of the middle two


# ---------------------------------------------------------------------------------------------------------------------
# G0: integrity failures are collected, not raised


def copy_set(src: Path, dst: Path) -> Path:
    shutil.copytree(src, dst)
    return dst


def rewrite_costs(root: Path, name: str, edit: Any) -> None:
    """Change the costs log of a job and recompute every hash in its result file (a consistent forgery)."""
    res = root / "res"
    meta = json.loads((res / f"{name}.json").read_text(encoding="utf-8"))
    lines = {}
    for tag in ("events", "bars", "costs"):
        with gzip.open(res / meta["log_files"][tag]["file"], "rt", encoding="ascii", newline="") as fh:
            body = fh.read()
        lines[tag] = body[:-1].split("\n") if body.strip() else []
    lines["costs"] = edit(lines["costs"])
    write_log_files(res, name, meta, lines)


@pytest.fixture(scope="module")
def broken(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any], ev.ResultSet]:
    sc = {"T-A-1": ("TURTLE", "EURUSD", Scn(mix(100, 100, 100, 50))), "T-A-2": ("TURTLE", "EURUSD", Scn(mix(100, 90, 100, 50, 5))),
          "T-A-3": ("TURTLE", "EURUSD", Scn(mix(100, 80, 100, 50, 6))), "T-A-4": ("TURTLE", "EURUSD", Scn(mix(100, 70, 100, 50, 7))),
          "T-A-5": ("TURTLE", "EURUSD", Scn(mix(100, 60, 100, 50, 8)))}
    root = tmp_path_factory.mktemp("broken")
    build_set(root, sc, n_days=400)
    # T-A-1: a log row changed after the run: the hash of the rows no longer matches the result file
    costs_file = root / "res" / f"{ev.job_name('T-A-1', ACC)}.costs.csv.gz"
    with gzip.open(costs_file, "rt", encoding="ascii", newline="") as fh:
        text = fh.read()
    with gzip.open(costs_file, "wt", encoding="ascii", newline="\n") as fh:
        fh.write(text.replace(",0.000000,0.000000", ",0.000000,0.010000", 1))
    # T-A-2: the SS06B job does not exist
    for suffix in (".json", ".events.csv.gz", ".bars.csv.gz", ".costs.csv.gz"):
        (root / "res" / f"{ev.job_name('T-A-2', SS06B)}{suffix}").unlink()
    # T-A-3: a forged swap on one row with every hash recomputed: only the cost-model recomputation can see it
    def forge(lines: list[str]) -> list[str]:
        cells = lines[3].split(",")
        cells[4] = "-1.250000"
        return [*lines[:3], ",".join(cells), *lines[4:]]
    rewrite_costs(root, ev.job_name("T-A-3", P2), forge)
    # T-A-4: the runner never finished the P3 job
    (root / "_runner" / "state" / f"{ev.job_name('T-A-4', P3)}.json").write_text(json.dumps({"status": "failed"}), encoding="utf-8")
    # T-A-5 stays clean
    rset = ev.load_result_set(root, root / "registry.json", params(allow_incomplete=True))
    return root, ev.evaluate_set(rset), rset


def g0_text(res: dict[str, Any], trial: str) -> str:
    return " | ".join(gate(res, trial, "G0")["value"])


def test_tampered_log_hash_is_a_g0_failure_with_the_reason(broken: tuple[Path, dict[str, Any], ev.ResultSet]) -> None:
    _, res, _ = broken
    t = res["trials"]["T-A-1"]
    assert not t["gates"]["G0"]["passed"] and t["first_failed"] == "G0" and t["label"] == "UNEXPLAINED"
    assert "costs log rows do not match the sha256" in g0_text(res, "T-A-1") and "combined log_sha256" in g0_text(res, "T-A-1")
    assert res["jobs"][ev.job_name("T-A-1", ACC)]["usable"] is False and res["jobs"][ev.job_name("T-A-1", ACC)]["metrics"] is None


def test_missing_job_is_collected_and_marks_the_report_incomplete(broken: tuple[Path, dict[str, Any], ev.ResultSet]) -> None:
    _, res, _ = broken
    name = ev.job_name("T-A-2", SS06B)
    assert res["incomplete"] is True and res["missing_required_jobs"] == [name]
    assert f"missing job {name}" in g0_text(res, "T-A-2") and res["trials"]["T-A-2"]["label"] == "UNEXPLAINED"
    assert gate(res, "T-A-2", "G3")["passed"] is False and "no usable" in gate(res, "T-A-2", "G3")["note"]
    md = ev.render_markdown(res)
    assert md.splitlines()[0].startswith("INCOMPLETE") and name in md


def test_cost_row_forged_with_consistent_hashes_is_caught_by_the_cost_model(broken: tuple[Path, dict[str, Any], ev.ResultSet]) -> None:
    _, res, _ = broken
    job = res["jobs"][ev.job_name("T-A-3", P2)]
    assert not job["usable"] and any("reconciliation failed" in f for f in job["failures"]), job["failures"]
    assert job["reconciliation"]["max_model_residual"] == pytest.approx(1.25)  # the forged swap, recomputed from the model: 0
    assert "T-A-3" in res["trials"] and res["trials"]["T-A-3"]["label"] == "UNEXPLAINED"
    assert gate(res, "T-A-3", "G6")["passed"] is False  # G6 needs the P2 result, which is not used


def test_unfinished_runner_state_is_a_g0_failure(broken: tuple[Path, dict[str, Any], ev.ResultSet]) -> None:
    _, res, _ = broken
    assert "runner state is 'failed'" in g0_text(res, "T-A-4") and res["trials"]["T-A-4"]["label"] == "UNEXPLAINED"


def test_a_clean_trial_in_a_damaged_set_is_unaffected_and_failures_do_not_leak(broken: tuple[Path, dict[str, Any], ev.ResultSet]) -> None:
    _, res, _ = broken
    assert gate(res, "T-A-5", "G0")["passed"] and gate(res, "T-A-5", "G0")["value"] == []
    assert res["trials"]["T-A-5"]["label"] != "UNEXPLAINED"
    # T-A-1's ACCEPTANCE job is the tampered one, so its column is replaced by zeros; the others only lost side views
    assert res["wave"]["matrix"]["substituted_zero_columns"] == ["T-A-1"]


def test_acceptance_job_failure_substitutes_a_zero_column(tmp_path: Path) -> None:
    sc = {f"T-A-{k}": ("TURTLE", "EURUSD", Scn(mix(100, 100 - 5 * k, 100, 50, k))) for k in range(1, 5)}
    reg = build_set(tmp_path, sc, n_days=400)
    meta_path = tmp_path / "res" / f"{ev.job_name('T-A-2', ACC)}.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    meta["window"] = "oos"  # a result of another window must never be evaluated as in-sample
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    res = ev.evaluate(tmp_path, reg, params())
    assert "window is 'oos', expected 'is'" in g0_text(res, "T-A-2")
    assert res["wave"]["matrix"]["substituted_zero_columns"] == ["T-A-2"] and res["trials"]["T-A-2"]["label"] == "UNEXPLAINED"


def test_engine_parity_compares_the_log_hashes_of_the_two_engines(tmp_path: Path) -> None:
    sc = {f"T-A-{k}": ("TURTLE", "EURUSD", Scn(mix(100, 100 - 5 * k, 100, 50, k))) for k in range(1, 4)}
    reg = build_set(tmp_path, sc, n_days=400)
    sha = hashlib.sha256(reg.read_bytes()).hexdigest()
    nautilus = replace(ACC, engine="nautilus")
    write_job(tmp_path, sha, "T-A-1", "turtle", "EURUSD", nautilus, sc["T-A-1"][2].p0, n_days=400)  # same decisions
    write_job(tmp_path, sha, "T-A-2", "turtle", "EURUSD", nautilus, sc["T-A-3"][2].p0, n_days=400)  # different decisions
    res = ev.evaluate(tmp_path, reg, params())
    assert [res["trials"][f"T-A-{k}"]["engine_parity"] for k in (1, 2, 3)] == ["MATCH", "MISMATCH", "NOT_RUN"]
    assert not res["stray_result_files"] and len(res["jobs"]) == 14
    assert res["trials"]["T-A-2"]["label"] != "UNEXPLAINED", "a parity mismatch is reported, it is not a G0 failure of the protocol"


# ---------------------------------------------------------------------------------------------------------------------
# refusal, determinism, serialisation, CLI


def test_an_incomplete_set_is_refused_unless_allowed(broken: tuple[Path, dict[str, Any], ev.ResultSet]) -> None:
    root, _, _ = broken
    with pytest.raises(ev.IncompleteResultSet) as exc:
        ev.load_result_set(root, root / "registry.json", params())
    assert exc.value.missing == [ev.job_name("T-A-2", SS06B)]
    assert ev.load_result_set(root, root / "registry.json", params(allow_incomplete=True)).missing["T-A-2"] == [ev.job_name("T-A-2", SS06B)]


def test_same_input_gives_byte_identical_json_and_markdown(base: tuple[Path, Path], result: dict[str, Any]) -> None:
    again = ev.evaluate(base[0], base[1], params())
    assert ev.canonical_json(again) == ev.canonical_json(result) and ev.render_markdown(again) == ev.render_markdown(result)
    other = ev.evaluate(base[0], base[1], params(seed_salt="another"))  # another salt = other seeds = other bootstrap draws
    assert any(gate(other, t, "G5")["value"]["upper"] != gate(result, t, "G5")["value"]["upper"] for t in SCENARIOS)
    assert other["wave"]["spa"]["p_upper"] != result["wave"]["spa"]["p_upper"] or other["wave"]["spa"]["t_spa"] == result["wave"]["spa"]["t_spa"]


def test_json_is_complete_machine_readable_and_carries_every_hash(result: dict[str, Any], base: tuple[Path, Path]) -> None:
    text = ev.canonical_json(result)
    back = json.loads(text)  # allow_nan=False inside: no NaN or Infinity reached the file
    assert set(back) == {"schema", "incomplete", "missing_required_jobs", "parameters", "thresholds", "registry_sha256", "code_sha256", "trial_ids",
                         "trials", "wave", "jobs", "stray_result_files"}
    assert back["registry_sha256"] == hashlib.sha256(base[1].read_bytes()).hexdigest() and back["incomplete"] is False
    assert set(back["code_sha256"]) >= {"vektorix/backtest/metrics.py", "vektorix/backtest/selection_stats.py", "vektorix/backtest/evaluation.py",
                                        "vektorix/backtest/report_guard.py", "scripts/is_evaluate.py"}
    job = back["jobs"][ev.job_name("T-F1-V1", ACC)]
    assert set(job["files_sha256"]) == {"json", "events", "bars", "costs", "dayends"} and all(len(v) == 64 for v in job["files_sha256"].values())
    assert job["files_sha256"]["json"] == hashlib.sha256((base[0] / "res" / f"{ev.job_name('T-F1-V1', ACC)}.json").read_bytes()).hexdigest()
    assert set(back["trials"]["T-F1-V1"]["gates"]) == set(ev.GATES) and back["trials"]["T-F1-V1"]["jobs"]["p3"] == ev.job_name("T-F1-V1", P3)
    assert text.endswith("\n") and "NaN" not in text and "Infinity" not in text


def test_profit_factor_without_a_loss_is_plus_infinity_and_serialises(tmp_path: Path) -> None:
    sc = {"T-A-1": ("TURTLE", "EURUSD", Scn([30] * 210)), "T-A-2": ("TURTLE", "EURUSD", Scn(mix(100, 90, 100, 50, 5))),
          "T-A-3": ("TURTLE", "EURUSD", Scn([30] * 100))}
    reg = build_set(tmp_path, sc, n_days=400)
    res = ev.evaluate(tmp_path, reg, params())
    g2 = gate(res, "T-A-1", "G2")
    assert g2["passed"] and g2["value"] is None and "+inf" in g2["note"]
    assert not gate(res, "T-A-3", "G2")["passed"] and "G1 not passed" in gate(res, "T-A-3", "G2")["note"]
    assert gate(res, "T-A-1", "G7")["value"]["members"]["T-A-1"]["pf"] == "+inf"
    json.loads(ev.canonical_json(res))


def test_markdown_has_the_tables_of_section_5(result: dict[str, Any]) -> None:
    md = ev.render_markdown(result)
    assert not md.startswith("INCOMPLETE") and md.startswith("# IS to'lqini baholash hisoboti")
    for heading in ("## 1. Qabul ko'rinishi", "## 3. To'lqin darajasidagi nazoratlar", "## 4. Xarajat ko'rinishlari", "## 5. Siyosatlar",
                    "## 7. Cheklovlar", "## 8. Yaxlitlik (G0) xatolari"):
        assert heading in md
    for t in SCENARIOS:
        assert t in md
    assert "SS06A x SWAPCUR" in md and "eng katta bitta savdo zarari / balans" in md


def test_cli_refuses_incomplete_sets_and_writes_deterministic_files(broken: tuple[Path, dict[str, Any], ev.ResultSet], tmp_path: Path,
                                                                      capsys: pytest.CaptureFixture[str]) -> None:
    root, _, _ = broken
    ns = is_evaluate.argparse.Namespace(root=str(root), registry=str(root / "registry.json"), out=str(tmp_path / "out"), n_boot=500,
                                        seed_salt="cli", allow_incomplete=False, expect_window="is", trade_from=None, engine="reference")
    assert is_evaluate.cmd_evaluate(ns) == 2 and "REFUSED" in capsys.readouterr().out and not (tmp_path / "out").exists()
    ns.allow_incomplete = True
    assert is_evaluate.cmd_evaluate(ns) == 0
    first = [(tmp_path / "out" / f).read_bytes() for f in ("evaluation.json", "evaluation.md")]
    printed = capsys.readouterr().out
    assert "incomplete=True" in printed and "passed_g0=" in printed
    assert first[1].decode().startswith("INCOMPLETE")
    assert is_evaluate.cmd_evaluate(ns) == 0
    assert [(tmp_path / "out" / f).read_bytes() for f in ("evaluation.json", "evaluation.md")] == first
    back = json.loads(first[0])
    assert back["code_sha256"]["scripts/is_evaluate.py"] == hashlib.sha256((ROOT / "scripts" / "is_evaluate.py").read_bytes()).hexdigest()


# ---------------------------------------------------------------------------------------------------------------------
# day-end caches (the only tick-reading step)


def write_month(curated: Path, symbol: str, month: str, ts: list[int], bid: list[int], ask: list[int]) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    (curated / symbol).mkdir(parents=True, exist_ok=True)
    table = pa.table({"ts": pa.array(np.array(ts, dtype="datetime64[ms]"), type=pa.timestamp("ms")),
                      "bid_i": pa.array(bid, type=pa.int64()), "ask_i": pa.array(ask, type=pa.int64())})
    pq.write_table(table.replace_schema_metadata({b"vektorix.price_decimals": b"5"}), curated / symbol / f"{month}.parquet")


def utc(y: int, mo: int, d: int, h: int = 0, mi: int = 0) -> int:
    return int(datetime(y, mo, d, h, mi, tzinfo=UTC).timestamp()) * 1000


@pytest.fixture
def curated(tmp_path: Path) -> Path:
    c = tmp_path / "curated"
    # Jan 29 15:00 and 20:00 UTC (10:00 and 15:00 New York) are one NY-17 day. 23:00 UTC Jan 31 (18:00 New York), 01:00 and 15:00 UTC
    # Feb 1 are one NY-17 day too, although the first of them is in the January file.
    write_month(c, "EURUSD", "2016-01", [utc(2016, 1, 29, 15), utc(2016, 1, 29, 20), utc(2016, 1, 31, 23)], [100_000, 100_100, 100_200], [100_002, 100_104, 100_204])
    write_month(c, "EURUSD", "2016-02", [utc(2016, 2, 1, 1), utc(2016, 2, 1, 15)], [100_300, 100_400], [100_306, 100_410])
    write_month(c, "EURUSD", "2016-03", [utc(2016, 3, 1, 12)], [100_500], [100_504])
    return c


def test_build_dayends_matches_the_whole_series_and_keeps_the_later_quote_of_a_split_day(curated: Path) -> None:
    from vektorix.backtest import trials

    months = ["2016-01", "2016-02"]
    de = ev.build_dayends(curated, "EURUSD", 1.0, months, ("2016-01", "2017-03"))
    ts, bid, ask, _ = trials.load_ticks(curated, "EURUSD", months)
    e_ts, e_bid, e_ask = mx.day_ends_from_ticks(ts, bid, ask, "ny17")
    # Jan 31 23:00 UTC (18:00 New York) and Feb 1 01:00 UTC belong to one New-York-17 day; the whole-series day end is Feb 1 15:00
    assert list(de.ts) == list(e_ts) and list(de.bid) == list(e_bid) and list(de.ask) == list(e_ask)
    assert len(de.ts) == 2 and de.ts[-1] == utc(2016, 2, 1, 15) and (de.first_month, de.last_month) == ("2016-01", "2016-02")
    assert 100_200 not in de.bid.tolist(), "the Jan 31 23:00 quote belongs to the day that ends in the February file"
    assert len(set(de.day.tolist())) == len(de.day)
    wide = ev.build_dayends(curated, "EURUSD", 1.5, months, ("2016-01", "2017-03"))
    assert wide.spread_mult == 1.5 and list(wide.ask - wide.bid) == [6, 15]  # spreads 4 and 10 points x 1.5


def test_dayends_cache_round_trips_and_names_by_multiplier(curated: Path, tmp_path: Path) -> None:
    de = ev.build_dayends(curated, "EURUSD", 1.5, ["2016-01"], ("2016-01", "2016-06"))
    path = ev.dayends_path(tmp_path, "EURUSD", 1.5)
    assert path.name == "EURUSD_x15.npz" and ev.dayends_path(tmp_path, "XAUUSD", 1.0).name == "XAUUSD_x10.npz"
    sha = ev.save_dayends(path, de)
    back = ev.load_dayends(path)
    assert back.sha256 == sha and back.symbol == "EURUSD" and back.spread_mult == 1.5
    assert list(back.ts) == list(de.ts) and list(back.day) == list(de.day) and (back.first_month, back.last_month) == ("2016-01", "2016-01")
    with pytest.raises(ValueError, match=r"multiple of 0.1"):
        ev.mult_tag(1.25)


def test_build_dayends_refuses_months_outside_the_window_before_reading_anything(curated: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from vektorix.backtest import trials

    calls: list[Any] = []
    monkeypatch.setattr(trials, "load_ticks", lambda *a, **k: calls.append(a))
    with pytest.raises(PermissionError, match="outside the window"):
        ev.build_dayends(curated, "EURUSD", 1.0, ["2016-01", "2016-02", "2016-03"], ("2016-01", "2016-02"))
    with pytest.raises(PermissionError):
        ev.build_dayends(curated, "EURUSD", 1.0, ["2015-12", "2016-01"], ("2016-01", "2016-02"))
    with pytest.raises(ValueError, match="contiguous"):
        ev.build_dayends(curated, "EURUSD", 1.0, ["2016-01", "2016-03"], ("2016-01", "2016-06"))
    with pytest.raises(ValueError, match="YYYY-MM"):
        ev.build_dayends(curated, "EURUSD", 1.0, ["2016-1"], ("2016-01", "2016-06"))
    assert calls == [], "no tick file may be opened when the request is refused"


def test_dayends_cli_requires_the_window_bounds(curated: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ns = is_evaluate.argparse.Namespace(curated=str(curated), root=str(tmp_path / "res"), months="2016-01:2016-03", window_first="2016-01",
                                        window_last="2016-02", symbols="EURUSD", mults="1.0")
    with pytest.raises(PermissionError):
        is_evaluate.cmd_dayends(ns)
    ns.window_last = "2016-03"
    assert is_evaluate.cmd_dayends(ns) == 0 and (tmp_path / "res" / "dayends" / "EURUSD_x10.npz").exists()
    assert "day ends" in capsys.readouterr().out
    import sys

    with pytest.raises(SystemExit):  # argparse: --window-first and --window-last are required
        old = sys.argv
        sys.argv = ["is_evaluate.py", "dayends", "--curated", str(curated), "--root", str(tmp_path), "--months", "2016-01:2016-02", "--symbols", "EURUSD"]
        try:
            is_evaluate.main()
        finally:
            sys.argv = old
