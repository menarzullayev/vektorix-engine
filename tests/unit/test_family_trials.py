"""Wave-2 run library (vektorix.backtest.family_trials): registry, window guard, warm-up count, pure execution, row builders."""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from tests.unit import _family_synth as fs
from vektorix.backtest import costs as cost_model
from vektorix.backtest import family_trials as ft
from vektorix.backtest import metrics as mx

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import trial_run

# ---------------------------------------------------------------------------------------------------------------- registry


def test_registry_has_36_unique_ids_and_the_documented_example() -> None:
    reg = ft.build_registry()
    ids = [t["id"] for t in reg["trials"]]
    assert len(ids) == len(set(ids)) == reg["trial_count"] == 36
    assert "F2-EURUSD-k1.0" in ids
    assert {t["strategy"] for t in reg["trials"]} == set(ft.FAMILIES)
    for family in ft.FAMILIES:
        for symbol in ft.SYMBOLS:
            mine = [t for t in reg["trials"] if t["strategy"] == family and t["instrument"] == symbol]
            assert [t["variant"]["value"] for t in mine] == list(ft.VARIANTS[family])
    assert all(t["status"] == "DRAFT" and t["spec"] and t["param_hash"] for t in reg["trials"])


def test_registry_is_deterministic_and_round_trips(tmp_path: Path) -> None:
    assert json.dumps(ft.build_registry()) == json.dumps(ft.build_registry())
    path = tmp_path / "r.json"
    path.write_text(json.dumps(ft.build_registry()), encoding="utf-8")
    assert len(ft.load_registry_v3(path)) == 36


def test_registry_loader_refuses_a_wrong_count_a_duplicate_and_a_tampered_id(tmp_path: Path) -> None:
    base = ft.build_registry()
    bad_count = {**base, "trial_count": 35}
    dup = {**base, "trials": [*base["trials"], base["trials"][0]], "trial_count": 37}
    tampered = json.loads(json.dumps(base))
    tampered["trials"][0]["id"] = "F1-EURUSD-tp9"
    for name, data in (("count", bad_count), ("dup", dup), ("id", tampered)):
        path = tmp_path / f"{name}.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        with pytest.raises(ValueError, match=r"count|unique|canonical"):
            ft.load_registry_v3(path)


@pytest.mark.parametrize(("family", "symbol", "value"),
                         [("F5", "EURUSD", "1"), ("F1", "USDJPY", "1"), ("F4", "EURUSD", "30"), ("F2", "EURUSD", "1")])
def test_trial_id_refuses_unregistered_values(family: str, symbol: str, value: str) -> None:
    with pytest.raises(ValueError, match=r"unknown|not one of"):
        ft.trial_id(family, symbol, value)


# ---------------------------------------------------------------------------------------------------------------- window guard


def test_tierb_is_the_default_and_needs_no_flag() -> None:
    plan = ft.plan_window("tierb")
    assert (plan.first, plan.last, len(plan.months), plan.trade_from_month) == ("2016-01", "2017-03", 15, None)
    assert ft.plan_window("tierb", "2016-07:2016-09").months == ("2016-07", "2016-08", "2016-09")


def test_is_window_is_refused_without_the_flag() -> None:
    with pytest.raises(PermissionError, match="--allow-is"):
        ft.plan_window("is")
    with pytest.raises(PermissionError, match="--allow-is"):
        ft.plan_window("is", "2017-03:2017-05", allow_is=False)


def test_is_window_with_the_flag_trades_from_2017_04_and_loads_warmup() -> None:
    plan = ft.plan_window("is", allow_is=True)
    assert (plan.first, plan.last, plan.trade_from_month, len(plan.months)) == ("2016-10", "2021-12", "2017-04", 63)


@pytest.mark.parametrize("window", ["tierb", "is"])
@pytest.mark.parametrize("flag", [False, True])
@pytest.mark.parametrize("months", ["2022-01:2022-01", "2021-12:2022-01", "2022-01:2024-12", "2025-01:2026-10", "2016-01:2026-10",
                                    "2030-05:2030-06"])
def test_oos_and_holdout_months_are_refused_unconditionally(window: str, flag: bool, months: str) -> None:
    with pytest.raises(PermissionError, match="OOS / hold-out"):
        ft.plan_window(window, months, allow_is=flag)


@pytest.mark.parametrize("months", ["2017-04:2017-04", "2016-12:2017-04", "2015-12:2016-02", "2016-01:2021-12"])
def test_tierb_refuses_months_outside_2016_01_to_2017_03(months: str) -> None:
    with pytest.raises(PermissionError, match="outside tier B"):
        ft.plan_window("tierb", months, allow_is=True)


