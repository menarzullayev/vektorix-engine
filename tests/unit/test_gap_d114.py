"""D-114 on the G-stress: no new entry on the shifted tick, the protocol-4 counters, the report-only permanent-shift view, coverage of closures."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from tests.unit import _family_synth as fs
from vektorix.backtest import data_policy as dp
from vektorix.backtest import family_trials as ft
from vektorix.backtest import gap_stress as gs

HOUR = 3_600_000
STEP_VALUE = 1.0


def pos(entry: int, exit_: int, side: str = "L", stop: int = 100, steps: int = 10, reason: str = "TIME_EXIT") -> gs.Position:
    return gs.Position(entry, exit_, side, stop, steps, reason)


# ---------------------------------------------------------------------------------------------------------------- views


def test_p_views_are_report_only_variants_with_the_size_of_the_base_view() -> None:
    assert gs.base_view("G90") == ("G90", False) and gs.base_view("G90P") == ("G90", True) and gs.base_view("GH") == ("GH", False)
    assert gs.base_view("GMAXP") == ("GMAX", True)
    assert gs.delta_for("G90P", "XAUUSD") == gs.delta_for("G90", "XAUUSD") == 4_756 and gs.delta_for("GH", "EURUSD") is None
    for bad in ("GP", "G95", "g90", "G90PP"):
        with pytest.raises(ValueError, match="gap view"):
            gs.base_view(bad)


# ---------------------------------------------------------------------------------------------------------------- no entry on the shifted tick


def test_the_shifted_opening_tick_is_blocked_for_entries_and_policy_codes_are_kept() -> None:
    shifts = [gs.GapShift(3, 0, 5, 0), gs.GapShift(7, 0, 0, 9)]
    mask = gs.entry_block_mask(10, shifts, None)
    assert list(np.flatnonzero(mask)) == [3, 7] and set(mask[[3, 7]]) == {gs.GAP_OPEN_CODE} and mask.dtype == np.uint8
    policy = np.zeros(10, dtype=np.uint8)
    policy[3], policy[5] = 2, 1  # P2 on the opening tick, P1 elsewhere
    merged = gs.entry_block_mask(10, shifts, policy)
    assert merged[3] == 2 and merged[5] == 1 and merged[7] == gs.GAP_OPEN_CODE  # the policy reason stays where it already blocked
    assert policy[7] == 0  # the input is not changed
    assert dp.BLOCK_REASON[gs.GAP_OPEN_CODE] == "GAP_OPEN" and set(dp.BLOCK_REASON) == {1, 2, 3, 4}


def test_prepare_view_returns_the_blocked_array_only_when_something_was_shifted() -> None:
    ts = np.array([0, 60_000, 60 * HOUR, 60 * HOUR + 60_000], dtype=np.int64)
    bid, ask = np.array([110_000, 110_000, 109_900, 109_900], dtype=np.int64), np.array([110_010, 110_010, 109_910, 109_910], dtype=np.int64)
    view = ft.prepare_view("F2", "EURUSD", ts, bid.copy(), ask.copy(), "BASE", "SWAP0", "G90", [(60_000, 60 * HOUR)])
    assert view.blocked is not None and list(np.flatnonzero(view.blocked)) == [2] and len(view.shifts) == 1
    historical = ft.prepare_view("F2", "EURUSD", ts, bid.copy(), ask.copy(), "BASE", "SWAP0", "GH", [(60_000, 60 * HOUR)])
    assert historical.blocked is None and historical.shifts == []


@pytest.mark.parametrize(("family", "value"), [("F1", "1"), ("F2", "1.0"), ("F3", "1.0"), ("F4", "10")])
def test_a_signal_on_the_shifted_tick_becomes_a_skip_in_every_reference_engine(family: str, value: str) -> None:
    sc = fs.scenario(family, date(2016, 7, 4))
    symbol = "XAUUSD" if sc.spec.digits == 3 else "EURUSD"

    def go(blocked: np.ndarray | None) -> ft.Execution:
        return ft.execute(family, symbol, value, sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), sc.spec.digits, sc.windows, None, "SS06A", "SWAPCUR", blocked)

    base = go(None)
    first = next(e for e in base.log.events if e[2] == "ENTRY")
    mask = gs.entry_block_mask(len(sc.ts), [gs.GapShift(int(first[0]), 0, 1, 1)], None)
    blocked = go(mask)
    assert not any(e[2] == "ENTRY" and e[0] == first[0] for e in blocked.log.events)
    skip = [e for e in blocked.log.events if e[2] == "SKIP" and e[0] == first[0]]
    assert skip and skip[0][7] == "SKIPPED_BLOCKED:GAP_OPEN"
    assert ft.inertness(blocked, symbol, sc.spec.digits, False)["gap_open_entries_blocked"] == 1


# ---------------------------------------------------------------------------------------------------------------- protocol 4 counters


def test_counters_positions_across_s_positive_and_stopped_by_the_shift() -> None:
    k = 10
    shift = gs.GapShift(k, 0, shift_bid=50, shift_ask=0)  # a long is pushed down 50, a short is not moved
    bid = np.full(20, 1000, dtype=np.int64)
    bid[k] = 940  # the SHIFTED bid at the opening (pre-shift 990)
    ask = bid + 10
    stopped = pos(2, k, "L", stop=960, reason="SL")  # 990 > 960 would have survived; 940 <= 960 stops it: stopped BY the shift
    already = pos(3, k, "L", stop=995, reason="SL")  # 990 <= 995: the historical quote had reached the stop anyway
    held = pos(4, 15, "L", stop=500)  # open across, exits later
    short = pos(5, k, "S", stop=1500, reason="SL")  # across, but the short side was not moved: s = 0
    before = pos(1, 9, "L")  # closed before the opening
    after = pos(10, 12, "L")  # entered ON the opening tick: not across (entry == k)
    got = gs.counters([stopped, already, held, short, before, after], [shift], bid, ask)
    assert got == {"positions_across_closure": 4, "positions_with_s_gt_0": 3, "stopped_out_by_stress": 1}


def test_counters_for_a_short_stopped_by_the_shifted_ask() -> None:
    k = 4
    shift = gs.GapShift(k, 0, 0, shift_ask=80)
    bid = np.full(8, 1000, dtype=np.int64)
    ask = bid + 10
    ask[k] = 1110  # shifted (pre-shift 1030)
    got = gs.counters([pos(1, k, "S", stop=1100, reason="SL"), pos(2, k, "S", stop=1020, reason="SL")], [shift], bid, ask)
    assert got["stopped_out_by_stress"] == 1  # the first: 1030 < 1100 survived, 1110 >= 1100 stopped; the second was hit before (1030 >= 1020)
    assert gs.counters([], [shift], bid, ask) == {"positions_across_closure": 0, "positions_with_s_gt_0": 0, "stopped_out_by_stress": 0}


def test_pair_positions_reads_entries_and_exits_without_prices_of_money() -> None:
    events = [(2, 20, "SKIP", "L", 1, 0, 0, "SKIPPED_COST"), (5, 50, "ENTRY", "S", 1100, 1200, 7, "SIGNAL"), (9, 90, "EXIT", "S", 1150, 1200, 7, "SL"),
              (12, 120, "ENTRY", "L", 1100, 1000, 3, "SIGNAL")]  # the last one is never closed: not a position
    assert gs.pair_positions(events) == [gs.Position(5, 9, "S", 1200, 7, "SL")]


# ---------------------------------------------------------------------------------------------------------------- the permanent-shift sensitivity


def test_permanent_charges_apply_to_positions_still_open_after_the_opening_only() -> None:
    shifts = [gs.GapShift(10, 0, shift_bid=60, shift_ask=25)]
    rows = gs.permanent_charges([pos(2, 20, "L", steps=4), pos(3, 30, "S", steps=2), pos(4, 10, "L"), pos(10, 15, "L"), pos(1, 5, "L")], shifts, STEP_VALUE)
    assert rows == [(20, 2, 10, "L", 60, 240.0), (30, 3, 10, "S", 25, 50.0)]  # exit ON the opening: the fill already carries the shift; entry ON it: not open before
    assert gs.permanent_charges([pos(2, 20, "L")], [gs.GapShift(10, 0, 0, 25)], STEP_VALUE) == []  # s = 0 for that side: no charge
    two = gs.permanent_charges([pos(2, 40, "L", steps=1)], [gs.GapShift(10, 0, 5, 0), gs.GapShift(20, 0, 7, 0)], 2.0)
    assert [r[4:] for r in two] == [(5, 10.0), (7, 14.0)]  # every crossed closure is charged on its own


def test_book_permanent_charges_changes_only_the_commission_column_and_only_for_p_views() -> None:
    sc = fs.scenario("F1", date(2016, 7, 4))
    closures = [(int(sc.ts[i]), int(sc.ts[i + 1])) for i in np.flatnonzero(np.diff(sc.ts) >= 24 * HOUR)]
    base = ft.execute("F1", "EURUSD", "none", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "SWAPCUR", gap="G90", closures=closures)
    assert ft.book_permanent_charges(base, "EURUSD", 5) == [] and not base.permanent  # a gate view books nothing
    perm = ft.execute("F1", "EURUSD", "none", sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "SWAPCUR", gap="G90P", closures=closures)
    assert perm.permanent and perm.log.events == base.log.events  # the same decisions: the charge is booked, it never changes an order
    assert ft.book_permanent_charges(perm, "EURUSD", 5) == []  # F1 closes the same day: nothing was open across a closure


def test_a_position_held_across_a_closure_is_charged_in_the_permanent_view() -> None:
    from datetime import UTC, datetime

    sc = fs.scenario("F4", date(2017, 3, 1))
    ts, bid, ask = fs.holey(sc, (2017, 4, 11, 3), (2017, 4, 12, 9))
    closures = [(int(ts[i]), int(ts[i + 1])) for i in np.flatnonzero(np.diff(ts) >= 24 * HOUR)]

    def go(gap: str) -> ft.Execution:
        return ft.execute("F4", "GBPUSD", "10", ts.copy(), bid.copy(), ask.copy(), 5, sc.windows, None, "SS06A", "SWAPCUR", gap=gap, closures=closures)

    base, perm = go("G90"), go("G90P")
    charges = ft.book_permanent_charges(perm, "GBPUSD", 5)
    mid_week = [c for c in charges if int(ts[c[2]]) > int(datetime(2017, 4, 11, tzinfo=UTC).timestamp() * 1000)]
    assert mid_week and all(c[5] > 0 for c in charges)
    assert base.log.events == perm.log.events  # the decisions are those of G90
    total = sum(c[5] for c in charges)
    assert sum(c[5] for c in perm.log.costs) - sum(c[5] for c in base.log.costs) == pytest.approx(total)  # commission column carries exactly the charge
    assert ft.inertness(base, "GBPUSD", 5, False)["positions_across_closure"] >= 1


# ---------------------------------------------------------------------------------------------------------------- coverage of closures


def test_closures_are_classified_as_found_edge_outside_or_silently_missing() -> None:
    ts = np.array([10 * HOUR + i * 60_000 for i in range(5)] + [80 * HOUR + i * 60_000 for i in range(5)], dtype=np.int64)
    bid = np.full(10, 110_000, dtype=np.int64)
    ask = bid + 10
    found = (int(ts[4]), int(ts[5]))
    outside_before, outside_after = (0, 5 * HOUR), (200 * HOUR, 260 * HOUR)
    head_edge = (int(ts[0]) - 40 * HOUR, int(ts[0]))  # the opening tick is the first tick loaded: its predecessor is not
    tail_edge = (int(ts[9]), int(ts[9]) + 40 * HOUR)  # the data end before the reopening
    silent = (int(ts[1]) + 1, int(ts[7]) + 1)  # inside the data, edge ticks that do not exist (as after a dropped duplicate)
    res = gs.compute_shifts(ts, bid, ask, [found, outside_before, outside_after, head_edge, tail_edge, silent], 214)
    assert (len(res.shifts), res.missing, res.edge, res.outside) == (1, 1, 2, 2)
    info = gs.summary(res, "G90", 214)
    assert info["closures_found"] == 1 and info["closures_missing"] == 1 and info["closures_at_data_edge"] == 2 and info["closures_outside_data"] == 2
