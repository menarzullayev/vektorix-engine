"""W1 calibration of m (scripts/calibrate_w1.py): B1 demo mode, nominal fallback, merge, mandatory output fields.

D-114 rules under test: a FINAL m only from a snapshot with cumulative weight W >= 5 (the W = 1 snapshots only check consistency), the
x3 night checked against an ordinary night, the rounding band per instrument, swap-free -> fallback (no TypeError), per-instrument
mode / demo_confirmed / reason in the merged file.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import pytest

from tests.unit import _family_synth as fs
from vektorix.backtest import w1_calibration as wc
from vektorix.backtest import w1_swap

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "calibrate_w1.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("calibrate_w1_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["calibrate_w1_script"] = mod
    spec.loader.exec_module(mod)
    return mod


cli = _load()
SERVER_OFFSET = timedelta(hours=3)  # the terminal server clock is GMT+3 in these synthetic files
OPEN = datetime(2026, 11, 16, 5, 0, tzinfo=UTC)  # Monday; the rollover is 22:00 UTC (17:00 New York, winter time)
MON, TUE, WED = (OPEN + timedelta(days=d, hours=2) for d in (1, 2, 3))  # 07:00 UTC after the Monday / Tuesday / Wednesday rollover
# cumulative weight: Tue 07:00 -> Mon rollover = 1; Wed 07:00 -> + Tue = 2; Thu 07:00 -> + Wed x3 = 5
W_AT = {MON: 1, TUE: 2, WED: 5}


def stamp(t: datetime) -> str:
    return (t + SERVER_OFFSET).strftime("%Y.%m.%d %H:%M:%S")


def write_open(path: Path, when: datetime, prices: dict[str, tuple[float, float]], volume: float = 5.0) -> Path:
    rows = ["server_time,kind,a,b,c,d,e,f",
            f"{stamp(when)},INFO,Exness-MT5Trial15,action=open,connected=1,trade_allowed=1,gmt={when.strftime('%Y%m%d_%H%M%S')},"]
    for sym, (buy, sell) in prices.items():
        rows.append(f"{stamp(when)},OPEN,{sym},ORDER_TYPE_BUY,{volume:.2f},{buy},10009,sent")
        rows.append(f"{stamp(when)},OPEN,{sym},ORDER_TYPE_SELL,{volume:.2f},{sell},10009,sent")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def write_snapshot(path: Path, when: datetime, opened: datetime, swaps: dict[tuple[str, str], float], volume: float = 5.0) -> Path:
    rows = ["server_time,kind,a,b,c,d,e,f",
            f"{stamp(when)},INFO,Exness-MT5Trial15,action=snapshot,connected=1,trade_allowed=1,gmt={when.strftime('%Y%m%d_%H%M%S')},"]
    for (sym, direction), swap in swaps.items():
        kind = "POSITION_TYPE_BUY" if direction == "long" else "POSITION_TYPE_SELL"
        rows.append(f"{stamp(when)},POSITION,{sym},{kind},{volume:.2f},{stamp(opened)},swap={swap:.2f},profit=-0.30")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def swaps_for(m: float, price: float, volume: float, rb: float, rq: float, weight: int, contract: float = 100_000.0) -> tuple[float, float]:
    nominal = price * volume * contract
    return (round(nominal * (rb - rq - m) / 360 * weight, 2), round(nominal * (rq - rb - m) / 360 * weight, 2))


def series(tmp: Path, m_by_weight: dict[int, float], times: list[datetime], symbol: str = "EURUSD", price: float = 1.10, volume: float = 5.0,
           rb: float = -0.0050, rq: float = 0.0388) -> list[wc.Observation]:
    """Snapshots at ``times`` (cumulative weights from ``W_AT``), the swaps generated with ``m_by_weight[W]`` (so a test can plant an error)."""
    op = write_open(tmp / "open.csv", OPEN, {symbol: (price, price)}, volume)
    snaps = []
    for i, t in enumerate(times):
        w = W_AT[t]
        long_, short = swaps_for(m_by_weight[w], price, volume, rb, rq, w, 100.0 if symbol == "XAUUSD" else 100_000.0)
        snaps.append(write_snapshot(tmp / f"s{i}.csv", t, OPEN, {(symbol, "long"): long_, (symbol, "short"): short}, volume))
    return wc.observations_from_files(op, snaps)


# ---------------------------------------------------------------------------------------------------------------- parsing and weights


def test_the_swaptest_format_is_parsed_with_the_clock_offset_of_its_own_info_row(tmp_path: Path) -> None:
    op = write_open(tmp_path / "open.csv", OPEN, {"EURUSD": (1.10141, 1.10135)})
    snap = write_snapshot(tmp_path / "snap.csv", MON, OPEN, {("EURUSD", "long"): -0.15, ("EURUSD", "short"): -0.01})
    info = wc.parse_swaptest_csv(snap)
    assert info["offset_ms"] == 3 * 3_600_000 and len(info["positions"]) == 2
    assert info["positions"][0]["open_ms"] == int(OPEN.timestamp() * 1000)  # server time shifted back to UTC
    obs = wc.observations_from_files(op, [snap])
    assert {(o.symbol, o.direction, o.entry_price) for o in obs} == {("EURUSD", "long", 1.10141), ("EURUSD", "short", 1.10135)}
    assert wc.weight_crossed(obs[0].open_ms, obs[0].measured_ms) == 1


def test_an_open_row_must_be_a_filled_order(tmp_path: Path) -> None:
    for bad in ("EURUSD,ORDER_TYPE_BUY,5.00,1.1,10006,sent", "EURUSD,ORDER_TYPE_BUY,5.00,1.1,10009,failed 4756", "EURUSD,ORDER_TYPE_BUY,5.00,0.0,10009,sent"):
        f = tmp_path / "o.csv"
        f.write_text("server_time,kind,a,b,c,d,e,f\n2026.11.16 08:00:00,INFO,srv,action=open,connected=1,x,gmt=20261116_050000,\n"
                     f"2026.11.16 08:00:01,OPEN,{bad}\n", encoding="utf-8")
        with pytest.raises(wc.CalibrationError, match="not a filled order"):
            wc.parse_swaptest_csv(f)


def test_the_weight_boundary_counts_a_rollover_at_the_measuring_instant_but_not_at_the_opening() -> None:
    roll = int(datetime(2026, 11, 16, 22, 0, tzinfo=UTC).timestamp() * 1000)  # Monday 17:00 New York
    assert wc.weight_crossed(roll - 1, roll) == 1  # ``measured`` inclusive: open < r <= measured
    assert wc.weight_crossed(roll, roll + 3_600_000) == 0  # ``open`` exclusive
    assert wc.weight_crossed(roll - 3_600_000, roll - 1) == 0
    wed = int(datetime(2026, 11, 18, 22, 0, tzinfo=UTC).timestamp() * 1000)
    assert wc.weight_crossed(wed - 1, wed) == 3 and wc.night_kind(3) == "wednesday_x3" and wc.night_kind(1) == "ordinary"


# ---------------------------------------------------------------------------------------------------------------- B1 rules


def test_a_final_m_comes_from_the_w5_snapshot_and_not_from_an_average(tmp_path: Path) -> None:
    # the W = 1 snapshot carries a planted deviation (inside its wide band, outside the narrow W = 5 band): the result must be the W = 5 value
    obs = series(tmp_path, {1: 0.0116, 2: 0.0100, 5: 0.0100}, [MON, TUE, WED], volume=0.01)  # a real 0.01-lot demo position: wide bands
    per = wc.m_from_observations(obs)["EURUSD"]
    w5 = next(s for s in per["snapshots"] if s["weight"] == 5)
    assert per["demo_confirmed"] is True and per["weight_used"] == 5
    assert per["m"] == pytest.approx(w5["m"]) and per["m_min"] <= 0.01 <= per["m_max"]  # NOT the mean with the W = 1 / 2 estimates
    w1 = next(s for s in per["snapshots"] if s["weight"] == 1)
    assert abs(w1["m"] - per["m"]) > 0.0008  # the W = 1 estimate really is further away than the final one
    assert per["m_min"] < per["m"] < per["m_max"] and all(c["ok"] for c in per["consistency_checks"])


def test_snapshots_with_fewer_rollovers_never_make_a_final_m(tmp_path: Path) -> None:
    per = wc.m_from_observations(series(tmp_path, {1: 0.01, 2: 0.01}, [MON, TUE]))["EURUSD"]  # only W = 1 and W = 2: Mon + Tue
    assert per["demo_confirmed"] is False and per["m"] is None and "cumulative weight 2 < 5" in per["reason"]
    assert per["m_candidate"] == pytest.approx(0.01, rel=0.05)  # shown, but not used
    only_one = wc.m_from_observations(series(tmp_path, {1: 0.01}, [MON]))["EURUSD"]  # a single night (audit 2.6): no m
    assert only_one["demo_confirmed"] is False and only_one["m"] is None and "cumulative weight 1 < 5" in only_one["reason"]


def test_the_w1_snapshot_must_agree_with_the_final_one_within_the_rounding_bands(tmp_path: Path) -> None:
    per = wc.m_from_observations(series(tmp_path, {1: 0.0500, 2: 0.0100, 5: 0.0100}, [MON, TUE, WED]))["EURUSD"]  # the W = 1 snapshot is far off
    assert per["demo_confirmed"] is False and "not consistent" in per["reason"] and per["m"] is None
    bad = [c for c in per["consistency_checks"] if not c["ok"]]
    assert bad and bad[0]["weight"] == 1 and bad[0]["diff_to_final"] == pytest.approx(0.04, abs=0.002)


def test_the_wednesday_x3_night_is_checked_against_an_ordinary_night(tmp_path: Path) -> None:
    good = wc.m_from_observations(series(tmp_path, {1: 0.01, 2: 0.01, 5: 0.01}, [MON, TUE, WED]))["EURUSD"]
    w3 = good["weight3_check"]
    assert w3["checkable"] is True and w3["ok"] is True and w3["m_ordinary_night"] == pytest.approx(0.01, rel=0.05)
    assert w3["m_wednesday_x3"] == pytest.approx(0.01, rel=0.05) and abs(w3["diff"]) < 0.001
    # a broker that books the Wednesday as one night only (swap at W = 5 is 3 nights short of the x3 rule)
    short = {1: 0.01, 2: 0.01}
    obs = series(tmp_path, {1: 0.01, 2: 0.01, 5: 0.01}, [MON, TUE, WED])
    cut = []
    for o in obs:
        if o.measured_ms == int(WED.timestamp() * 1000):  # only 1 + 1 + 1 nights of swap at W = 5 instead of 1 + 1 + 3
            o = wc.Observation(o.symbol, o.direction, o.volume_lots, o.entry_price, o.open_ms, o.measured_ms, round(o.swap_usd * 3 / 5, 2))
        cut.append(o)
    per = wc.m_from_observations(cut)["EURUSD"]
    assert short and per["weight3_check"]["checkable"] is True and per["weight3_check"]["ok"] is False
    assert per["demo_confirmed"] is False and "Wednesday x3" in per["reason"]
    not_checkable = wc.m_from_observations(series(tmp_path, {1: 0.01, 5: 0.01}, [MON, WED]))["EURUSD"]  # increments 1 and 4: no x3 night
    assert not_checkable["weight3_check"]["checkable"] is False and not_checkable["demo_confirmed"] is True


def test_the_rounding_band_of_a_001_lot_demo_position(tmp_path: Path) -> None:
    obs = series(tmp_path, {1: 0.0092, 2: 0.0092, 5: 0.0092}, [MON, TUE, WED], price=1.10138, volume=0.01)
    per = wc.m_from_observations(obs)["EURUSD"]
    n = 2 * 1.10138 * 0.01 * 100_000
    for s in per["snapshots"]:
        assert s["m_max"] - s["m"] == pytest.approx(0.01 * 360 / (n * s["weight"]))
    w1, w5 = per["snapshots"][0], per["snapshots"][2]
    assert (w1["m_max"] - w1["m"]) == pytest.approx(0.00163, abs=1e-4) and (w5["m_max"] - w5["m"]) == pytest.approx(0.00033, abs=1e-4)  # +-0.163 / +-0.033 pp
    assert per["swap_resolution_usd"] == 0.01


def test_a_negative_raw_m_inside_the_band_is_clamped_and_flagged_but_beyond_the_band_it_is_not_confirmed(tmp_path: Path) -> None:
    opened, measured = int(OPEN.timestamp() * 1000), int(WED.timestamp() * 1000)  # W = 5; swaps -0.02 + 0.03: a net CREDIT of one cent
    credit = [wc.Observation("EURUSD", "long", 0.01, 1.10, opened, measured, -0.02), wc.Observation("EURUSD", "short", 0.01, 1.10, opened, measured, 0.03)]
    near_zero = wc.m_from_observations(credit)["EURUSD"]
    assert near_zero["m_negative_raw"] is True and near_zero["m"] == 0.0 and near_zero["m_raw"] < 0.0 and near_zero["demo_confirmed"] is True
    far = wc.m_from_observations(series(tmp_path, {1: -0.05, 2: -0.05, 5: -0.05}, [MON, TUE, WED]))["EURUSD"]
    assert far["demo_confirmed"] is False and "negative beyond the rounding band" in far["reason"] and far["m"] is None


def test_swap_free_gives_no_m_and_says_so(tmp_path: Path) -> None:
    op = write_open(tmp_path / "open.csv", OPEN, {"XAUUSD": (3872.5, 3872.4)})
    snap = write_snapshot(tmp_path / "s.csv", WED, OPEN, {("XAUUSD", "long"): 0.0, ("XAUUSD", "short"): 0.0})
    per = wc.m_from_observations(wc.observations_from_files(op, [snap]))["XAUUSD"]
    assert per["swap_free_observed"] is True and per["m"] is None and per["demo_confirmed"] is False and "swap-free" in per["reason"]


def test_no_rollover_crossed_anywhere_is_an_error_not_a_zero(tmp_path: Path) -> None:
    op = write_open(tmp_path / "open.csv", OPEN, {"EURUSD": (1.10, 1.10)})
    snap = write_snapshot(tmp_path / "s.csv", OPEN + timedelta(hours=4), OPEN, {("EURUSD", "long"): 0.0, ("EURUSD", "short"): 0.0})
    with pytest.raises(wc.CalibrationError, match="crossed a rollover"):
        wc.m_from_observations(wc.observations_from_files(op, [snap]))


def test_one_instrument_without_a_rollover_does_not_stop_the_other(tmp_path: Path) -> None:
    obs = series(tmp_path, {1: 0.01, 2: 0.01, 5: 0.01}, [MON, TUE, WED])
    later = OPEN + timedelta(days=4, hours=22)
    extra = [wc.Observation("XAUUSD", d, 1.0, 3800.0, int(later.timestamp() * 1000), int(later.timestamp() * 1000) + 3_600_000, 0.0) for d in ("long", "short")]
    per = wc.m_from_observations([*obs, *extra])
    assert per["EURUSD"]["demo_confirmed"] is True and per["XAUUSD"]["status"] == "no_rollover" and per["XAUUSD"]["m"] is None


# ---------------------------------------------------------------------------------------------------------------- fallback


def test_fallback_m_from_the_nominal_swap_table() -> None:
    per = wc.m_from_nominal({"EURUSD": 1.10138, "GBPUSD": 1.30, "XAUUSD": 3872.459})
    assert per["EURUSD"]["m"] == pytest.approx(5.6 * 360 / (2 * 1e5 * 1.10138)) and per["EURUSD"]["m"] == pytest.approx(0.00915, abs=2e-5)
    assert per["GBPUSD"]["m"] == pytest.approx((1.3 + 1.4) * 360 / (2 * 1e5 * 1.30))
    assert per["XAUUSD"]["m"] == pytest.approx(471.7 * 360 / (2 * 1e3 * 3872.459)) and all(v["m"] >= 0 for v in per.values())
    with pytest.raises(wc.CalibrationError, match="no reference price"):
        wc.m_from_nominal({"EURUSD": 1.1})


def test_fallback_uses_the_policy_rates_only_as_a_diagnostic(tmp_path: Path) -> None:
    rates = w1_swap.PolicyRates.from_csv(fs.write_rates(tmp_path / "r.csv"))
    prices = {"EURUSD": 1.10138, "GBPUSD": 1.30, "XAUUSD": 3872.459}
    with_rates = wc.m_from_nominal(prices, rates=rates)
    plain = wc.m_from_nominal(prices)
    assert {k: v["m"] for k, v in with_rates.items()} == {k: v["m"] for k, v in plain.items()}  # the rates cancel in m
    assert with_rates["EURUSD"]["implied_m_long"] + with_rates["EURUSD"]["implied_m_short"] == pytest.approx(2 * with_rates["EURUSD"]["m"])


def write_spec_export(path: Path) -> Path:
    rows = ["retrieved_utc,server,company,scope,name,property,value"]
    for sym, bid, ask in (("EURUSD", "1.10213", "1.10227"), ("GBPUSD", "1.32096", "1.32123"), ("XAUUSD", "3872.10", "3872.50")):
        rows += [f'2026.11.15 21:28:24,srv,"Exness",symbol,{sym},last_tick_bid,"{bid}"', f'2026.11.15 21:28:24,srv,"Exness",symbol,{sym},last_tick_ask,"{ask}"',
                 f'2026.11.15 21:28:24,srv,"Exness",symbol,{sym},digits,"5"']
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_fallback_prefers_the_spec_export_quote_over_an_assumed_price(tmp_path: Path) -> None:
    spec = write_spec_export(tmp_path / "spec.csv")
    assert wc.spec_export_prices(spec)["GBPUSD"] == pytest.approx((1.32096 + 1.32123) / 2)
    op = write_open(tmp_path / "open.csv", OPEN, {"EURUSD": (1.10141, 1.10135)})
    out = tmp_path / "fb.json"
    assert cli.main(["fallback", "--account-type", "Exness demo, Pro terms", "--spec-export", str(spec), "--open", str(op), "--out", str(out)]) == 0
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert "last quote" in doc["reference_price_sources"]["GBPUSD"] and "last quote" in doc["reference_price_sources"]["EURUSD"]  # the spec export wins over --open
    assert doc["detail"]["GBPUSD"]["ref_price"] == pytest.approx(1.321095)
    assert doc["rates_csv_missing"] is True and doc["status"] == "PRELIMINARY_NOT_FINAL"
    bad = tmp_path / "nospec.csv"
    bad.write_text("retrieved_utc,server,company,scope,name,property,value\n", encoding="utf-8")
    with pytest.raises(wc.CalibrationError, match="no last_tick"):
        wc.spec_export_prices(bad)


# ---------------------------------------------------------------------------------------------------------------- merge


def fallback_doc(tmp: Path, rates: Path | None) -> dict[str, object]:
    spec = write_spec_export(tmp / "spec.csv")
    out = tmp / "fb.json"
    argv = ["fallback", "--account-type", "Exness demo, Pro terms", "--spec-export", str(spec), "--out", str(out)]
    cli.main([*argv, *(["--rates", str(rates)] if rates else [])])
    return json.loads(out.read_text(encoding="utf-8"))


def b1_doc(tmp: Path, per: dict[str, object], rates: Path | None) -> dict[str, object]:
    sha = None if rates is None else w1_swap.PolicyRates.from_csv(rates).sha256
    obs = [wc.Observation("EURUSD", "long", 5.0, 1.1, 0, 5 * 3_600_000, 0.0)]
    return wc.build_demo_output(per, obs, "Exness demo, Pro terms", sha)


def test_merge_takes_b1_where_confirmed_and_the_fallback_elsewhere_with_a_mode_per_instrument(tmp_path: Path) -> None:
    rates = fs.write_rates(tmp_path / "rates.csv")
    per = wc.m_from_observations(series(tmp_path, {1: 0.01, 2: 0.01, 5: 0.01}, [MON, TUE, WED]))  # EURUSD only
    doc = wc.merge_outputs(b1_doc(tmp_path, per, rates), fallback_doc(tmp_path, rates))
    d = doc["instrument_details"]
    assert doc["status"] == "FINAL" and doc["mode"] == "merged" and doc["not_final_reasons"] == []
    assert d["EURUSD"]["mode"] == "demo_b1" and d["EURUSD"]["demo_confirmed"] is True and d["EURUSD"]["m"] == pytest.approx(0.01, rel=0.01)
    assert d["GBPUSD"]["mode"] == "nominal_fallback" and d["GBPUSD"]["demo_confirmed"] is False and "not measured" in d["GBPUSD"]["reason"]
    assert d["XAUUSD"]["mode"] == "nominal_fallback" and d["XAUUSD"]["swap_free_observed"] is False
    assert doc["m"] == {k: v["m"] for k, v in d.items()}


def test_merge_with_a_swap_free_instrument_is_final_and_uses_the_fallback_for_it(tmp_path: Path) -> None:
    rates = fs.write_rates(tmp_path / "rates.csv")
    eur = wc.m_from_observations(series(tmp_path, {1: 0.01, 2: 0.01, 5: 0.01}, [MON, TUE, WED]))["EURUSD"]
    op = write_open(tmp_path / "ox.csv", OPEN, {"XAUUSD": (3872.5, 3872.4)})
    xau = wc.m_from_observations(wc.observations_from_files(op, [write_snapshot(tmp_path / "sx.csv", WED, OPEN, {("XAUUSD", "long"): 0.0, ("XAUUSD", "short"): 0.0})]))
    doc = wc.merge_outputs(b1_doc(tmp_path, {"EURUSD": eur, "XAUUSD": xau["XAUUSD"]}, rates), fallback_doc(tmp_path, rates))
    x = doc["instrument_details"]["XAUUSD"]
    assert doc["status"] == "FINAL" and x["mode"] == "nominal_fallback" and x["swap_free_observed"] is True and x["m"] > 0
    assert "swap-free" in x["reason"]
    m_file = tmp_path / "m.json"
    m_file.write_text(json.dumps(doc), encoding="utf-8")
    m, meta = w1_swap.load_m_file(m_file)  # no TypeError, and the source of every instrument is recorded
    assert m["XAUUSD"] == x["m"] and meta["status"] == "FINAL" and meta["instrument_modes"] == {"EURUSD": "demo_b1", "GBPUSD": "nominal_fallback", "XAUUSD": "nominal_fallback"}
    assert meta["demo_confirmed"] == {"EURUSD": True, "GBPUSD": False, "XAUUSD": False}


def test_merge_stays_preliminary_when_b1_measured_an_instrument_but_could_not_confirm_it(tmp_path: Path) -> None:
    rates = fs.write_rates(tmp_path / "rates.csv")
    eur = wc.m_from_observations(series(tmp_path, {1: 0.01, 2: 0.01, 5: 0.01}, [MON, TUE, WED]))["EURUSD"]
    xau = wc.m_from_observations(series(tmp_path, {1: 0.02}, [MON], symbol="XAUUSD", price=3800.0, volume=1.0))["XAUUSD"]  # W = 1 only
    doc = wc.merge_outputs(b1_doc(tmp_path, {"EURUSD": eur, "XAUUSD": xau}, rates), fallback_doc(tmp_path, rates))
    assert doc["status"] == "PRELIMINARY_NOT_FINAL" and any("XAUUSD" in r and "not confirmed" in r for r in doc["not_final_reasons"])
    assert doc["instrument_details"]["XAUUSD"]["mode"] == "nominal_fallback" and "cumulative weight 1 < 5" in doc["instrument_details"]["XAUUSD"]["reason"]


def test_merge_is_preliminary_when_nothing_was_confirmed_or_the_rate_tables_differ(tmp_path: Path) -> None:
    rates = fs.write_rates(tmp_path / "rates.csv")
    other = tmp_path / "other.csv"
    other.write_text(rates.read_text(encoding="utf-8") + "FED,2017-06-14,2017-06-15,1.00,1.25,,synthetic\n", encoding="utf-8")
    eur = wc.m_from_observations(series(tmp_path, {1: 0.01, 2: 0.01, 5: 0.01}, [MON, TUE, WED]))["EURUSD"]
    doc = wc.merge_outputs(b1_doc(tmp_path, {"EURUSD": eur}, other), fallback_doc(tmp_path, rates))
    assert doc["status"] == "PRELIMINARY_NOT_FINAL" and any("different policy-rate tables" in r for r in doc["not_final_reasons"])
    none_confirmed = wc.m_from_observations(series(tmp_path, {1: 0.01}, [MON]))
    doc2 = wc.merge_outputs(b1_doc(tmp_path, none_confirmed, rates), fallback_doc(tmp_path, rates))
    assert doc2["status"] == "PRELIMINARY_NOT_FINAL" and any("confirmed no instrument" in r for r in doc2["not_final_reasons"])
    missing_sha = wc.merge_outputs(b1_doc(tmp_path, {"EURUSD": eur}, None), fallback_doc(tmp_path, rates))
    assert missing_sha["status"] == "PRELIMINARY_NOT_FINAL"


def test_merge_refuses_wrong_inputs(tmp_path: Path) -> None:
    rates = fs.write_rates(tmp_path / "rates.csv")
    fb = fallback_doc(tmp_path, rates)
    with pytest.raises(wc.CalibrationError, match="demo_b1 document and a nominal_fallback"):
        wc.merge_outputs(fb, fb)
    eur = wc.m_from_observations(series(tmp_path, {1: 0.01, 2: 0.01, 5: 0.01}, [MON, TUE, WED]))["EURUSD"]
    b1 = b1_doc(tmp_path, {"EURUSD": eur}, rates)
    b1["account_type"] = "another account"
    with pytest.raises(wc.CalibrationError, match="account types differ"):
        wc.merge_outputs(b1, fb)


def test_merge_cli_and_load_of_a_b1_file_with_a_null_m(tmp_path: Path) -> None:
    rates = fs.write_rates(tmp_path / "rates.csv")
    op = write_open(tmp_path / "open.csv", OPEN, {"EURUSD": (1.10, 1.10), "XAUUSD": (3800.0, 3800.0)})
    snaps = []
    for i, t in enumerate([MON, TUE, WED]):
        long_, short = swaps_for(0.01, 1.10, 5.0, -0.005, 0.0388, W_AT[t])
        snaps.append(write_snapshot(tmp_path / f"s{i}.csv", t, OPEN, {("EURUSD", "long"): long_, ("EURUSD", "short"): short,
                                                                    ("XAUUSD", "long"): 0.0, ("XAUUSD", "short"): 0.0}))  # gold: swap-free on this account
    b1 = tmp_path / "b1.json"
    argv = ["b1", "--account-type", "Exness demo, Pro terms", "--open", str(op), "--rates", str(rates), "--out", str(b1)]
    for s in snaps:
        argv += ["--snapshot", str(s)]
    assert cli.main(argv) == 0
    fb = tmp_path / "fb.json"
    assert cli.main(["fallback", "--account-type", "Exness demo, Pro terms", "--spec-export", str(write_spec_export(tmp_path / "spec.csv")), "--rates", str(rates),
                     "--out", str(fb)]) == 0
    merged = tmp_path / "merged.json"
    assert cli.main(["merge", "--b1", str(b1), "--fallback", str(fb), "--out", str(merged)]) == 0
    doc = json.loads(merged.read_text(encoding="utf-8"))
    assert doc["status"] == "FINAL" and doc["inputs"]["b1_sha256"] and doc["inputs"]["fallback_file"] == "fb.json"
    assert doc["instrument_details"]["XAUUSD"]["swap_free_observed"] is True
    assert w1_swap.load_m_file(merged)[0]["XAUUSD"] > 0  # the merged file loads
    with pytest.raises(ValueError, match=r"m is null.*merge it with a fallback"):  # the b1 file alone has m = null for the swap-free instrument
        w1_swap.load_m_file(b1)
    with pytest.raises(SystemExit):
        cli.main(["merge", "--b1", str(b1), "--fallback", str(fb)])  # --out is mandatory: nothing is written to a default path


# ---------------------------------------------------------------------------------------------------------------- mandatory fields


def good() -> dict[str, object]:
    per = wc.m_from_nominal({"EURUSD": 1.1, "GBPUSD": 1.3, "XAUUSD": 3800.0})
    return wc.build_fallback_output(per, "Exness demo, Pro terms", None, {})


@pytest.mark.parametrize("key", list(wc.REQUIRED))
def test_a_document_without_a_mandatory_field_is_refused(key: str) -> None:
    doc = good()
    del doc[key]
    with pytest.raises(wc.CalibrationError, match="incomplete"):
        wc.validate_output(doc)


@pytest.mark.parametrize("key", ["account_type", "instruments", "directions", "measured_at_utc", "note_not_historical"])
def test_an_empty_mandatory_field_is_refused(key: str) -> None:
    doc = good()
    doc[key] = "" if isinstance(doc[key], str) else []
    with pytest.raises(wc.CalibrationError, match="incomplete"):
        wc.validate_output(doc)


def test_a_merged_document_needs_mode_confirmation_and_reason_per_instrument(tmp_path: Path) -> None:
    rates = fs.write_rates(tmp_path / "rates.csv")
    eur = wc.m_from_observations(series(tmp_path, {1: 0.01, 2: 0.01, 5: 0.01}, [MON, TUE, WED]))["EURUSD"]
    doc = wc.merge_outputs(b1_doc(tmp_path, {"EURUSD": eur}, rates), fallback_doc(tmp_path, rates))
    for field in ("mode", "demo_confirmed", "reason", "m"):
        broken = json.loads(json.dumps(doc))
        del broken["instrument_details"]["GBPUSD"][field]
        with pytest.raises(wc.CalibrationError, match="without mode"):
            wc.validate_output(broken)
    no_hash = json.loads(json.dumps(doc))
    no_hash["rates_csv_sha256"] = None
    with pytest.raises(wc.CalibrationError, match="needs the policy-rate table hash"):
        wc.validate_output(no_hash)


def test_builders_refuse_an_empty_account_type_and_the_cli_requires_it() -> None:
    per = wc.m_from_nominal({"EURUSD": 1.1, "GBPUSD": 1.3, "XAUUSD": 3800.0})
    with pytest.raises(wc.CalibrationError, match="incomplete"):
        wc.build_fallback_output(per, "", None, {})
    with pytest.raises(SystemExit):
        cli.main(["fallback", "--ref-price", "EURUSD=1.1", "--out", "x.json"])  # --account-type is required
    doc = good()
    doc["m"] = {**doc["m"], "EURUSD": -0.1}  # type: ignore[dict-item]
    with pytest.raises(wc.CalibrationError, match="negative"):
        wc.validate_output(doc)


def test_the_swaptest_parser_refuses_a_file_that_is_not_a_swaptest_output(tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(wc.CalibrationError, match="not a SwapTest output"):
        wc.parse_swaptest_csv(bad)
    nogmt = tmp_path / "nogmt.csv"
    nogmt.write_text("server_time,kind,a,b,c,d,e,f\n2026.11.16 04:30:35,INFO,srv,action=open,connected=1,x,y,\n", encoding="utf-8")
    with pytest.raises(wc.CalibrationError, match="no gmt stamp"):
        wc.parse_swaptest_csv(nogmt)