@pytest.mark.parametrize(("months", "match"), [("2016-09:2017-05", "outside the IS data"), ("2017-05:2017-06", "first trading month"),
                                               ("2016-10:2017-03", "first trading month"), ("2021-01:2021-12", "first trading month")])
def test_is_months_must_hold_the_warmup_data_and_the_first_trading_month(months: str, match: str) -> None:
    with pytest.raises(PermissionError, match=match):
        ft.plan_window("is", months, allow_is=True)


@pytest.mark.parametrize(("window", "months"), [("everything", None), ("oos", None), ("tierb", "2016-5:2016-06"), ("tierb", "2016-06"),
                                                ("tierb", "2016-09:2016-06"), ("tierb", "abcd-ef:2016-06")])
def test_unknown_windows_and_malformed_months_are_refused(window: str, months: str | None) -> None:
    with pytest.raises(PermissionError, match="REFUSED"):
        ft.plan_window(window, months)


def test_month_start_ms() -> None:
    assert ft.month_start_ms("2017-04") == 1_491_004_800_000
    with pytest.raises(ValueError, match="YYYY-MM"):
        ft.month_start_ms("2017-4")


# ---------------------------------------------------------------------------------------------------------------- warm-up


def test_required_warmup_bars() -> None:
    assert [ft.required_warmup_bars("F4", v) for v in ("10", "20", "60")] == [21, 21, 61]
    assert ft.required_warmup_bars("F2", "1.0") == ft.required_warmup_bars("F3", "1.5") == 20
    assert ft.required_warmup_bars("F1", "1") == 1


def test_warmup_bars_counts_table_days_with_ticks_that_close_before_the_first_trading_instant() -> None:
    sc = fs.scenario("F4", date(2016, 7, 4))
    windows = sc.windows
    cut = int(windows[24].rollover_ms)  # the rollover of the 25th table day
    assert ft.warmup_bars_available(sc.ts, windows, cut) == 25
    assert ft.warmup_bars_available(sc.ts, windows, cut - 1) == 24
    assert ft.warmup_bars_available(sc.ts, windows, int(sc.ts[0]) - 1) == 0
    holey = np.concatenate([sc.ts[sc.ts <= windows[2].rollover_ms], sc.ts[sc.ts > windows[3].rollover_ms]])  # day index 3 has no tick
    assert ft.warmup_bars_available(holey, windows, int(windows[5].rollover_ms)) == 5


# ---------------------------------------------------------------------------------------------------------------- execution


@pytest.mark.parametrize(("family", "value"), [("F1", "1"), ("F1", "none"), ("F2", "0.5"), ("F3", "1.0"), ("F4", "10")])
def test_execute_gives_a_reconciled_trade_list_and_day_end_equity(family: str, value: str) -> None:
    sc = fs.scenario(family, date(2016, 7, 4))
    symbol = "XAUUSD" if sc.spec.digits == 3 else "EURUSD"

    def go() -> ft.Execution:
        return ft.execute(family, symbol, value, sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), sc.spec.digits, sc.windows, None,
                          "SS06A", "SWAPCUR")

    exe = go()
    trades = ft.trades_of(exe.log, symbol, sc.spec.digits)
    assert len(trades) > 0
    times, weights = cost_model.rollovers(exe.first_ms, exe.last_ms)
    model = cost_model.Costs(cost_model.scenario("SS06A", "SWAPCUR", symbol), times, weights)
    rec = ft.reconcile_family(trades, model)
    assert rec.ok and rec.n_trades == len(trades)
    limit_exits = sum(1 for t in trades if ft.is_limit_exit(t.exit_reason))
    # metrics.reconcile (frozen, wave 1) expects a slip on every fill, so it counts each target fill as a mismatch
    assert mx.reconcile(trades, model).model_mismatches == limit_exits
    eq = ft.equity_rows(trades, exe, sc.spec.digits, symbol, 10_000.0, None)
    assert len(eq) > 20 and all(len(r) == len(ft.EQUITY_COLUMNS) for r in eq)
    assert [r[0] for r in eq] == sorted({r[0] for r in eq})
    again = go()
    first = ft.combined_sha256(ft.rows(exe.log.events), ft.rows(exe.log.days), ft.rows(exe.log.costs))
    assert first == ft.combined_sha256(ft.rows(again.log.events), ft.rows(again.log.days), ft.rows(again.log.costs))
    assert len(ft.trade_rows(trades)[0]) == len(ft.TRADE_COLUMNS)


