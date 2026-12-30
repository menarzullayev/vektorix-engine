"""The F2 reference engine: U-01 .. U-15 on hand-built tick series, S-01 .. S-11 scenarios, look-ahead and its mutation.

Conventions of the hand calculations (EURUSD-like, 5 digits): the default test day has window range 200, a 20-day
history of range-200 days (M20 = 200, D = 200 >= 105), r = +200, entry bid 110_200 -> ask 110_208 = the long fill,
stop = 110_008, spread 8, 1% of 10 000 USD = 100 USD, one lot step (0.01 lot) is worth 0.01 USD per point, so
steps = floor(100 / (200 * 0.01)) = 50 (0.50 lot).
"""

import dataclasses
import math
from collections.abc import Callable, Sequence
from datetime import date
from fractions import Fraction
from typing import Any

import numpy as np
import pytest

from tests.fixtures import f2_scenarios as fx
from tests.fixtures.f2_scenarios import BASE, EUR, GBP, MIN, XAU, DaySpec
from vektorix.backtest import costs as cs
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f2_windows as w

T = 20  # index of the first test day behind a 20-day history


def one(day: DaySpec, hist: list[int] | None = None, k: float = 1.0, spec: f2.Spec = EUR, base: int = BASE,
        start: date = fx.START, **kw: Any) -> tuple[fx.Case, f2.Log]:
    """20 history days (``hist`` ranges, default 200) then ONE test day; returns the case and the log."""
    ranges = [fx.HIST_RANGE] * 20 if hist is None else hist
    case = fx.build_case([*fx.history(ranges, base=base, spread=day.spread), day], start=start)
    return case, case.run(k=k, spec=spec, **kw)


def row(log: f2.Log, i: int = T) -> tuple[Any, ...]:
    return log.days[i]


def decision(log: f2.Log, i: int = T) -> tuple[str, str]:
    return log.days[i][10], log.days[i][11]


def tick_index(case: fx.Case, ts: int) -> int:
    return int(np.searchsorted(case.ts, ts, side="left"))


# ----------------------------------------------------------------------------------------------------- layout
def test_default_day_has_the_documented_layout() -> None:
    case, log = one(DaySpec())
    d = case.windows[T]
    e, x = tick_index(case, d.t1_ms + 1_000), tick_index(case, d.exit_ms)
    assert log.days[T] == (d.day_key, d.t0_ms, d.t1_ms - 30_000, BASE, BASE + 200, BASE, BASE + 200, 63, 200.0, 200, "ENTRY", "SIGNAL")  # 63 = 4 named + 59 filler ticks (v0.4)
    assert log.events == [(e, d.t1_ms + 1_000, "ENTRY", "L", BASE + 208, BASE + 8, 50, "SIGNAL"),
                          (x, d.exit_ms, "EXIT", "L", BASE + 200, BASE + 8, 50, "TIME_EXIT")]
    assert log.costs == [(x, 0, 0, 0, 0.0, 0.0)]
    assert len(log.days) == 21 and all(r[10:] == ("NO_SIGNAL", "WARMUP_M20") for r in log.days[:20])
    assert all(math.isnan(r[8]) for r in log.days[:20])


# ----------------------------------------------------------------------------------------------------- U-01
def test_u01_b_of_t_uses_the_last_tick_at_or_before_t() -> None:
    _, log = one(DaySpec())  # ticks at t0 (and a minute before): the tick ON t0 wins
    assert row(log)[1] == log.days[T][1] and row(log)[3] == BASE
    case, log = one(DaySpec(at_t0=False, b0=BASE))  # only the tick a minute before t0
    assert row(log)[1] == case.windows[T].t0_ms - MIN and row(log)[3] == BASE
    case, log = one(DaySpec())
    assert row(log)[1] == case.windows[T].t0_ms
    assert row(log)[2] == case.windows[T].t1_ms - 30_000 and row(log)[4] == BASE + 200, "last window tick = B(t1)"


def test_u01_staleness_is_strictly_older_than_five_minutes() -> None:
    _, fresh = one(DaySpec(pre_ms=300_000, at_t0=False))
    assert decision(fresh) == ("ENTRY", "SIGNAL"), "exactly 5:00.000 old is still usable"
    _, stale = one(DaySpec(pre_ms=300_001, at_t0=False))
    assert decision(stale) == ("SKIP", "SKIPPED_BLOCKED:late")
    assert stale.events[0][2:] == ("SKIP", "L", BASE + 208, 0, 0, "SKIPPED_BLOCKED:late")


def test_u01_a_stale_b_of_t1_cancels_the_signal() -> None:
    # B(t0) = hi at t0, the window then has ticks until t0 + 49 min only (50 minutes with a tick: not thin): B(t1) is 11 minutes old
    _, log = one(DaySpec(b0=BASE + 200, last_window_tick=False, entry_bid=BASE, fill=(1, 49), fill_bid=BASE))
    assert decision(log) == ("SKIP", "SKIPPED_BLOCKED:late") and log.events[0][3] == "S"
    assert row(log)[4] == BASE and row(log)[9] == -200, "r uses the stale value, the signal is then cancelled"


# ----------------------------------------------------------------------------------------------------- U-02
def test_u02_direction_follows_the_sign_of_r() -> None:
    _, long_log = one(DaySpec())
    assert row(long_log)[9] == 200 and [e[2:4] for e in long_log.events] == [("ENTRY", "L"), ("EXIT", "L")]
    # short: b0 = high, b1 = low: r = -200; fill = bid 110_000, stop = 110_200, exit at the ask of the 20:45 tick 110_008
    _, short_log = one(DaySpec(b0=BASE + 200, b1=BASE, entry_bid=BASE))
    assert row(short_log)[9] == -200
    assert [(e[2], e[3], e[4], e[5], e[7]) for e in short_log.events] == [("ENTRY", "S", BASE, BASE + 200, "SIGNAL"),
                                                                           ("EXIT", "S", BASE + 8, BASE + 200, "TIME_EXIT")]
    _, flat = one(DaySpec(b0=BASE + 100, b1=BASE + 100))
    assert decision(flat) == ("NO_SIGNAL", "R_ZERO") and flat.events == [] and row(flat)[9] == 0


# ----------------------------------------------------------------------------------------------------- U-03
def m20_of(ranges: list[int], **spec_kw: Any) -> float:
    spec = dataclasses.replace(EUR, **spec_kw)
    _, log = one(DaySpec(), hist=ranges, spec=spec)
    return float(log.days[len(ranges)][8])


def test_u03_exactly_twenty_days_and_the_warm_up() -> None:
    assert m20_of([200] * 20) == 200.0
    _, log = one(DaySpec(), hist=[200] * 19)
    assert math.isnan(row(log, 19)[8]) and decision(log, 19) == ("NO_SIGNAL", "WARMUP_M20")


def test_u03_a_day_without_window_ticks_is_skipped() -> None:
    hist = fx.history([200] * 20)
    hist[5] = DaySpec(window=False)
    case = fx.build_case([*hist, DaySpec()])
    assert decision(case.run(), T) == ("NO_SIGNAL", "WARMUP_M20"), "only 19 days with a range"
    case = fx.build_case(hist[:5] + fx.history([200]) + hist[5:] + [DaySpec()])  # 21 history days, one without window
    assert case.run().days[21][8] == 200.0
    assert case.run().days[6][7] == 0 and case.run().days[6][5:7] == (0, 0), "n_window 0, min = max = 0"


