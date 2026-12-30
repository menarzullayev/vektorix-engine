"""Hand-checked cases for the independent audit code (synthetic ticks, no market data)."""

import importlib.util
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path

import numpy as np

PATH = Path(__file__).parents[2] / "scripts" / "audit_source_fidelity" / "independent.py"
SPEC = importlib.util.spec_from_file_location("audit_independent", PATH)
assert SPEC and SPEC.loader
ind = importlib.util.module_from_spec(SPEC)
sys.modules["audit_independent"] = ind
SPEC.loader.exec_module(ind)


def market(ts, bid, spread=10, gaps=(), sym="GBPUSD"):
    bid = np.array(bid, dtype=np.int32)
    return ind.Market(sym, np.array(ts, dtype=np.int64), bid, bid, bid + spread, list(gaps))


def test_rounding_and_spread_stress():
    assert [ind.rhu(Fraction(5, 2)), ind.rhu(2.4)] == [3, 2]
    b, a = ind.widen(np.array([100, 100]), np.array([107, 108]), 3, 2)
    # 7 -> 10.5 -> 11 (4 extra: 2 + 2); 8 -> 12 (4 extra)
    assert b.tolist() == [98, 98] and a.tolist() == [109, 110]


def test_stop_fills_at_tick_and_target_at_limit():
    m = market(range(6), [1000, 1000, 1050, 1120, 900, 900])
    acc = ind.Account(m, 0)
    t = acc.enter(1, 1, 910, 1110)
    assert t.entry == 1010 and acc.size(100) == 1.0
    x, why = acc.protective(t, 6)
    acc.close(t, x, why)
    assert (x, why, t.exit) == (3, "TP", 1110)
    t = acc.enter(1, 1, 910, 5000)
    x, why = acc.protective(t, 6)
    acc.close(t, x, why)
    assert (x, why, t.exit) == (4, "SL", 900)


def test_gap_tick_blocks_only_the_first_tick_after_the_gap():
    m = market([0, 10, 500_010, 500_020], [1, 1, 1, 1], gaps=[(10, 500_010)])
    assert [m.in_gap(k) for k in range(4)] == [False, False, True, False]


def test_bars_skip_empty_periods():
    m = market([0, 900_000 - 1, 2_700_000], [5, 9, 7])
    b = ind.make_bars(m, ind.intraday_edges(m, 15))
    assert (b.o.tolist(), b.h.tolist(), b.c.tolist()) == ([5, 7], [9, 7], [9, 7])
    assert b.close_edge.tolist() == [900_000, 3_600_000]


def test_channel_excludes_current_bar():
    assert ind.prev_max(np.array([1, 5, 2, 9]), 2).tolist()[2:] == [5.0, 5.0]


def test_pivot_tie_rules():
    x = np.array([1, 3, 3, 1, 0])
    assert not ind.pivot(x, 1, "strict").any()
    assert np.flatnonzero(ind.pivot(x, 1, "first")).tolist() == [1]
    assert np.flatnonzero(ind.pivot(x, 1, "last")).tolist() == [2]


def test_calendar():
    assert ind.easter(2019) == date(2019, 4, 21) and ind.easter(2021) == date(2021, 4, 4)
    assert ind.nth(2020, 11, 3, 4) == date(2020, 11, 26)
    # summer Friday forex 20:44 UTC, summer gold weekday 20:43, winter 20:45
    hm = lambda s, d: divmod(ind.exit_ms(s, d) // 60_000 % 1440, 60)  # noqa: E731
    assert hm("GBPUSD", date(2019, 7, 12)) == (20, 44)
    assert hm("XAUUSD", date(2019, 7, 10)) == (20, 43)
    assert hm("GBPUSD", date(2019, 1, 11)) == (20, 45)


def test_wednesday_swap_counts_three_nights():
    wed = ind.local_ms(date(2019, 7, 10), 12, 0, ind.LONDON)
    thu = wed + 86_400_000
    m = market([wed, wed + 1, thu, thu + 1], [100_000] * 4)
    acc = ind.Account(m, 0)
    t = acc.enter(1, 1, 99_000, None)
    acc.close(t, 2, "X")
    assert t.swap == -1.3 * 3 * t.lots


def test_early_sunday_hour_is_a_bar_only_on_the_old_clock():
    fri = ind.local_ms(date(2018, 1, 12), 16, 0, ind.NY)
    sun = ind.local_ms(date(2018, 1, 14), 16, 5, ind.NY)
    m = market([fri, sun, sun + 3_600_000, sun + 90_000_000], [5, 9, 7, 7])
    assert ind.make_bars(m, ind.ny_close_edges(m)).h.tolist() == [5, 9, 7]
    assert ind.make_bars(m, ind.ny_close_edges(m, weekend=True)).h.tolist() == [5, 9, 7, 7]


def test_weekend_stamps_move_to_monday_on_the_engine_clock():
    path = PATH.with_name("rerun_fixed_bars.py")
    spec = importlib.util.spec_from_file_location("audit_rerun", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    day = mod.DAY
    fri = (date(2018, 1, 12) - date(1970, 1, 1)).days
    clock = np.array([fri * day + 5, (fri + 1) * day + 5, (fri + 2) * day + 5, (fri + 3) * day + 5])
    want = [fri * day + 5, (fri + 3) * day, (fri + 3) * day, (fri + 3) * day + 5]
    assert mod.join_weekend(clock).tolist() == want


def test_day_cut_short_by_a_recorded_closure_is_left_out():
    d = date(2018, 12, 24)
    m = market([0, 1], [1, 1])
    m.closures = [(ind.local_ms(d, 18, 0, ind.LONDON), ind.local_ms(date(2018, 12, 26), 0, 0, ind.LONDON))]
    assert ind.cut_by_closure(m, d) and not ind.cut_by_closure(m, date(2018, 12, 21))