def test_equity_rows_drop_days_before_the_first_trading_instant() -> None:
    sc = fs.scenario("F1", date(2016, 7, 4))
    exe = ft.execute("F1", "EURUSD", "1", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "SWAPCUR")
    trades = ft.trades_of(exe.log, "EURUSD", 5)
    all_days = ft.equity_rows(trades, exe, 5, "EURUSD", 10_000.0, None)
    cut = all_days[10][0]
    later = ft.equity_rows(trades, exe, 5, "EURUSD", 10_000.0, cut)
    assert [r[0] for r in later] == [r[0] for r in all_days[10:]]


def test_execute_refuses_unregistered_variants_and_cost_names() -> None:
    sc = fs.scenario("F1", date(2016, 7, 4))
    with pytest.raises(ValueError, match="not one of"):
        ft.execute("F1", "EURUSD", "3", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "SWAPCUR")
    with pytest.raises(ValueError, match="unknown scenario"):
        ft.execute("F1", "EURUSD", "1", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "S3", "SWAPCUR")


def test_event_counts_g9_boundary_in_the_log_summary() -> None:
    class Log:
        events = [(0, 0, "ENTRY", "L", 1, 0, 1, "SIGNAL")] * 100 + [(0, 0, "EXIT", "L", 1, 0, 1, "DATA_DEFECT")] * 2

    assert ft.event_counts(Log)["g9"] == {"entries": 100, "data_defect_exits": 2, "share": "2/100", "unexplained": False}
    Log.events = [*Log.events, (0, 0, "EXIT", "L", 1, 0, 1, "TP_DATA_DEFECT")]
    got = ft.event_counts(Log)["g9"]
    assert got["data_defect_exits"] == 3 and got["unexplained"] is True


def test_f1_gets_the_raw_ask_for_its_long_trigger_and_no_other_family_does(monkeypatch: pytest.MonkeyPatch) -> None:
    from vektorix.backtest import f1_reference as f1
    from vektorix.backtest import f2_reference as f2

    seen: dict[str, dict[str, object]] = {}

    def spy(name, real):  # type: ignore[no-untyped-def]
        def wrapper(*a, **k):  # type: ignore[no-untyped-def]
            seen[name] = {"kw": dict(k), "ask": a[2].copy()}
            return real(*a, **k)

        return wrapper

    monkeypatch.setattr(f1, "run", spy("F1", f1.run))
    monkeypatch.setattr(f2, "run", spy("F2", f2.run))
    s1, s2 = fs.scenario("F1", date(2016, 7, 4)), fs.scenario("F2", date(2016, 7, 4))
    ft.execute("F1", "EURUSD", "1", s1.ts.copy(), s1.bid.copy(), s1.ask.copy(), 5, s1.windows, None, "SS06A", "SWAPCUR")
    ft.execute("F2", "EURUSD", "1.0", s2.ts.copy(), s2.bid.copy(), s2.ask.copy(), 5, s2.windows, None, "SS06A", "SWAPCUR")
    assert "signal_ask" in seen["F1"]["kw"] and "signal_ask" not in seen["F2"]["kw"]
    assert (seen["F1"]["kw"]["signal_ask"] == s1.ask).all()  # type: ignore[attr-defined]  # raw, not the stressed quotes
    assert (seen["F1"]["ask"] > s1.ask).any()  # type: ignore[attr-defined]  # the execution ask was widened


def test_the_g9_count_agrees_with_the_single_implementation_of_f2_reference() -> None:
    from vektorix.backtest import f2_reference as f2

    class Log:
        events = [(0, 0, "ENTRY", "L", 1, 0, 1, "SIGNAL")] * 50 + [(0, 0, "EXIT", "L", 1, 0, 1, "TP_DATA_DEFECT")] * 2

    one = f2.g9_data_defects(Log, ft.DATA_DEFECT_REASONS)  # type: ignore[arg-type]
    mine = ft.event_counts(Log)["g9"]
    assert one == mine and mine["unexplained"] is True


# ---------------------------------------------------------------------------------------------------------------- formatting


def test_cell_and_rows_are_the_text_of_trial_run() -> None:
    sample = [(1, 2.5, "x", None, float("nan")), (1e-7, -3.0, "SL", 7, 0.1 + 0.2)]
    assert ft.rows(sample) == trial_run.rows(sample)
    for v in (1, 2.5, "a", None, float("nan")):
        assert ft.cell(v) == trial_run.cell(v)