def test_u03_median_odd_even_and_round_half_up() -> None:
    assert m20_of([100 + i for i in range(20)]) == 110.0, "ranges 100..119: middle pair 109, 110 -> 109.5 -> 110"
    assert m20_of([100 + 10 * i for i in range(20)]) == 195.0, "middle pair 190, 200: exactly 195"
    assert m20_of([100, 300, 200], m20_days=3) == 200.0, "odd count: the middle value"
    assert m20_of([210, 500, 211, 400], m20_days=4) == 306.0, "(211 + 400) / 2 = 305.5 -> 306"
    assert m20_of([200, 201, 202, 203], m20_days=4) == 202.0, "(201 + 202) / 2 = 201.5 -> 202"
    assert f2.median_points([1, 2]) == 2 and f2.median_points([2, 2]) == 2 and f2.median_points([5]) == 5
    with pytest.raises(ValueError):
        f2.median_points([])


def test_u03_only_the_last_twenty_days_count_and_the_current_day_does_not() -> None:
    assert m20_of([1000] + [200] * 20) == 200.0, "the 21st day back is dropped"
    assert m20_of([200] * 10 + [400] * 10) == 300.0, "middle pair 200, 400"
    case = fx.build_case([*fx.history([200] * 20), DaySpec(lo=BASE, hi=BASE + 5000, b0=BASE, b1=BASE + 200)])
    assert case.run().days[T][8] == 200.0, "the current window range (5000) is not part of M20"


# ----------------------------------------------------------------------------------------------------- U-04
@pytest.mark.parametrize(("k", "m20", "r", "enters"), [
    (0.5, 200, 100, True), (0.5, 200, 99, False), (1.0, 200, 200, True), (1.0, 200, 199, False),
    (1.5, 200, 300, True), (1.5, 200, 299, False),
    (0.5, 201, 101, True), (0.5, 201, 100, False), (1.0, 201, 201, True), (1.0, 201, 200, False),
    (1.5, 201, 302, True), (1.5, 201, 301, False),
])
def test_u04_signal_threshold_is_exact(k: float, m20: int, r: int, enters: bool) -> None:
    for sign in (1, -1):
        day = DaySpec(lo=BASE, hi=BASE + r, b0=BASE, b1=BASE + r) if sign > 0 else DaySpec(lo=BASE, hi=BASE + r, b0=BASE + r, b1=BASE)
        _, log = one(day, hist=[m20] * 20, k=k)
        assert row(log)[9] == sign * r
        assert decision(log) == (("ENTRY", "SIGNAL") if enters else ("NO_SIGNAL", "BELOW_K")), (k, m20, r, sign)


def test_u04_k_is_an_exact_rational() -> None:
    assert f2.Variant.of(0.5).k == Fraction(1, 2) and f2.Variant.of(1.0).k == 1 and f2.Variant.of(1.5).k == Fraction(3, 2)
    assert f2.Variant(Fraction(3, 2)).k.denominator == 2
    for bad in (0.7, 2.0, 0.0):
        with pytest.raises(ValueError):
            f2.Variant.of(bad)


# ----------------------------------------------------------------------------------------------------- U-05
@pytest.mark.parametrize(("spec", "base", "spread", "limit", "steps"), [
    (EUR, BASE, 8, 105, 95), (GBP, BASE, 8, 135, 74), (XAU, 1_300_000, 160, 2445, 40),
])
def test_u05_l3_cost_filter_boundary(spec: f2.Spec, base: int, spread: int, limit: int, steps: int) -> None:
    for r, ok in ((limit, True), (limit - 1, False)):
        day = DaySpec(lo=base, hi=base + r, b0=base, b1=base + r, spread=spread)
        _, log = one(day, hist=[r] * 20, spec=spec, base=base)
        assert row(log)[8] == float(r) and row(log)[9] == r
        if ok:
            assert decision(log) == ("ENTRY", "SIGNAL") and log.events[0][6] == steps, "D == 15 * s_med passes"
        else:
            assert decision(log) == ("SKIP", "SKIPPED_COST") and [e[2:4] for e in log.events] == [("SKIP", "L")]
            assert log.events[0][5] == base + r + spread - r, "candidate stop = fill - D"


# ----------------------------------------------------------------------------------------------------- U-06
def test_u06_entry_prices_and_the_five_minute_rule() -> None:
    case, log = one(DaySpec())
    assert log.events[0][4] == BASE + 208, "long: ask of the entry tick"
    assert log.events[0][1] == case.windows[T].t1_ms + 1_000
    _, ok = one(DaySpec(entry_delay_ms=300_000))
    assert decision(ok) == ("ENTRY", "SIGNAL"), "an entry tick exactly 5 minutes after t1 is in time"
    _, late = one(DaySpec(entry_delay_ms=300_001))
    assert decision(late) == ("SKIP", "SKIPPED_BLOCKED:late") and late.events[0][2:4] == ("SKIP", "L")
    _, none_in_time = one(DaySpec(entry=False, path=((10 * MIN, BASE + 200),)))
    assert decision(none_in_time) == ("SKIP", "SKIPPED_BLOCKED:late"), "the next tick is 10 minutes away"
    _, last = one(DaySpec(entry=False, exit_tick=False))
    assert decision(last) == ("SKIP", "LAST_TICK") and last.events[0][0] == len(fx.build_case([*fx.history([200] * 20), DaySpec(entry=False, exit_tick=False)]).ts) - 1


def test_u06_a_tick_on_t1_is_b_of_t1_not_the_entry_tick() -> None:
    case = fx.build_case([*fx.history([200] * 20), DaySpec()])
    d = case.windows[T]
    feed = fx.Feed()
    for day, s in zip(case.windows[:20], fx.history([200] * 20), strict=True):
        fx.add_day(feed, day, s)
    for ts, bid in [(d.t0_ms - MIN, BASE), (d.t0_ms, BASE), (d.t0_ms + 10 * MIN, BASE + 200), (d.t0_ms + 20 * MIN, BASE),
                    (d.t1_ms, BASE + 150), (d.t1_ms + 2_000, BASE + 160), (d.exit_ms, BASE + 160)]:
        feed.add(ts, bid)
    for m in range(1, 60):  # A-4: 50 distinct minutes with a tick are needed
        feed.add(d.t0_ms + m * MIN + 5_000, BASE + 100)
    ts_a, bid_a, ask_a = feed.arrays()
    log = f2.run(ts_a, bid_a, ask_a, case.windows, EUR, f2.Variant.of(0.5))
    assert row(log)[4] == BASE + 150 and row(log)[9] == 150, "B(t1) is the tick ON t1"
    assert log.events[0][1] == d.t1_ms + 2_000 and log.events[0][4] == BASE + 168, "the entry tick is the first AFTER t1"


# ----------------------------------------------------------------------------------------------------- U-07
LONG_STOP, SHORT_STOP = BASE + 8, BASE + 200


