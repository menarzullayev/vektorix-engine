"""G-stress (G50 / G90 / G99 / GMAX): a one-tick transformation of the quotes at the opening of a market closure.

Reference: research/WEEKEND_GAP_STRESS_PROTOCOL.md section 3 (the examples of the protocol are tests here).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from tests.unit import _family_synth as fs
from vektorix.backtest import family_trials as ft
from vektorix.backtest import gap_stress as gs

HOUR = 3_600_000
EUR_G90 = 214


def ticks(mid_before: int, mid_open: int, spread: int = 10, gap_ms: int = 60 * HOUR, n_before: int = 5, n_after: int = 5):
    """EURUSD-like ticks: a quiet stretch at ``mid_before``, a closure of ``gap_ms``, then ticks at ``mid_open``."""
    t0 = 1_480_000_000_000
    ts = np.array([t0 + i * 60_000 for i in range(n_before)] + [t0 + (n_before - 1) * 60_000 + gap_ms + i * 60_000 for i in range(n_after)], dtype=np.int64)
    mid = np.array([mid_before] * n_before + [mid_open] * n_after, dtype=np.int64)
    bid = mid - spread // 2
    return ts, bid, bid + spread, (int(ts[n_before - 1]), int(ts[n_before]))


def shifted(mid_before: int, mid_open: int, delta: int = EUR_G90):
    ts, bid, ask, closure = ticks(mid_before, mid_open)
    raw_bid, raw_ask = bid.copy(), ask.copy()
    res = gs.compute_shifts(ts, bid, ask, [closure], delta)
    gs.apply_shifts(bid, ask, res.shifts)
    return ts, raw_bid, raw_ask, bid, ask, res.shifts, res.missing


def long_move(raw_bid: np.ndarray, bid: np.ndarray) -> int:
    """Move against a long at the opening: bid before the closure minus the (stressed) opening bid."""
    return int(raw_bid[4] - bid[5])


def short_move(raw_ask: np.ndarray, ask: np.ndarray) -> int:
    return int(ask[5] - raw_ask[4])


# ---------------------------------------------------------------------------------------------------------------- constants


def test_deltas_are_the_numbers_of_the_protocol() -> None:
    assert gs.GAP_DELTAS == {
        "G50": {"EURUSD": 45, "GBPUSD": 80, "XAUUSD": 976},
        "G90": {"EURUSD": 214, "GBPUSD": 266, "XAUUSD": 4_756},
        "G99": {"EURUSD": 570, "GBPUSD": 660, "XAUUSD": 20_200},
        "GMAX": {"EURUSD": 1_850, "GBPUSD": 1_908, "XAUUSD": 24_501}}
    assert gs.GAP_VIEWS == ("GH", "G50", "G90", "G99", "GMAX", "G50P", "G90P", "G99P", "GMAXP")


def test_delta_for() -> None:
    assert gs.delta_for("GH", "EURUSD") is None
    assert gs.delta_for("G90", "XAUUSD") == 4_756
    with pytest.raises(ValueError, match="gap view"):
        gs.delta_for("G95", "EURUSD")
    with pytest.raises(ValueError, match="no G90 size"):
        gs.delta_for("G90", "USDJPY")


def _rec(kind: str, hours: float, symbol: str = "EURUSD") -> dict[str, object]:
    return {"symbol": symbol, "kind": kind, "start_ms": 1_000, "end_ms": 1_000 + int(hours * HOUR)}


def test_only_market_closures_of_24_hours_or_more_are_stressed() -> None:
    cat = {"gaps": [_rec("WEEKEND", 60), _rec("HOLIDAY_CLOSURE", 24), _rec("SOURCE_TRUNCATION", 48),
                    _rec("WEEKEND", 23.99), _rec("SOURCE_GAP", 60), _rec("INSTRUMENT_GAP", 60), _rec("HOLIDAY_CANDIDATE", 60),
                    _rec("DAILY_BREAK", 60), _rec("MICRO_GAP", 60), _rec("WEEKEND", 60, "GBPUSD")]}
    got = gs.closures_of(cat, "EURUSD")
    assert len(got) == 3 and all(e - s >= 24 * HOUR for s, e in got)
    assert gs.closures_of(cat, "GBPUSD") == [(1_000, 1_000 + 60 * HOUR)]


# ---------------------------------------------------------------------------------------------------------------- the mechanics


def test_a_historical_gap_below_delta_is_topped_up_to_exactly_delta() -> None:
    _, rb, _ra, b, _a, shifts, missing = shifted(110_000, 110_000 - 120)  # a = 120 against a long, G90 = 214
    assert missing == 0 and len(shifts) == 1 and (shifts[0].shift_bid, shifts[0].k) == (94, 5)
    assert long_move(rb, b) == 214  # protocol example: s = 94, the move at the opening is 214, not 120 + 214


def test_a_historical_gap_of_delta_or_more_is_not_counted_twice() -> None:
    for gap in (400, 215, 214):
        _, rb, _, b, _, shifts, _ = shifted(110_000, 110_000 - gap)
        assert shifts[0].shift_bid == 0 and long_move(rb, b) == gap  # the history stands, nothing is added
    _, rb, _, b, _, shifts, _ = shifted(110_000, 110_000 - 213)
    assert shifts[0].shift_bid == 1 and long_move(rb, b) == 214


def test_a_favourable_gap_is_replaced_by_the_adverse_delta_and_the_sign_flips_for_a_short() -> None:
    # price fell 50 (a = +50 against a long) for the long; the protocol example "short, a = -50": price ROSE 50 = in favour of the long
    _, rb, ra, b, a, shifts, _ = shifted(110_000, 110_000 + 50)
    assert long_move(rb, b) == 214  # -50 -> 214 against the long
    assert short_move(ra, a) == 214 and shifts[0].shift_ask == 164  # the short sees +50 historically, topped up to 214
    # a gap DOWN of 400 hurts a long (kept as is) and favours a short, which is then given the adverse 214
    _, rb, ra, b, a, shifts, _ = shifted(110_000, 110_000 - 400)
    assert long_move(rb, b) == 400 and short_move(ra, a) == 214 and shifts[0].shift_ask == 614


def test_the_odd_half_point_rounds_in_the_adverse_direction() -> None:
    ts, bid, ask, closure = ticks(110_000, 110_000, spread=10)
    bid[5:], ask[5:] = bid[5:] - 120, ask[5:] - 119  # mid moved 119.5 points
    shifts = gs.compute_shifts(ts, bid, ask, [closure], EUR_G90).shifts
    assert shifts[0].a2 == 239 and shifts[0].shift_bid == 95  # 119.5 + 95 = 214.5 >= 214, never below Delta


def test_exactly_one_tick_changes_and_the_others_stay_historical() -> None:
    _ts, rb, ra, b, a, shifts, _ = shifted(110_000, 110_000 - 120)
    changed_bid, changed_ask = np.flatnonzero(rb != b), np.flatnonzero(ra != a)
    assert list(changed_bid) == [5] and list(changed_ask) == [5]  # only the first tick after the closure
    assert (b[:5] == rb[:5]).all() and (b[6:] == rb[6:]).all() and (a[6:] == ra[6:]).all()
    assert gs.summary(gs.ShiftSet(shifts, 0, 0, 0), "G90", EUR_G90)["ticks_shifted"] == 1


def test_a_closure_shorter_than_24_hours_or_a_source_gap_changes_nothing() -> None:
    ts, bid, ask, closure = ticks(110_000, 110_000 - 50, gap_ms=23 * HOUR)
    cat = {"gaps": [{"symbol": "EURUSD", "kind": "WEEKEND", "start_ms": closure[0], "end_ms": closure[1]}]}
    assert gs.closures_of(cat, "EURUSD") == []  # 23 hours: not a closure
    raw = bid.copy()
    res = gs.compute_shifts(ts, bid, ask, gs.closures_of(cat, "EURUSD"), EUR_G90)
    gs.apply_shifts(bid, ask, res.shifts)
    assert res.shifts == [] and res.missing == 0 and (bid == raw).all()
    closure2 = ticks(110_000, 110_000 - 50)[3]
    cat2 = {"gaps": [{"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": closure2[0], "end_ms": closure2[1]}]}
    assert gs.closures_of(cat2, "EURUSD") == []


def test_a_closure_whose_edge_ticks_are_not_in_the_data_is_counted_not_stressed() -> None:
    ts, bid, ask, closure = ticks(110_000, 110_000 - 50)
    res = gs.compute_shifts(ts, bid, ask, [(closure[0] - 1, closure[1]), (10, 20), (closure[0], closure[1] + 1)], EUR_G90)
    assert res.shifts == [] and res.missing == 2 and res.outside == 1  # (10, 20) lies before the data: a month that is not loaded, not a missing closure
    with pytest.raises(ValueError, match="delta"):
        gs.compute_shifts(ts, bid, ask, [closure], -1)


def test_several_closures_are_each_stressed_on_their_own() -> None:
    ts, bid, ask, c1 = ticks(110_000, 110_000 - 100)
    ts2, bid2, ask2, c2 = ticks(110_000 - 100, 110_000 - 100 + 30)
    shift = int(ts[-1] + 60 * HOUR - ts2[0])
    ts_all, bid_all, ask_all = np.concatenate([ts, ts2 + shift]), np.concatenate([bid, bid2]), np.concatenate([ask, ask2])
    res = gs.compute_shifts(ts_all, bid_all, ask_all, [c1, (c2[0] + shift, c2[1] + shift)], EUR_G90)
    assert res.missing == 0 and [s.k for s in res.shifts] == [5, 15]


# ---------------------------------------------------------------------------------------------------------------- in the run


def test_prepare_view_keeps_the_signal_raw_and_shifts_the_stressed_execution_quotes() -> None:
    ts, bid, ask, closure = ticks(110_000, 110_000 - 120)
    raw_bid, raw_ask = bid.copy(), ask.copy()
    view = ft.prepare_view("F2", "EURUSD", ts, bid, ask, "SS06A", "SWAPCUR", "G90", [closure])
    stressed_bid, stressed_ask = view.bid, view.ask  # arrays changed in place
    assert (view.raw_bid == raw_bid).all()  # the signal reads the raw bid, untouched by spread stress and by the gap shift
    spread = raw_ask - raw_bid
    widened = np.floor(1.5 * spread + 0.5).astype(np.int64) - spread
    assert stressed_bid[4] == raw_bid[4] - widened[4] // 2  # a tick away from the closure: spread stress only
    assert stressed_bid[5] == raw_bid[5] - widened[5] // 2 - 94 and view.gap["ticks_shifted"] == 1 and view.gap["closures_found"] == 1
    assert stressed_ask[5] >= raw_ask[5] + (widened[5] - widened[5] // 2)  # the ask moved up as well (a short is stressed through it)


def test_with_no_spread_stress_the_raw_copy_is_still_kept_when_a_tick_is_shifted() -> None:
    ts, bid, ask, closure = ticks(110_000, 110_000 - 120)
    view = ft.prepare_view("F2", "EURUSD", ts, bid, ask, "BASE", "SWAP0", "G90", [closure])
    assert view.raw_bid is not None and view.raw_bid[5] == view.bid[5] + 94
    plain = ft.prepare_view("F2", "EURUSD", *ticks(110_000, 110_000 - 120)[:3], "BASE", "SWAP0", "GH", [closure])
    assert plain.raw_bid is None and plain.gap == {}  # GH: no transformation at all, nothing copied


def test_a_historical_view_is_identical_to_a_run_without_gap_arguments() -> None:
    sc = fs.scenario("F1", date(2016, 7, 4))
    closures = [(int(sc.ts[i]), int(sc.ts[i + 1])) for i in np.flatnonzero(np.diff(sc.ts) >= 24 * HOUR)]
    a = ft.execute("F1", "EURUSD", "1", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "SWAPCUR")
    b = ft.execute("F1", "EURUSD", "1", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "SWAPCUR", gap="GH",
                   closures=closures)
    sha = [ft.combined_sha256(ft.rows(x.log.events), ft.rows(x.log.days), ft.rows(x.log.costs)) for x in (a, b)]
    assert sha[0] == sha[1] and b.gap == {}
    g = ft.execute("F1", "EURUSD", "1", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "SWAPCUR", gap="G90",
                   closures=closures)
    assert g.gap["closures_found"] == len(closures) > 0 and g.gap["view"] == "G90" and g.gap["delta_points"] == 214