@pytest.mark.parametrize(("bid_hit", "exits", "price"), [(BASE + 8, True, BASE + 8), (BASE + 9, False, BASE + 200), (BASE - 100, True, BASE - 100)])
def test_u07_long_stop(bid_hit: int, exits: bool, price: int) -> None:
    _, log = one(DaySpec(path=((30 * MIN, bid_hit),)))
    ex = log.events[-1]
    assert ex[2] == "EXIT" and ex[4] == price and ex[5] == LONG_STOP, "the stop level stays in the EXIT row"
    assert ex[7] == ("SL" if exits else "TIME_EXIT")


@pytest.mark.parametrize(("bid_hit", "exits", "price"), [(BASE + 192, True, BASE + 200), (BASE + 191, False, BASE + 8), (BASE + 300, True, BASE + 308)])
def test_u07_short_stop_uses_the_ask(bid_hit: int, exits: bool, price: int) -> None:
    _, log = one(DaySpec(b0=BASE + 200, b1=BASE, entry_bid=BASE, path=((30 * MIN, bid_hit),)))
    ex = log.events[-1]
    assert ex[2] == "EXIT" and ex[3] == "S" and ex[4] == price and ex[5] == SHORT_STOP
    assert ex[7] == ("SL" if exits else "TIME_EXIT")


def test_u07_the_stop_is_filled_beyond_the_level_when_the_price_jumps() -> None:
    _, log = one(DaySpec(path=((30 * MIN, BASE - 700),)))
    assert log.events[-1][4] == BASE - 700 and log.events[-1][7] == "SL", "SS-38: the tick price, not the stop level"


# ----------------------------------------------------------------------------------------------------- U-08
def test_u08_time_exit_on_the_tick_at_or_after_2045() -> None:
    day = fx.weekdays(fx.START, 21)[T]
    off = day.exit_ms - day.t1_ms
    case, log = one(DaySpec(exit_tick=False, path=((off - 1, BASE + 40), (off + 1, BASE + 50), (off + 30_000, BASE - 900))))
    ex = log.events[-1]
    assert ex[7] == "TIME_EXIT" and ex[1] == day.exit_ms + 1 and ex[4] == BASE + 50, "the first tick after 20:45:00.000"
    assert case.bid[ex[0] - 1] == BASE + 40, "the tick one ms earlier is not used"
    _, on = one(DaySpec(path=((off - 1, BASE + 40),), exit_bid=BASE + 60))
    assert on.events[-1][1] == day.exit_ms and on.events[-1][4] == BASE + 60, "a tick on 20:45:00.000 counts"
    _, short = one(DaySpec(b0=BASE + 200, b1=BASE, entry_bid=BASE, exit_bid=BASE + 60))
    assert short.events[-1][4] == BASE + 68, "short closes at the ask"


def test_u08_friday_also_exits_at_2045_and_nothing_stays_open() -> None:
    start = fx.weekday_before(date(2016, 6, 3), 20)  # the test day is Friday 2016-06-03
    case, log = one(DaySpec(), start=start)
    assert case.windows[T].day_key == "2016-06-03" and date(2016, 6, 3).weekday() == 4
    assert [e[7] for e in log.events] == ["SIGNAL", "TIME_EXIT"] and log.events[-1][1] == case.windows[T].exit_ms


# ----------------------------------------------------------------------------------------------------- U-09
def test_u09_one_trade_per_day_even_after_a_stop() -> None:
    _, log = one(DaySpec(path=((30 * MIN, BASE - 100), (40 * MIN, BASE + 400), (50 * MIN, BASE + 600))))
    assert [e[2] for e in log.events] == ["ENTRY", "EXIT"] and log.events[1][7] == "SL"
    assert sum(1 for e in log.events if e[2] == "ENTRY") == 1


# ----------------------------------------------------------------------------------------------------- U-10
ORDER = ["WARMUP_DATA", "LAST_TICK", "gap", "late", "P2", "COST", "BEYOND", "SIZE", "MARGIN"]
REASON = {"WARMUP_DATA": "WARMUP_DATA", "LAST_TICK": "LAST_TICK", "gap": "SKIPPED_BLOCKED:gap", "late": "SKIPPED_BLOCKED:late",
          "P2": "SKIPPED_BLOCKED:P2", "COST": "SKIPPED_COST", "BEYOND": "SKIPPED_BEYOND_LEVEL", "SIZE": "SKIPPED_SIZE",
          "MARGIN": "SKIPPED_MARGIN"}


def reason_with(on: set[str]) -> str:
    """Run a day on which exactly the conditions in ``on`` hold and return the reason of its single SKIP event."""
    day = DaySpec(entry_delay_ms=301_000 if "late" in on else 1_000, truncate="LAST_TICK" in on, spread=300 if "BEYOND" in on else 8)
    spec = dataclasses.replace(EUR, lot_min=1.0 if "SIZE" in on else 0.01, leverage=1.0 if "MARGIN" in on else 100.0)
    case = fx.build_case([*fx.history([100 if "COST" in on else 200] * 20), day])
    kw: dict[str, Any] = {}
    if "WARMUP_DATA" in on:
        kw["trade_from"] = len(case.ts)
    if "gap" in on:
        kw["in_gap"] = lambda a, b: True
    if "P2" in on:
        blocked = np.zeros(len(case.ts), dtype=np.uint8)
        blocked[int(np.searchsorted(case.ts, case.windows[T].t1_ms, side="right"))] = 2
        kw["blocked"] = blocked
    log = case.run(spec=spec, **kw)
    skips = [e for e in log.events if e[2] == "SKIP"]
    assert len(skips) == 1 and [e for e in log.events if e[2] != "SKIP"] == [], on
    return str(skips[0][7])


def test_u10_every_reason_alone_and_every_pair_in_the_documented_order() -> None:
    for name in ORDER:
        assert reason_with({name}) == REASON[name]
    for i, hi_prio in enumerate(ORDER):
        for lo_prio in ORDER[i + 1:]:
            assert reason_with({hi_prio, lo_prio}) == REASON[hi_prio], (hi_prio, lo_prio)
    assert reason_with(set(ORDER)) == "WARMUP_DATA"


# ----------------------------------------------------------------------------------------------------- U-11
def test_u11_size_rounds_down_to_the_lot_step() -> None:
    day = DaySpec(lo=BASE, hi=BASE + 300)
    _, log = one(day, hist=[300] * 20)
    assert log.events[0][6] == 33, "100 / (300 * 0.01) = 33.33 -> 33 steps"
    _, exact = one(DaySpec())
    assert exact.events[0][6] == 50, "100 / 2.0 = 50 exactly, never 49"
    _, coarse = one(day, hist=[300] * 20, spec=dataclasses.replace(EUR, lot_step=0.1, lot_min=0.1))
    assert coarse.events[0][6] == 3, "step value 0.1: 100 / (300 * 0.1) = 3.33 -> 3"


def test_u11_min_lot_and_max_lot() -> None:
    day = DaySpec(lo=BASE, hi=BASE + 300)
    _, small = one(day, hist=[300] * 20, spec=dataclasses.replace(EUR, lot_min=0.5))
    assert small.events == [small.events[0]] and small.events[0][2:] == ("SKIP", "L", BASE + 308, BASE + 8, 33, "SKIPPED_SIZE")
    _, capped = one(day, hist=[300] * 20, spec=dataclasses.replace(EUR, lot_max=0.2))
    assert capped.events[0][6] == 20 and capped.events[0][2] == "ENTRY", "capped at 0.20 lot"


def test_u11_the_next_trade_is_sized_from_the_realised_balance() -> None:
    # day 1: long fill 110_208, exit at the bid 110_700: +492 points * 50 steps * 0.01 = +246.00 -> balance 10 246.00
    d1 = DaySpec(exit_bid=BASE + 700)
    case = fx.build_case([*fx.history([200] * 20), d1, DaySpec()])
    log = case.run()
    sizes = [e[6] for e in log.events if e[2] == "ENTRY"]
    assert sizes == [50, 51], "0.01 * 10 246 / 2.0 = 51.23 -> 51"


# ----------------------------------------------------------------------------------------------------- U-12
def test_u12_margin_boundary_and_the_risk_monitor() -> None:
    # fill 100_000 -> 1.00000; 50 steps = 0.50 lot = 50 000 units -> 50 000 USD notional; leverage 5 -> margin 10 000 = balance
    day = DaySpec(lo=99_792, hi=99_992)
    _, at = one(day, base=99_792, spec=dataclasses.replace(EUR, leverage=5.0))
    assert at.events[0][2:] == ("ENTRY", "L", 100_000, 99_800, 50, "SIGNAL"), "margin == balance: allowed"
    kinds = [e[2] for e in at.events]
    assert kinds == ["ENTRY", "RISK_ALERT", "RISK_ALERT", "EXIT"], "equity 9 996 <= margin 10 000: the monitor fires on both ticks"
    _, over = one(day, base=99_792, spec=dataclasses.replace(EUR, leverage=4.9999))
    assert [e[2:] for e in over.events] == [("SKIP", "L", 100_000, 99_800, 50, "SKIPPED_MARGIN")]
    _, normal = one(DaySpec())
    assert all(e[2] != "RISK_ALERT" for e in normal.events)


# ----------------------------------------------------------------------------------------------------- U-13
def costs_for(cost: str, swap: str, case: fx.Case) -> cs.Costs:
    times, weights = cs.rollovers(int(case.ts[0]), int(case.ts[-1]))
    return cs.Costs(cs.scenario(cost, swap, "EURUSD"), times, weights)


def test_u13_slippage_scenarios_commission_and_swap() -> None:
    day = DaySpec(spread=12)  # ticks already carry the stressed spread: entry and exit both see 12 points
    case = fx.build_case([*fx.history([200] * 20, spread=12), day])
    expect = {("V2S0", "SWAP0"): (0, 0, 0.0), ("V2S1", "SWAP0"): (6, 6, 0.0), ("SS06A", "SWAP0"): (10, 10, 0.0),
              ("SS06B", "SWAP0"): (10, 10, 3.5)}
    for (cost, swap), (en, ex, comm) in expect.items():
        log = case.run(costs=costs_for(cost, swap, case))
        assert log.costs[0][1:4] == (en, ex, 0) and log.costs[0][5] == pytest.approx(comm), cost
    cur = case.run(costs=costs_for("SS06A", "SWAPCUR", case))
    assert cur.costs[0][3] == 0 and cur.costs[0][4] == 0.0, "closed before the 21:00 UTC rollover: no swap"
    times, _ = cs.rollovers(int(case.ts[0]), int(case.ts[-1]) + 86_400_000)
    exit_ms = case.windows[T].exit_ms
    assert any(t > exit_ms and t - exit_ms < 24 * 3_600_000 for t in times), "the rollover exists, it is simply after 20:45"


def test_u13_slippage_changes_the_booked_balance_not_the_logged_prices() -> None:
    case = fx.build_case([*fx.history([200] * 20), DaySpec(), DaySpec()])
    plain = case.run()
    slipped = case.run(costs=costs_for("SS06B", "SWAP0", case))
    assert plain.events == slipped.events, "levels, sizes and logged prices are RAW: costs touch only the ledger rows"
    assert slipped.costs[0][5] == pytest.approx(3.5) and plain.costs[0][5] == 0.0


# ----------------------------------------------------------------------------------------------------- U-14
def test_u14_policy_blocks_entries_only() -> None:
    case = fx.build_case([*fx.history([200] * 20), DaySpec()])
    e = int(np.searchsorted(case.ts, case.windows[T].t1_ms, side="right"))
    for code, name in ((1, "P1"), (2, "P2"), (3, "P3")):
        blocked = np.zeros(len(case.ts), dtype=np.uint8)
        blocked[e] = code
        log = case.run(blocked=blocked)
        assert decision(log) == ("SKIP", f"SKIPPED_BLOCKED:{name}") and log.events[0][2] == "SKIP" and len(log.events) == 1
    after = np.zeros(len(case.ts), dtype=np.uint8)
    after[e + 1:] = 3  # flagged ticks after the entry, including the exit tick
    log = case.run(blocked=after)
    assert [x[7] for x in log.events] == ["SIGNAL", "TIME_EXIT"], "exits are never blocked"
    assert case.run(blocked=None).events == log.events


# ----------------------------------------------------------------------------------------------------- U-15
def test_u15_end_of_test_closes_on_the_last_tick() -> None:
    case, log = one(DaySpec(path=((60 * MIN, BASE + 100),), exit_tick=False))
    last = len(case.ts) - 1
    assert log.events[-1] == (last, int(case.ts[last]), "EXIT", "L", BASE + 100, BASE + 8, 50, "END_OF_TEST")
    assert log.costs[0][0] == last
    _, short = one(DaySpec(b0=BASE + 200, b1=BASE, entry_bid=BASE, path=((60 * MIN, BASE + 100),), exit_tick=False))
    assert short.events[-1][4] == BASE + 108 and short.events[-1][7] == "END_OF_TEST"


# ----------------------------------------------------------------------------------------------------- validation
def test_the_engine_rejects_a_broken_day_table_and_empty_input() -> None:
    case = fx.build_case(fx.history([200] * 3))
    bad = [w.Day("x", 1000, 500, 10**9, 0, 10**9 + 1)]
    with pytest.raises(ValueError):
        f2.run(case.ts, case.bid, case.ask, bad, EUR, f2.Variant.of(1.0))
    overlap = [case.windows[1], case.windows[0]]
    with pytest.raises(ValueError):
        f2.run(case.ts, case.bid, case.ask, overlap, EUR, f2.Variant.of(1.0))
    with pytest.raises(ValueError):
        f2.run(case.ts[:0], case.bid[:0], case.ask[:0], case.windows, EUR, f2.Variant.of(1.0))


def _gap_decision(case: fx.Case, start: int, end: int, kind: str = "SOURCE_GAP") -> tuple[str, str]:
    from vektorix.backtest.data_policy import GapIndex

    rec = [{"symbol": "EURUSD", "kind": kind, "start_ms": start, "end_ms": end}]
    return decision(case.run(in_gap=GapIndex(rec, "EURUSD").in_gap))


def test_gap_window_is_the_closed_span_from_five_minutes_before_t0_to_the_entry_tick() -> None:
    """v0.4 A-2: ``[t0 - 5 min, ts(entry tick)]``, closed at both ends (the entry tick of the default day is at t1 + 1 s)."""
    case = fx.build_case([*fx.history([200] * 20), DaySpec()])
    d = case.windows[T]
    entry = d.t1_ms + 1_000
    blocked, free = ("SKIP", "SKIPPED_BLOCKED:gap"), ("ENTRY", "SIGNAL")
    assert _gap_decision(case, d.t0_ms - 10 * MIN, d.t0_ms - 5 * MIN - 1) == free, "ends 1 ms before t0 - 5 min"
    assert _gap_decision(case, d.t0_ms - 10 * MIN, d.t0_ms - 5 * MIN) == blocked, "the tick after the gap is on the boundary"
    assert _gap_decision(case, d.t0_ms + 1 * MIN, d.t0_ms + 2 * MIN) == blocked, "inside the window"
    assert _gap_decision(case, entry - 1, entry + 9 * MIN) == blocked, "the gap starts 1 ms before the entry tick"
    assert _gap_decision(case, entry, entry + 9 * MIN) == free, "the gap starts AT the entry tick: it is after the entry"


def test_a_gap_that_starts_after_the_entry_tick_no_longer_blocks_the_signal() -> None:
    """Audit MEDIUM-1 (E3) as a regression test: the gap begins 3 minutes after the entry; v0.3 cancelled the signal."""
    case = fx.build_case([*fx.history([200] * 20), DaySpec()])
    d = case.windows[T]
    entry = d.t1_ms + 1_000
    for kind in ("SOURCE_GAP", "INSTRUMENT_GAP", "HOLIDAY_CANDIDATE"):
        assert _gap_decision(case, entry + 3 * MIN, entry + 30 * MIN, kind) == ("ENTRY", "SIGNAL"), kind
        assert _gap_decision(case, d.t1_ms + 3 * MIN, d.t1_ms + 6 * MIN, kind) == ("ENTRY", "SIGNAL"), kind
    # negative control: the same catalogue entry placed before the entry tick still blocks
    assert _gap_decision(case, d.t1_ms - 3 * MIN, d.t1_ms + 3 * MIN) == ("SKIP", "SKIPPED_BLOCKED:gap")
    # and a non-blocking kind never blocks
    assert _gap_decision(case, d.t0_ms + MIN, d.t0_ms + 2 * MIN, "MICRO_GAP") == ("ENTRY", "SIGNAL")


def test_without_an_entry_tick_in_time_the_span_ends_at_t1_plus_five_minutes() -> None:
    """No entry tick within 5 minutes of t1 (``late``): the span is ``[t0 - 5 min, t1 + 5 min]``, a gap wins over ``late``."""
    case = fx.build_case([*fx.history([200] * 20), DaySpec(entry_delay_ms=7 * MIN)])
    d = case.windows[T]
    assert decision(case.run()) == ("SKIP", "SKIPPED_BLOCKED:late")
    assert _gap_decision(case, d.t1_ms + 3 * MIN, d.t1_ms + 4 * MIN) == ("SKIP", "SKIPPED_BLOCKED:gap"), "inside t1 + 5 min"
    assert _gap_decision(case, d.t1_ms + 5 * MIN - 1, d.t1_ms + 6 * MIN) == ("SKIP", "SKIPPED_BLOCKED:gap")
    assert _gap_decision(case, d.t1_ms + 5 * MIN, d.t1_ms + 6 * MIN) == ("SKIP", "SKIPPED_BLOCKED:late"), "starts at t1 + 5 min"


# ----------------------------------------------------------------------------------------------------- S-01 .. S-09
@pytest.mark.parametrize("name", list(fx.ALL))
def test_hand_worked_scenarios(name: str) -> None:
    sc = fx.ALL[name]()
    log = sc.run()
    by_key = {r[0]: r for r in log.days}
    assert len(by_key) == len(sc.windows) and not set(sc.absent_days) & set(by_key)
    for key, dec in sc.expected_days.items():
        assert by_key[key][10:12] == dec, (name, key)
    for key, m20 in sc.expected_m20.items():
        assert by_key[key][8] == m20, (name, key)
    assert fx.project(log) == sc.expected_events and fx.prices(log) == sc.expected_prices
    if sc.expected_swap_weights:
        assert [c[3] for c in log.costs] == sc.expected_swap_weights, name


def test_s01_s02_the_day_table_matches_the_hand_coded_utc_rows() -> None:
    for build in (fx.s01_dst_spring, fx.s02_dst_autumn):
        sc = build()
        for hand in sc.windows[20:]:
            assert w.make_day(date.fromisoformat(hand.day_key)) == hand


def test_s03_every_window_stays_on_london_time() -> None:
    for part in ("spring", "autumn"):
        sc = fx.s03_dst_mismatch_week(part)
        for d in sc.windows[20:]:
            midnight = fx.utc(int(d.day_key[:4]), int(d.day_key[5:7]), int(d.day_key[8:]))
            assert (d.t0_ms - midnight, d.t1_ms - midnight, d.dst_offset_min) == (8 * 3_600_000, 9 * 3_600_000, 0), d.day_key


def test_s07_the_holiday_row_is_absent_from_the_table_and_the_log() -> None:
    sc = fx.s07_holiday()
    assert [d.day_key for d in sc.windows].count("2016-05-09") == 0
    assert len(sc.run().days) == 21


# ----------------------------------------------------------------------------------------------------- S-10 look-ahead
def honest_days(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: list[w.Day], k: float) -> list[tuple[float, str]]:
    log = f2.run(ts, bid, ask, windows, EUR, f2.Variant.of(k))
    return [(-1.0 if math.isnan(r[8]) else r[8], "SIGNAL" if r[10] in ("ENTRY", "SKIP") else "NO") for r in log.days]


def leaky_days(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: list[w.Day], k: float) -> list[tuple[float, str]]:
    """A deliberately broken variant: the CURRENT day's window range is part of M20 (the mutation of plan section 6)."""
    frac = Fraction(k)
    hist: list[int] = []
    out: list[tuple[float, str]] = []
    for d in windows:
        lo, hi = int(np.searchsorted(ts, d.t0_ms, "left")), int(np.searchsorted(ts, d.t1_ms, "left"))
        rng = int(bid[lo:hi].max() - bid[lo:hi].min()) if hi > lo else None
        window = hist + ([rng] if rng is not None else [])  # the leak
        if len(window) < 20:
            out.append((-1.0, "NO"))
        else:
            m20 = f2.median_points(window[-20:])
            i0, i1 = int(np.searchsorted(ts, d.t0_ms, "right")) - 1, int(np.searchsorted(ts, d.t1_ms, "right")) - 1
            r = int(bid[i1] - bid[i0])
            out.append((float(m20), "SIGNAL" if r != 0 and abs(r) * frac.denominator >= frac.numerator * m20 else "NO"))
        if rng is not None:
            hist.append(rng)
    return out


def interior_outlier(sc: fx.Scenario, day: int) -> tuple[np.ndarray, np.ndarray]:
    """Copies of bid / ask with ONE window tick of ``day`` (not the ones that give B(t0), B(t1)) pushed 5 000 points up."""
    d = sc.windows[day]
    i0 = int(np.searchsorted(sc.ts, d.t0_ms, "right")) - 1
    i1 = int(np.searchsorted(sc.ts, d.t1_ms, "right")) - 1
    mid = (i0 + i1) // 2
    bid, ask = sc.bid.copy(), sc.ask.copy()
    bid[mid] += 5_000
    ask[mid] += 5_000
    return bid, ask


def window_invariant_holds(fn: Callable[..., list[tuple[float, str]]], sc: fx.Scenario, days: range) -> bool:
    """The decision of a day must not change when only the INTERIOR of its own window changes (B(t0), B(t1) fixed)."""
    base = fn(sc.ts, sc.bid, sc.ask, sc.windows, sc.k)
    for d in days:
        bid, ask = interior_outlier(sc, d)
        if fn(sc.ts, bid, ask, sc.windows, sc.k)[d] != base[d]:
            return False
    return True


def test_s10_future_ticks_never_change_past_decisions() -> None:
    for seed in (1, 2, 3):
        sc = fx.random_walk(seed, days=70)
        base = sc.run()
        assert any(e[2] == "ENTRY" for e in base.events), "the walk must produce trades or the test proves nothing"
        for d in range(0, 70, 5):
            e = int(np.searchsorted(sc.ts, sc.windows[d].t1_ms, side="right"))  # the decision tick of day d
            rng = np.random.default_rng(seed * 100 + d)
            noise = rng.integers(-40, 41, len(sc.ts) - e - 1) + 17
            bid, ask = sc.bid.copy(), sc.ask.copy()
            bid[e + 1:] += noise
            ask[e + 1:] += noise
            other = f2.run(sc.ts, bid, ask, sc.windows, sc.spec, f2.Variant.of(sc.k))
            assert other.days[:d + 1] == base.days[:d + 1], (seed, d)
            assert [x for x in other.events if x[0] <= e] == [x for x in base.events if x[0] <= e], (seed, d)


def test_s10_mutation_a_variant_that_includes_the_current_day_is_caught() -> None:
    sc = fx.random_walk(4, days=70)
    days = range(25, 70, 4)
    assert window_invariant_holds(honest_days, sc, days), "the reference excludes the current day: invariant holds"
    assert not window_invariant_holds(leaky_days, sc, days), "the broken variant reacts to its own window: the test fails it"
    assert honest_days(sc.ts, sc.bid, sc.ask, sc.windows, sc.k)[30][0] > 0


# ----------------------------------------------------------------------------------------------------- S-11
@pytest.mark.parametrize(("seed", "spec", "base", "step", "spread"), [(1, EUR, BASE, 20, 8), (2, GBP, BASE, 20, 8), (3, XAU, 1_300_000, 300, 160)])
def test_s11_random_walk_invariants(seed: int, spec: f2.Spec, base: int, step: int, spread: int) -> None:
    for k in (0.5, 1.0, 1.5):
        sc = fx.random_walk(seed, days=70, spec=spec, k=k, base=base, step=step, spread=spread)
        times, weights = cs.rollovers(int(sc.ts[0]), int(sc.ts[-1]))
        log = f2.run(sc.ts, sc.bid, sc.ask, sc.windows, spec, f2.Variant.of(k), costs=cs.Costs(cs.scenario("BASE", "SWAPCUR", "EURUSD"), times, weights))
        assert len(log.days) == 70
        entries = [e for e in log.events if e[2] == "ENTRY"]
        exits = [e for e in log.events if e[2] == "EXIT"]
        assert len(entries) == len(exits) == len(log.costs)
        assert not [e for e in log.events if e[2] == "RISK_ALERT"], "G0: the monitor never fires"
        skips = [e for e in log.events if e[2] == "SKIP"]
        assert len(entries) + len(skips) == sum(1 for r in log.days if r[10] in ("ENTRY", "SKIP"))
        assert all(c[3] == 0 and c[4] == 0.0 for c in log.costs), "G9: every position closed before a rollover"
        for en, ex in zip(entries, exits, strict=True):
            day = next(d for d in sc.windows if d.t1_ms < en[1] <= d.t1_ms + 300_000)
            first_after = int(np.searchsorted(sc.ts, day.exit_ms, side="left"))
            assert en[0] < ex[0] <= first_after, "never open after the first tick at or after 20:45"
            assert (ex[7] == "TIME_EXIT") == (ex[0] == first_after and ex[7] != "SL")
        if k == 0.5:
            assert entries, f"seed {seed}: no trade at k = 0.5"


# ================================================================================================= v0.4 (spec section 12)
def _day_case(specs: list[DaySpec], start: date = fx.START) -> fx.Case:
    return fx.build_case(specs, start=start)


def _exits(log: f2.Log) -> list[tuple[int, int, str]]:
    return [(e[1], e[4], e[7]) for e in log.events if e[2] == "EXIT"]


def _hole_day(case_start: date, hole_to: tuple[int, int, int, int], tick_bid: int = BASE + 210) -> tuple[fx.Case, w.Day]:
    """20 history days, then one long trade whose ticks stop at 20:40 UTC and resume at ``hole_to`` (h, m, s, ms) UTC."""
    table = fx.weekdays(case_start, 21)
    day = table[20]
    spec = DaySpec(exit_tick=False, path=((fx.at_utc(day, 20, 40), BASE + 200), (fx.at_utc(day, *hole_to), tick_bid)))
    return fx.build_case([*fx.history([200] * 20), spec], days=table), day


# ---------------------------------------------------------------------------------------------------- A-1 late exits
def test_a1_a_summer_hole_over_the_rollover_makes_the_time_exit_late() -> None:
    """Audit E1: summer (rollover 21:00 UTC), no tick from 20:40 to 21:30: the exit is the 21:30 tick, reason DATA_DEFECT."""
    case, day = _hole_day(date(2016, 5, 2), (21, 30, 0, 0))
    assert day.day_key == "2016-05-30" and day.rollover_ms == fx.utc(2016, 5, 30, 21)
    log = case.run(costs=costs_for("BASE", "SWAP0", case))
    assert _exits(log) == [(fx.utc(2016, 5, 30, 21, 30), BASE + 210, "DATA_DEFECT")]
    assert log.costs[0][3] == 1, "the late exit really did cross a rollover: the swap weight shows it"


def test_a1_the_same_hole_in_winter_is_still_a_plain_time_exit() -> None:
    """Negative: in winter the rollover is 22:00 UTC, so a 21:30 exit is before it."""
    case, day = _hole_day(date(2016, 1, 4), (21, 30, 0, 0))
    assert day.day_key == "2016-02-01" and day.rollover_ms == fx.utc(2016, 2, 1, 22)
    log = case.run(costs=costs_for("BASE", "SWAP0", case))
    assert _exits(log) == [(fx.utc(2016, 2, 1, 21, 30), BASE + 210, "TIME_EXIT")] and log.costs[0][3] == 0


@pytest.mark.parametrize(("hole_to", "reason", "season"), [
    ((21, 59, 59, 999), "TIME_EXIT", "winter"), ((22, 0, 0, 0), "DATA_DEFECT", "winter"), ((22, 0, 0, 1), "DATA_DEFECT", "winter"),
    ((21, 0, 0, 0), "DATA_DEFECT", "summer"), ((21, 0, 0, 1), "DATA_DEFECT", "summer"), ((20, 59, 59, 999), "TIME_EXIT", "summer")])
def test_a1_the_boundary_is_a_tick_at_or_after_the_rollover(hole_to: tuple[int, int, int, int], reason: str, season: str) -> None:
    case, _day = _hole_day(date(2016, 1, 4) if season == "winter" else date(2016, 5, 2), hole_to)
    log = case.run()
    assert [e[2] for e in _exits(log)] == [reason]


def test_a1_a_stop_hit_long_before_the_rollover_stays_a_plain_stop() -> None:
    table = fx.weekdays(date(2016, 5, 6), 21)
    day = table[20]
    case = fx.build_case([*fx.history([200] * 20), DaySpec(path=((fx.at_utc(day, 19, 0), BASE - 300),), exit_bid=BASE - 300)], days=table)
    assert [e[2] for e in _exits(case.run())] == ["SL"]


def test_a1_friday_to_sunday_stop_is_sl_late_and_a_quiet_gap_above_the_stop_is_late_exit() -> None:
    """Audit E9: no tick from Friday 20:40 to Sunday 21:00, the Sunday tick is through the stop: SL_DATA_DEFECT at that tick's bid."""
    sc = fx.v02_friday_to_sunday_stop()
    log = sc.run()
    assert _exits(log)[0] == (fx.utc(2016, 6, 5, 21), BASE - 300, "SL_DATA_DEFECT") and log.costs[0][3] == 1
    # negative control: the same Sunday tick ABOVE the stop is a DATA_DEFECT (the time exit), not a stop
    table = fx.weekdays(date(2016, 5, 6), 21)
    fri = table[20]
    sunday = fx.utc(2016, 6, 5, 21) - fri.t1_ms
    case = fx.build_case([*fx.history([200] * 20), DaySpec(exit_tick=False, path=((fx.at_utc(fri, 20, 40), BASE + 200), (sunday, BASE + 100)))],
                         days=table)
    assert [e[2] for e in _exits(case.run())] == ["DATA_DEFECT"]


def test_a1_the_label_changes_nothing_else_the_exit_rule_is_the_v03_rule() -> None:
    """Same prices, ticks, size and ledger as an engine that does not label: only the reason text differs."""
    sc = fx.v01_late_time_exit()
    labelled = sc.run()
    plain_windows = [w.Day(*d[:5], 10**15) for d in sc.windows]  # a rollover so far away that nothing is ever late
    plain = f2.run(sc.ts, sc.bid, sc.ask, plain_windows, sc.spec, f2.Variant.of(sc.k),
                   costs=costs_for("BASE", "SWAP0", fx.Case(sc.ts, sc.bid, sc.ask, sc.windows)))
    assert [e[:7] for e in labelled.events] == [e[:7] for e in plain.events] and labelled.costs == plain.costs and labelled.days == plain.days
    assert {e[7] for e in plain.events if e[2] == "EXIT"} == {"TIME_EXIT"}
    assert {e[7] for e in labelled.events if e[2] == "EXIT"} == {"TIME_EXIT", "DATA_DEFECT"}


def test_a1_the_day_table_must_carry_the_rollover_column() -> None:
    case = fx.build_case(fx.history([200] * 3))
    short_rows: list[Sequence[int | str]] = [(d.day_key, d.t0_ms, d.t1_ms, d.exit_ms, d.dst_offset_min) for d in case.windows]
    with pytest.raises(ValueError, match="rollover_ms"):
        f2.run(case.ts, case.bid, case.ask, short_rows, EUR, f2.Variant.of(1.0))


# ---------------------------------------------------------------------------------------------------- A-2 gap span
def test_a2_gap_spans_follow_the_entry_tick_not_t1_plus_five_minutes() -> None:
    sc = fx.v03_gap_after_the_entry()
    log = sc.run()
    assert [r[11] for r in log.days[20:]] == ["SIGNAL", "SKIPPED_BLOCKED:gap", "SIGNAL", "SKIPPED_BLOCKED:gap"]


def test_a2_a_gap_between_the_entry_tick_and_t1_plus_five_minutes_is_free_in_every_blocking_kind() -> None:
    case = fx.build_case([*fx.history([200] * 20), DaySpec(entry_delay_ms=10_000)])
    d = case.windows[T]
    entry = d.t1_ms + 10_000
    for kind in ("SOURCE_GAP", "INSTRUMENT_GAP", "HOLIDAY_CANDIDATE"):
        assert _gap_decision(case, entry + 1, entry + MIN, kind) == ("ENTRY", "SIGNAL"), kind
        assert _gap_decision(case, entry - 5_000, entry + MIN, kind) == ("SKIP", "SKIPPED_BLOCKED:gap"), kind


# ---------------------------------------------------------------------------------------------------- A-3 raw bid
def test_a3_a_stressed_view_with_the_raw_bid_trades_the_same_days_as_the_unstressed_view() -> None:
    sc = fx.v05_signal_on_the_raw_bid()
    base = sc.run()
    sbid, sask = cs.stress_ticks(sc.bid, sc.ask, 1.5)
    assert not np.array_equal(sbid, sc.bid), "the stress really moved the bids"
    stressed = f2.run(sc.ts, sbid, sask, sc.windows, sc.spec, f2.Variant.of(sc.k), signal_bid=sc.bid)
    assert stressed.days == base.days, "every signal column (B(t0), B(t1), window min / max, M20, r, decision) is identical"
    assert [(*e[1:4], *e[6:]) for e in stressed.events] == [(*e[1:4], *e[6:]) for e in base.events], "same trades: time, kind, side, size, reason"
    # execution uses the stressed quotes: fill = stressed ask (110_210), stop 200 below it, exit = stressed bid (110_198)
    entry, exit_ = (e for e in stressed.events if e[2] in ("ENTRY", "EXIT"))
    assert entry[4] == BASE + 210 and entry[5] == BASE + 10 and exit_[4] == BASE + 198
    assert (base.events[0][4], base.events[1][4]) == (BASE + 208, BASE + 200)


def test_a3_negative_control_without_the_raw_bid_the_stressed_view_trades_other_days() -> None:
    sc = fx.v05_signal_on_the_raw_bid()
    sbid, sask = cs.stress_ticks(sc.bid, sc.ask, 1.5)
    v03_style = f2.run(sc.ts, sbid, sask, sc.windows, sc.spec, f2.Variant.of(sc.k))  # the signal reads the stressed bid
    base = sc.run()
    assert v03_style.days[20][8] == 192.0 and base.days[20][8] == 200.0, "M20 of the stressed series is 192 (audit E5)"
    assert v03_style.days[20][10:] == ("ENTRY", "SIGNAL") and base.days[20][10:] == ("NO_SIGNAL", "BELOW_K"), "a signal the raw bid does not give"


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a3_random_spreads_every_view_gives_the_same_signal_days(seed: int) -> None:
    sc = fx.random_walk(seed, days=70, k=0.5)
    rng = np.random.default_rng(seed + 50)
    ask = sc.bid + rng.integers(4, 40, len(sc.bid))  # a different spread on every tick
    raw = f2.run(sc.ts, sc.bid, ask, sc.windows, sc.spec, f2.Variant.of(0.5))
    sbid, sask = cs.stress_ticks(sc.bid, ask, 1.5)
    stressed = f2.run(sc.ts, sbid, sask, sc.windows, sc.spec, f2.Variant.of(0.5), signal_bid=sc.bid)
    assert stressed.days == raw.days
    assert any(e[2] == "ENTRY" for e in raw.events)
    wrong = f2.run(sc.ts, sbid, sask, sc.windows, sc.spec, f2.Variant.of(0.5))
    assert wrong.days != raw.days, "without the raw bid the stress changes the signals (the v0.3 behaviour)"


def test_a3_signal_bid_must_match_the_tick_count() -> None:
    case = fx.build_case(fx.history([200] * 3))
    with pytest.raises(ValueError, match="signal_bid"):
        f2.run(case.ts, case.bid, case.ask, case.windows, EUR, f2.Variant.of(1.0), signal_bid=case.bid[:-1])
    same = f2.run(case.ts, case.bid, case.ask, case.windows, EUR, f2.Variant.of(1.0), signal_bid=case.bid.copy())
    assert same.days == case.run().days, "signal_bid equal to bid is the default behaviour"


# ---------------------------------------------------------------------------------------------------- A-4 thin windows
def test_a4_ten_thin_days_among_twenty_no_longer_lower_m20() -> None:
    """Audit E6: 10 normal days (range 200) and 10 one-value windows (range 0). v0.3: M20 = 100 -> SKIPPED_COST."""
    thin = [DaySpec(lo=BASE, hi=BASE, b0=BASE, b1=BASE, fill=None) for _ in range(10)]
    case = fx.build_case([*fx.history([200] * 10), *thin, *fx.history([200] * 10), DaySpec()])
    log = case.run()
    assert [r[11] for r in log.days[10:20]] == ["THIN_WINDOW"] * 10
    assert log.days[30][8] == 200.0 and log.days[30][10:] == ("ENTRY", "SIGNAL")
    # what v0.3 did with the same ticks: the thin days counted, M20 = median(0 x 10, 200 x 10) = 100 -> D < 105
    v03 = f2.run(case.ts, case.bid, case.ask, case.windows, dataclasses.replace(EUR, min_minutes=1), f2.Variant.of(1.0))
    assert v03.days[30][8] == 100.0 and v03.days[30][10:] == ("SKIP", "SKIPPED_COST")


@pytest.mark.parametrize(("fill_to", "verdict"), [(46, ("NO_SIGNAL", "THIN_WINDOW")), (47, ("NO_SIGNAL", "THIN_WINDOW")), (48, ("ENTRY", "SIGNAL")),
                                                   (59, ("ENTRY", "SIGNAL"))])
def test_a4_fifty_distinct_minutes_are_the_boundary(fill_to: int, verdict: tuple[str, str]) -> None:
    # minutes with a tick: 0 (the tick on t0), 1..fill_to (filler), 59 (the tick 30 s before t1): fill_to + 2 of them
    _, log = one(DaySpec(fill=(1, fill_to)))
    assert (fill_to + 2 >= 50) == (verdict[0] == "ENTRY")
    assert decision(log) == verdict


def test_a4_it_is_distinct_minutes_not_ticks() -> None:
    """A thousand ticks inside five minutes are still a thin window; the day does not count and gives no signal."""
    case = fx.build_case([*fx.history([200] * 20), DaySpec(fill=(1, 6))])
    d = case.windows[T]
    extra_ts = d.t0_ms + 1 * MIN + np.arange(1_000, dtype=np.int64) * 250  # 1000 ticks inside minutes 1..4
    ts = np.concatenate([case.ts, extra_ts])
    order = np.argsort(ts, kind="stable")
    bid = np.concatenate([case.bid, np.full(1_000, BASE + 100, dtype=np.int64)])[order]
    ask = np.concatenate([case.ask, np.full(1_000, BASE + 108, dtype=np.int64)])[order]
    log = f2.run(ts[order], bid, ask, case.windows, EUR, f2.Variant.of(1.0))
    assert log.days[T][7] > 1_000 and log.days[T][10:] == ("NO_SIGNAL", "THIN_WINDOW")
    assert not log.events


def test_a4_a_thin_day_during_the_warm_up_does_not_count_for_it() -> None:
    case = fx.build_case([DaySpec() for _ in range(5)] + [DaySpec(fill=(1, 20))] + [DaySpec() for _ in range(20)])
    log = case.run()
    assert log.days[5][10:] == ("NO_SIGNAL", "THIN_WINDOW") and math.isnan(log.days[5][8])
    # the 20 counted days are 0..4 and 6..20: index 21 is the first with a median, index 20 is still warming up
    assert log.days[20][11] == "WARMUP_M20" and log.days[21][11] != "WARMUP_M20", "one thin day pushes the first signal day back by one"


def test_a4_an_empty_window_is_thin_and_the_minimum_is_a_spec_field() -> None:
    _, log = one(DaySpec(window=False))
    assert decision(log) == ("NO_SIGNAL", "THIN_WINDOW") and row(log)[7] == 0
    sparse = DaySpec(fill=None)  # the four named ticks: four distinct minutes (0, 10, 20, 59)
    assert one(sparse)[1].days[T][10:] == ("NO_SIGNAL", "THIN_WINDOW")
    assert one(sparse, spec=dataclasses.replace(EUR, min_minutes=4))[1].days[T][10:] == ("ENTRY", "SIGNAL")
    assert one(sparse, spec=dataclasses.replace(EUR, min_minutes=5))[1].days[T][10:] == ("NO_SIGNAL", "THIN_WINDOW")


# ------------------------------------------------------------------------------------------ v0.5 (D-102) G9 counter
def _g9_log(entries: int, defects: int) -> f2.Log:
    log = f2.Log()
    for i in range(entries):
        log.events.append((i, i, "ENTRY", "L", 1, 0, 1, "SIGNAL"))
        reason = "DATA_DEFECT" if i < defects else "TIME_EXIT"
        log.events.append((i, i, "EXIT", "L", 1, 0, 1, reason))
    return log


@pytest.mark.parametrize(("entries", "defects", "unexplained"), [
    (100, 2, False), (100, 3, True), (50, 1, False), (49, 1, True), (0, 0, False), (10, 0, False), (1, 1, True)])
def test_g9_data_defects_more_than_two_percent_is_unexplained(entries: int, defects: int, unexplained: bool) -> None:
    out = f2.g9_data_defects(_g9_log(entries, defects))
    assert out["entries"] == entries and out["data_defect_exits"] == defects and out["unexplained"] is unexplained


def test_g9_counts_stop_defects_and_ignores_other_exits() -> None:
    log = _g9_log(100, 0)
    log.events[1] = (*log.events[1][:7], "SL_DATA_DEFECT")
    log.events[3] = (*log.events[3][:7], "END_OF_TEST")
    log.events[5] = (*log.events[5][:7], "SL")
    assert f2.g9_data_defects(log)["data_defect_exits"] == 1


def test_v04_label_names_are_gone() -> None:
    assert "LATE_EXIT" not in f2.DATA_DEFECT_REASONS and set(f2.DATA_DEFECT_REASONS) == {"DATA_DEFECT", "SL_DATA_DEFECT"}
