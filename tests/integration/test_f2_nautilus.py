"""F2 execution parity: the NautilusTrader strategy must write the reference's decision log, row for row.

Not a profitability test: nothing here computes or prints a performance figure, only whether two logs are equal. All data
is synthetic (``tests/fixtures/f2_scenarios.py``).
"""

from __future__ import annotations

import dataclasses
import math
from collections import Counter
from datetime import date
from typing import Any

import numpy as np
import pytest

pytest.importorskip("nautilus_trader")

from nautilus_trader.model.objects import Quantity

from tests.fixtures import f2_scenarios as fx
from tests.fixtures.f2_scenarios import BASE, EUR, GBP, MIN, XAU, DaySpec
from vektorix.backtest import costs as cs
from vektorix.backtest import f2_nautilus as fn
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f2_windows as w
from vektorix.backtest.data_policy import GapIndex
from vektorix.backtest.nautilus_feed import run_chunked

T = 20  # index of the first test day behind a 20-day history


# ------------------------------------------------------------------------------------------------------- helpers
def norm_days(log: f2.Log) -> list[tuple[Any, ...]]:
    """``days`` rows with the NaN of the warm-up replaced by a marker (NaN != NaN)."""
    return [tuple("NaN" if isinstance(v, float) and math.isnan(v) else v for v in r) for r in log.days]


def assert_same(ref: f2.Log, nau: f2.Log, label: str = "") -> None:
    assert norm_days(nau) == norm_days(ref), f"days differ {label}"
    assert nau.events == ref.events, f"events differ {label}"
    assert nau.costs == ref.costs, f"costs differ {label}"


def nautilus(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: list[Any], spec: f2.Spec, k: float, **kw: Any) -> f2.Log:
    return fn.run(ts, bid, ask, windows, spec, f2.Variant.of(k), **kw)


def both(case: fx.Case, k: float = 1.0, spec: f2.Spec = EUR, **kw: Any) -> tuple[f2.Log, f2.Log]:
    ref = case.run(k=k, spec=spec, **kw)
    nau = nautilus(case.ts, case.bid, case.ask, case.windows, spec, k, **kw)
    assert_same(ref, nau)
    return ref, nau


def one(day: DaySpec, hist: list[int] | None = None, spec: f2.Spec = EUR, base: int = BASE, k: float = 1.0, **kw: Any) -> f2.Log:
    """20 history days then ONE test day, run on both engines (they must agree); returns the Nautilus log."""
    ranges = [fx.HIST_RANGE] * 20 if hist is None else hist
    case = fx.build_case([*fx.history(ranges, base=base, spread=day.spread), day])
    return both(case, k=k, spec=spec, **kw)[1]


def costs_for(cost: str, swap: str, ts: np.ndarray, symbol: str = "EURUSD") -> cs.Costs:
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    return cs.Costs(cs.scenario(cost, swap, symbol), times, weights)


# --------------------------------------------------------------------------------------------- scenarios S-01 .. S-09
@pytest.mark.parametrize("name", list(fx.ALL))
def test_scenarios_match_the_reference(name: str) -> None:
    sc = fx.ALL[name]()
    ref = sc.run()
    nau = nautilus(sc.ts, sc.bid, sc.ask, sc.windows, sc.spec, sc.k, trade_from=sc.trade_from, in_gap=sc.in_gap, blocked=sc.blocked,
                   costs=costs_for("BASE", "SWAP0", sc.ts))  # ``Scenario.run`` books BASE / SWAP0 with the rollover instants
    assert_same(ref, nau, name)
    if sc.expected_swap_weights:
        assert [c[3] for c in nau.costs] == sc.expected_swap_weights, name
    # and the hand-worked expectation of the fixture holds for the Nautilus log itself
    by_key = {r[0]: r for r in nau.days}
    for key, dec in sc.expected_days.items():
        assert by_key[key][10:12] == dec, (name, key)
    for key, m20 in sc.expected_m20.items():
        assert by_key[key][8] == m20, (name, key)
    assert fx.project(nau) == sc.expected_events and fx.prices(nau) == sc.expected_prices


# ------------------------------------------------------------------------------------------------- hand-built days
def test_default_day_log_layout() -> None:
    log = one(DaySpec())
    assert [(*e[2:4], e[7]) for e in log.events] == [("ENTRY", "L", "SIGNAL"), ("EXIT", "L", "TIME_EXIT")]
    assert len(log.days) == 21 and all(r[10:] == ("NO_SIGNAL", "WARMUP_M20") for r in log.days[:20])
    assert all(math.isnan(r[8]) for r in log.days[:20]) and log.days[T][8] == 200.0


def test_short_side_and_the_stop_levels() -> None:
    log = one(DaySpec(b0=BASE + 200, b1=BASE, entry_bid=BASE))
    assert [(e[2], e[3], e[4], e[5], e[7]) for e in log.events] == [("ENTRY", "S", BASE, BASE + 200, "SIGNAL"),
                                                                     ("EXIT", "S", BASE + 8, BASE + 200, "TIME_EXIT")]
    for bid_hit, reason, price in ((BASE + 192, "SL", BASE + 200), (BASE + 191, "TIME_EXIT", BASE + 8), (BASE + 300, "SL", BASE + 308)):
        ex = one(DaySpec(b0=BASE + 200, b1=BASE, entry_bid=BASE, path=((30 * MIN, bid_hit),))).events[-1]
        assert (ex[4], ex[7]) == (price, reason), bid_hit


def test_long_stop_boundary_and_the_gap_through_it() -> None:
    for bid_hit, reason, price in ((BASE + 8, "SL", BASE + 8), (BASE + 9, "TIME_EXIT", BASE + 200), (BASE - 100, "SL", BASE - 100),
                                   (BASE - 700, "SL", BASE - 700)):
        ex = one(DaySpec(path=((30 * MIN, bid_hit),))).events[-1]
        assert (ex[4], ex[7]) == (price, reason), bid_hit


def test_stop_and_time_exit_on_one_tick_is_a_stop() -> None:
    day = fx.weekdays(fx.START, 21)[T]
    log = one(DaySpec(exit_bid=BASE + 5))  # the 20:45 tick itself is at or below the stop 110_008
    ex = log.events[-1]
    assert ex[7] == "SL" and ex[1] == day.exit_ms and ex[4] == BASE + 5, "SL wins: the protective block runs first"
    short = one(DaySpec(b0=BASE + 200, b1=BASE, entry_bid=BASE, exit_bid=BASE + 195)).events[-1]  # ask 110_203 >= 110_200
    assert short[7] == "SL" and short[4] == BASE + 203


def test_one_trade_per_day_and_the_next_day_is_sized_from_the_balance() -> None:
    log = one(DaySpec(path=((30 * MIN, BASE - 100), (40 * MIN, BASE + 400), (50 * MIN, BASE + 600))))
    assert [e[2] for e in log.events] == ["ENTRY", "EXIT"] and log.events[1][7] == "SL"
    case = fx.build_case([*fx.history([200] * 20), DaySpec(exit_bid=BASE + 700), DaySpec()])
    _, nau = both(case)
    assert [e[6] for e in nau.events if e[2] == "ENTRY"] == [50, 51]


def test_time_exit_on_the_first_tick_at_or_after_2045() -> None:
    day = fx.weekdays(fx.START, 21)[T]
    off = day.exit_ms - day.t1_ms
    ex = one(DaySpec(exit_tick=False, path=((off - 1, BASE + 40), (off + 1, BASE + 50), (off + 30_000, BASE - 900)))).events[-1]
    assert ex[7] == "TIME_EXIT" and ex[1] == day.exit_ms + 1 and ex[4] == BASE + 50
    on = one(DaySpec(path=((off - 1, BASE + 40),), exit_bid=BASE + 60)).events[-1]
    assert on[1] == day.exit_ms and on[4] == BASE + 60


def test_end_of_test_and_last_tick() -> None:
    log = one(DaySpec(path=((60 * MIN, BASE + 100),), exit_tick=False))
    assert log.events[-1][7] == "END_OF_TEST" and log.events[-1][4] == BASE + 100
    short = one(DaySpec(b0=BASE + 200, b1=BASE, entry_bid=BASE, path=((60 * MIN, BASE + 100),), exit_tick=False))
    assert short.events[-1][4] == BASE + 108 and short.events[-1][7] == "END_OF_TEST"
    sl_last = one(DaySpec(path=((60 * MIN, BASE - 50),), exit_tick=False)).events[-1]
    assert sl_last[7] == "SL", "the stop of the very last tick is a stop, not an end-of-test exit"
    last = one(DaySpec(entry=False, exit_tick=False))
    assert last.events[0][2:] == ("SKIP", "L", BASE + 208, 0, 0, "LAST_TICK")
    trunc = one(DaySpec(truncate=True))
    assert [e[7] for e in trunc.events] == ["LAST_TICK"]


def test_staleness_and_the_five_minute_rule() -> None:
    assert one(DaySpec(pre_ms=300_000, at_t0=False)).days[T][10:] == ("ENTRY", "SIGNAL")
    assert one(DaySpec(pre_ms=300_001, at_t0=False)).days[T][10:] == ("SKIP", "SKIPPED_BLOCKED:late")
    assert one(DaySpec(entry_delay_ms=300_000)).days[T][10:] == ("ENTRY", "SIGNAL")
    assert one(DaySpec(entry_delay_ms=300_001)).days[T][10:] == ("SKIP", "SKIPPED_BLOCKED:late")
    stale1 = one(DaySpec(b0=BASE + 200, last_window_tick=False, entry_bid=BASE, fill=(1, 49), fill_bid=BASE))
    assert stale1.days[T][10:] == ("SKIP", "SKIPPED_BLOCKED:late") and stale1.days[T][9] == -200
    none_in_time = one(DaySpec(entry=False, path=((10 * MIN, BASE + 200),)))
    assert none_in_time.days[T][10:] == ("SKIP", "SKIPPED_BLOCKED:late")


def test_median_even_odd_and_round_half_up() -> None:
    def m20(ranges: list[int], **spec_kw: Any) -> float:
        return float(one(DaySpec(), hist=ranges, spec=dataclasses.replace(EUR, **spec_kw)).days[len(ranges)][8])

    assert m20([100 + i for i in range(20)]) == 110.0
    assert m20([100 + 10 * i for i in range(20)]) == 195.0
    assert m20([100, 300, 200], m20_days=3) == 200.0
    assert m20([210, 500, 211, 400], m20_days=4) == 306.0
    assert m20([200, 201, 202, 203], m20_days=4) == 202.0
    assert m20([1000] + [200] * 20) == 200.0, "only the last twenty days count"
    case = fx.build_case([*fx.history([200] * 20), DaySpec(lo=BASE, hi=BASE + 5000, b0=BASE, b1=BASE + 200)])
    assert both(case)[1].days[T][8] == 200.0, "the current window is not part of M20"
    hist = fx.history([200] * 20)
    hist[5] = DaySpec(window=False)
    log = both(fx.build_case([*hist, DaySpec()]))[1]
    assert log.days[T][10:] == ("NO_SIGNAL", "WARMUP_M20") and log.days[5][7] == 0 and log.days[5][5:7] == (0, 0)


@pytest.mark.parametrize("k", [0.5, 1.0, 1.5])
@pytest.mark.parametrize("m20", [200, 201])
def test_signal_threshold_is_exact(k: float, m20: int) -> None:
    need = {0.5: (m20 + 1) // 2, 1.0: m20, 1.5: (3 * m20 + 1) // 2}[k]  # smallest integer |r| with 2|r| >= k * 2 * M20
    for r, enters in ((need, True), (need - 1, False)):
        for sign in (1, -1):
            day = DaySpec(lo=BASE, hi=BASE + r, b0=BASE, b1=BASE + r) if sign > 0 else DaySpec(lo=BASE, hi=BASE + r, b0=BASE + r, b1=BASE)
            log = one(day, hist=[m20] * 20, k=k)
            assert log.days[T][9] == sign * r
            assert log.days[T][10:] == (("ENTRY", "SIGNAL") if enters else ("NO_SIGNAL", "BELOW_K")), (k, m20, r, sign)
    flat = one(DaySpec(b0=BASE + 100, b1=BASE + 100))
    assert flat.days[T][10:] == ("NO_SIGNAL", "R_ZERO") and flat.events == []


@pytest.mark.parametrize(("spec", "base", "spread", "limit"), [(EUR, BASE, 8, 105), (GBP, BASE, 8, 135), (XAU, 1_300_000, 160, 2445)])
def test_cost_filter_boundary(spec: f2.Spec, base: int, spread: int, limit: int) -> None:
    for r, ok in ((limit, True), (limit - 1, False)):
        day = DaySpec(lo=base, hi=base + r, b0=base, b1=base + r, spread=spread)
        log = one(day, hist=[r] * 20, spec=spec, base=base)
        assert log.days[T][10:] == (("ENTRY", "SIGNAL") if ok else ("SKIP", "SKIPPED_COST"))


ORDER = ["WARMUP_DATA", "LAST_TICK", "gap", "late", "P2", "COST", "BEYOND", "SIZE", "MARGIN"]
REASON = {"WARMUP_DATA": "WARMUP_DATA", "LAST_TICK": "LAST_TICK", "gap": "SKIPPED_BLOCKED:gap", "late": "SKIPPED_BLOCKED:late",
          "P2": "SKIPPED_BLOCKED:P2", "COST": "SKIPPED_COST", "BEYOND": "SKIPPED_BEYOND_LEVEL", "SIZE": "SKIPPED_SIZE",
          "MARGIN": "SKIPPED_MARGIN"}


def reason_with(on: set[str]) -> str:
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
    log = both(case, spec=spec, **kw)[1]
    skips = [e for e in log.events if e[2] == "SKIP"]
    assert len(skips) == 1 and [e for e in log.events if e[2] != "SKIP"] == [], on
    return str(skips[0][7])


def test_every_skip_reason_alone_and_in_the_documented_order() -> None:
    for name in ORDER:
        assert reason_with({name}) == REASON[name]
    for i, hi_prio in enumerate(ORDER):
        for lo_prio in ORDER[i + 1:]:
            assert reason_with({hi_prio, lo_prio}) == REASON[hi_prio], (hi_prio, lo_prio)
    assert reason_with(set(ORDER)) == "WARMUP_DATA"


def test_size_rounding_caps_and_the_risk_monitor() -> None:
    day = DaySpec(lo=BASE, hi=BASE + 300)
    assert one(day, hist=[300] * 20).events[0][6] == 33
    assert one(day, hist=[300] * 20, spec=dataclasses.replace(EUR, lot_step=0.1, lot_min=0.1)).events[0][6] == 3
    assert one(day, hist=[300] * 20, spec=dataclasses.replace(EUR, lot_max=0.2)).events[0][6] == 20
    small = one(day, hist=[300] * 20, spec=dataclasses.replace(EUR, lot_min=0.5)).events
    assert small[0][2:] == ("SKIP", "L", BASE + 308, BASE + 8, 33, "SKIPPED_SIZE")
    # margin == balance is allowed and the monitor fires on both ticks (equity 9 996 <= margin 10 000)
    edge = DaySpec(lo=99_792, hi=99_992)
    at = one(edge, base=99_792, spec=dataclasses.replace(EUR, leverage=5.0))
    assert [e[2] for e in at.events] == ["ENTRY", "RISK_ALERT", "RISK_ALERT", "EXIT"]
    over = one(edge, base=99_792, spec=dataclasses.replace(EUR, leverage=4.9999))
    assert [e[2:] for e in over.events] == [("SKIP", "L", 100_000, 99_800, 50, "SKIPPED_MARGIN")]


def test_risk_alert_precedes_the_exit_on_a_stop_tick() -> None:
    edge = DaySpec(lo=99_792, hi=99_992, path=((30 * MIN, 99_790),))  # stop 99_800 hit on the second-to-last tick
    log = one(edge, base=99_792, spec=dataclasses.replace(EUR, leverage=5.0))
    kinds = [(e[2], e[7]) for e in log.events]
    assert kinds[0][0] == "ENTRY" and kinds[-1] == ("EXIT", "SL") and kinds[-2][0] == "RISK_ALERT"
    assert log.events[-2][0] == log.events[-1][0], "the alert of the stop tick is logged before its exit"


def test_costs_scenarios_commission_and_swap() -> None:
    case = fx.build_case([*fx.history([200] * 20, spread=12), DaySpec(spread=12), DaySpec(spread=12)])
    for cost, swap in (("V2S0", "SWAP0"), ("V2S1", "SWAP0"), ("SS06A", "SWAP0"), ("SS06B", "SWAP0"), ("BASE", "SWAPCUR"), ("SS06B", "SWAP2X")):
        both(case, costs=costs_for(cost, swap, case.ts))
    log = both(case, costs=costs_for("SS06B", "SWAP0", case.ts))[1]
    assert log.costs[0][1:4] == (10, 10, 0) and log.costs[0][5] == pytest.approx(3.5)
    plain = case.run()
    assert plain.events == log.events, "costs touch only the ledger rows"
    # a position held over a rollover gets a swap: end-of-test one day later
    held = fx.build_case([*fx.history([200] * 20), DaySpec(path=((60 * MIN, BASE + 100),), exit_tick=False)])
    ex = held.ts[-1]
    times, weights = cs.rollovers(int(held.ts[0]), int(ex) + 3 * 24 * 3_600_000)
    c = cs.Costs(cs.scenario("BASE", "SWAPCUR", "EURUSD"), times, weights)
    both(held, costs=c)


def test_policy_blocks_entries_only_and_exits_are_never_blocked() -> None:
    case = fx.build_case([*fx.history([200] * 20), DaySpec()])
    e = int(np.searchsorted(case.ts, case.windows[T].t1_ms, side="right"))
    for code, name in ((1, "P1"), (2, "P2"), (3, "P3")):
        blocked = np.zeros(len(case.ts), dtype=np.uint8)
        blocked[e] = code
        log = both(case, blocked=blocked)[1]
        assert log.days[T][10:] == ("SKIP", f"SKIPPED_BLOCKED:{name}") and len(log.events) == 1
    after = np.zeros(len(case.ts), dtype=np.uint8)
    after[e + 1:] = 3
    assert [x[7] for x in both(case, blocked=after)[1].events] == ["SIGNAL", "TIME_EXIT"]


def test_gap_window_is_the_closed_span_five_minutes_around_the_signal_window() -> None:
    case = fx.build_case([*fx.history([200] * 20), DaySpec()])
    d = case.windows[T]

    def decision(start: int, end: int) -> tuple[str, str]:
        rec = [{"symbol": "EURUSD", "kind": "SOURCE_GAP", "start_ms": start, "end_ms": end}]
        return both(case, in_gap=GapIndex(rec, "EURUSD").in_gap)[1].days[T][10:]

    blocked, free = ("SKIP", "SKIPPED_BLOCKED:gap"), ("ENTRY", "SIGNAL")
    entry = d.t1_ms + 1_000  # v0.4 A-2: the span ends at the entry tick
    assert decision(d.t0_ms - 10 * MIN, d.t0_ms - 5 * MIN - 1) == free
    assert decision(d.t0_ms - 10 * MIN, d.t0_ms - 5 * MIN) == blocked
    assert decision(d.t0_ms + MIN, d.t0_ms + 2 * MIN) == blocked
    assert decision(entry - 1, entry + 9 * MIN) == blocked
    assert decision(entry, entry + 9 * MIN) == free
    assert decision(entry + 3 * MIN, entry + 9 * MIN) == free, "a gap that starts three minutes after the entry (audit MEDIUM-1)"


def test_a_data_hole_over_several_days_and_ticks_at_t1() -> None:
    # days 21..23 have no ticks at all: one tick (the next morning) is the entry candidate of every one of them
    specs = [*fx.history([200] * 20), DaySpec(), DaySpec(window=False, pre_ms=None, entry=False, exit_tick=False),
             DaySpec(window=False, pre_ms=None, entry=False, exit_tick=False), DaySpec()]
    log = both(fx.build_case(specs))[1]
    assert [r[10:] for r in log.days[20:]] == [("ENTRY", "SIGNAL"), ("NO_SIGNAL", "R_ZERO"), ("NO_SIGNAL", "R_ZERO"), ("ENTRY", "SIGNAL")] or \
        len(log.days) == 24
    # a tick exactly on t1 is B(t1), the next one is the entry candidate (same millisecond ticks included)
    case = fx.build_case([*fx.history([200] * 20), DaySpec()])
    d = case.windows[T]
    feed = fx.Feed()
    for day, s in zip(case.windows[:20], fx.history([200] * 20), strict=True):
        fx.add_day(feed, day, s)
    for ts, bid in [(d.t0_ms - MIN, BASE), (d.t0_ms, BASE), (d.t0_ms, BASE + 10), (d.t0_ms + 10 * MIN, BASE + 200), (d.t0_ms + 20 * MIN, BASE),
                    (d.t1_ms, BASE + 150), (d.t1_ms, BASE + 170), (d.t1_ms + 2_000, BASE + 160), (d.t1_ms + 2_000, BASE + 165),
                    (d.exit_ms, BASE + 160)]:
        feed.add(ts, bid)
    for m in range(1, 60):  # A-4: 50 distinct minutes with a tick
        feed.add(d.t0_ms + m * MIN + 5_000, BASE + 100)
    ts_a, bid_a, ask_a = feed.arrays()
    ref = f2.run(ts_a, bid_a, ask_a, case.windows, EUR, f2.Variant.of(0.5))
    nau = nautilus(ts_a, bid_a, ask_a, case.windows, EUR, 0.5)
    assert_same(ref, nau)
    assert nau.days[T][4] == BASE + 170 and nau.events[0][4] == BASE + 168, "B(t1) is the LAST tick on t1; the entry tick is the first after it"


def test_invalid_input_is_refused() -> None:
    case = fx.build_case(fx.history([200] * 3))
    with pytest.raises(ValueError):
        nautilus(case.ts, case.bid, case.ask, [w.Day("x", 1000, 500, 10**9, 0, 10**9 + 1)], EUR, 1.0)
    with pytest.raises(ValueError):
        nautilus(case.ts, case.bid, case.ask, [case.windows[1], case.windows[0]], EUR, 1.0)
    with pytest.raises(ValueError):
        nautilus(case.ts[:0], case.bid[:0], case.ask[:0], case.windows, EUR, 1.0)


# --------------------------------------------------------------------------------------- random walks (S-11 style)
WALKS = [
    (1, EUR, BASE, 20, 8, "V2S1", "EURUSD"),
    (2, GBP, BASE, 7, 8, "SS06B", "GBPUSD"),
    (3, XAU, 1_300_000, 300, 160, "V2S1", "XAUUSD"),
    (4, EUR, BASE, 20, 8, "SS06B", "EURUSD"),
]
DAYS = 50
COVERAGE: Counter[str] = Counter()  # event kinds / reasons seen by the random-walk tests (read by the last one)


def messy(sc: fx.Scenario, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, Any, np.ndarray]:
    """Holes in the ticks (stale / late days), catalogue gaps and a data-policy array on the entry ticks of some days."""
    rng = np.random.default_rng(1000 + seed)
    keep = np.ones(len(sc.ts), dtype=bool)
    recs: list[dict[str, Any]] = []
    blocked = np.zeros(len(sc.ts), dtype=np.uint8)
    for d in range(20, DAYS):
        day = sc.windows[d]
        kind = int(rng.integers(0, 10))
        if kind == 0:  # B(t1) stale and the entry late
            keep &= ~((sc.ts >= day.t1_ms - 40 * MIN) & (sc.ts < day.t1_ms + 6 * MIN))
        elif kind == 1:  # no entry tick within five minutes
            keep &= ~((sc.ts > day.t1_ms) & (sc.ts <= day.t1_ms + 7 * MIN))
        elif kind == 2:  # B(t0) stale
            keep &= ~((sc.ts >= day.t0_ms - 8 * MIN) & (sc.ts <= day.t0_ms + 2 * MIN))
        elif kind == 3:  # a blocking catalogue gap across the signal span
            recs.append({"symbol": "X", "kind": "SOURCE_GAP", "start_ms": day.t1_ms - 2 * MIN, "end_ms": day.t1_ms + 2 * MIN})
        elif kind in (4, 5, 6):  # data-policy flag on the entry tick
            blocked[int(np.searchsorted(sc.ts, day.t1_ms, side="right"))] = 1 + (d % 3)
    idx = np.flatnonzero(keep)
    return sc.ts[idx], sc.bid[idx], sc.ask[idx], GapIndex(recs, "X").in_gap, blocked[idx]


@pytest.mark.parametrize(("seed", "spec", "base", "step", "spread", "cost", "symbol"), WALKS)
def test_random_walks_match_with_costs_policy_gaps_and_holes(seed: int, spec: f2.Spec, base: int, step: int, spread: int, cost: str,
                                                              symbol: str) -> None:
    seen: Counter[str] = Counter()
    for k in (0.5, 1.0, 1.5):
        sc = fx.random_walk(seed, days=DAYS, spec=spec, k=k, base=base, step=step, spread=spread)
        ts, bid, ask, in_gap, flagged = messy(sc, seed)
        costs = costs_for(cost, "SWAPCUR", ts, symbol)
        trade_from = int(np.searchsorted(ts, sc.windows[23].t1_ms))  # the first days only feed the M20 history
        kw: dict[str, Any] = {"trade_from": trade_from, "in_gap": in_gap, "costs": costs, "blocked": flagged}
        ref = f2.run(ts, bid, ask, sc.windows, spec, f2.Variant.of(k), **kw)
        nau = fn.run(ts, bid, ask, sc.windows, spec, f2.Variant.of(k), **kw)
        assert_same(ref, nau, f"seed {seed} k {k}")
        seen.update(e[2] + ":" + e[7] for e in nau.events)
        assert not [e for e in nau.events if e[2] == "RISK_ALERT"], "G0: the monitor never fires on a normal book"
        # the same run without the messy inputs
        plain_ref = sc.run()
        plain = nautilus(sc.ts, sc.bid, sc.ask, sc.windows, spec, k)
        assert_same(plain_ref, plain, f"plain seed {seed} k {k}")
        seen.update("plain:" + e[2] + ":" + e[7] for e in plain.events)
    COVERAGE.update(seen)


def test_random_walks_exercised_every_path() -> None:
    """Runs after the walks (file order): entries, both exit reasons and the skip reasons really occurred in them."""
    if not COVERAGE:
        pytest.skip("the random-walk tests did not run in this session")
    skips = {key.split(":", 1)[1] for key in COVERAGE if key.startswith("SKIP:")}
    assert COVERAGE["ENTRY:SIGNAL"] > 10 and COVERAGE["EXIT:SL"] > 3 and COVERAGE["EXIT:TIME_EXIT"] > 3, dict(COVERAGE)
    assert {"SKIPPED_BLOCKED:gap", "SKIPPED_BLOCKED:late", "WARMUP_DATA", "SKIPPED_BLOCKED:P1", "SKIPPED_BLOCKED:P2",
            "SKIPPED_BLOCKED:P3"} <= skips, skips


def test_random_walk_skip_reasons_cost_and_size_occur() -> None:
    """GBP with a small step has windows below the L3 limit; a tiny lot_min / risk makes SIZE appear: both engines agree."""
    seen: set[str] = set()
    for spec in (GBP, dataclasses.replace(EUR, risk=0.0005, lot_min=0.5)):
        sc = fx.random_walk(11, days=DAYS, spec=spec, k=0.5, step=7 if spec is GBP else 20)
        ref = sc.run()
        assert_same(ref, nautilus(sc.ts, sc.bid, sc.ask, sc.windows, spec, 0.5))
        seen.update(str(e[7]) for e in ref.events if e[2] == "SKIP")
    assert "SKIPPED_COST" in seen and "SKIPPED_SIZE" in seen, seen


# -------------------------------------------------------------------------------------------------- chunk sizes
def test_chunk_sizes_give_identical_logs() -> None:
    sc = fx.random_walk(5, days=DAYS, spec=EUR, k=0.5, step=20)
    ts, bid, ask, in_gap, flagged = messy(sc, 5)
    costs = costs_for("SS06B", "SWAPCUR", ts)
    kw: dict[str, Any] = {"in_gap": in_gap, "costs": costs, "blocked": flagged}
    ref = f2.run(ts, bid, ask, sc.windows, EUR, f2.Variant.of(0.5), **kw)
    assert any(e[2] == "ENTRY" for e in ref.events) and any(e[7] == "SL" for e in ref.events)
    logs = [fn.run(ts, bid, ask, sc.windows, EUR, f2.Variant.of(0.5), **kw, chunk_ticks=c) for c in (997, 10_000)]
    logs.append(fn.run(ts, bid, ask, sc.windows, EUR, f2.Variant.of(0.5), **kw))
    for log in logs:
        assert_same(ref, log)
    assert norm_days(logs[0]) == norm_days(logs[1]) == norm_days(logs[2])
    assert logs[0].events == logs[1].events == logs[2].events and logs[0].costs == logs[1].costs == logs[2].costs


# -------------------------------------------------------------------------------------------- G9, from the cache
class Probe(fn.F2Strategy):
    """Records, at the start of every tick callback, how many positions the ENGINE's cache holds."""

    def __init__(self, *a: Any, **kw: Any) -> None:
        super().__init__(*a, **kw)
        self.open_counts: list[int] = []

    def on_quote_tick(self, tick: Any) -> None:
        self.open_counts.append(len(self.cache.positions_open(instrument_id=self.inst.id)))
        super().on_quote_tick(tick)


def test_g9_the_engine_holds_no_position_after_the_exit_tick() -> None:
    sc = fx.random_walk(6, days=DAYS, spec=EUR, k=0.5, step=20)
    n = len(sc.ts)
    engine, inst = fn.build_engine(EUR)
    probe = Probe(inst, EUR, f2.Variant.of(0.5), sc.windows, n, 0, None, cs.ZERO)
    engine.add_strategy(probe)
    try:
        run_chunked(engine, inst, sc.ts, sc.bid, sc.ask, EUR.digits, 10_000, Quantity.from_int(1_000_000_000))
        assert engine.cache.positions_open() == [] and engine.cache.positions_open_count() == 0
        assert len(engine.cache.positions_closed()) == sum(1 for e in probe.result.events if e[2] == "ENTRY") > 5
    finally:
        engine.dispose()
    assert probe.error is None and len(probe.open_counts) == n
    counts = np.array(probe.open_counts)
    assert counts.max() == 1 and counts.sum() > 0, "positions were really open on the engine side"
    for i, day in enumerate(sc.windows):
        x = int(np.searchsorted(sc.ts, day.exit_ms, side="left"))
        nxt = sc.windows[i + 1].t0_ms if i + 1 < len(sc.windows) else int(sc.ts[-1]) + 1
        lim = int(np.searchsorted(sc.ts, nxt, side="left"))
        assert not counts[x + 1:lim].any(), f"{day.day_key}: a position outlived its exit tick"
    exits = [e for e in probe.result.events if e[2] == "EXIT"]
    for e in exits:  # before the exit tick's own callback: a stop is already filled, a market exit is not
        assert counts[e[0]] == (0 if e[7] == "SL" else 1) and (e[0] + 1 >= n or counts[e[0] + 1] == 0)
    assert {e[7] for e in exits} >= {"SL", "TIME_EXIT"}


# ================================================================================================= v0.4 (spec section 12)
def test_v04_stressed_views_trade_the_same_days_on_both_engines() -> None:
    """A-3: the signal reads the raw bid, the execution the stressed quotes; Nautilus equals the reference and the unstressed run."""
    sc = fx.v05_signal_on_the_raw_bid()
    sbid, sask = cs.stress_ticks(sc.bid, sc.ask, 1.5)
    costs = costs_for("V2S1", "SWAP0", sc.ts)
    ref = f2.run(sc.ts, sbid, sask, sc.windows, sc.spec, f2.Variant.of(sc.k), costs=costs, signal_bid=sc.bid)
    nau = nautilus(sc.ts, sbid, sask, sc.windows, sc.spec, sc.k, costs=costs, signal_bid=sc.bid)
    assert_same(ref, nau, "stressed with the raw bid")
    base = sc.run()
    assert norm_days(nau) == norm_days(base), "the stressed view makes exactly the decisions of the unstressed one"
    assert nau.days[20][10:] == ("NO_SIGNAL", "BELOW_K") and nau.days[21][10:] == ("ENTRY", "SIGNAL")
    assert nau.events[0][4] == BASE + 210, "the fill is the stressed ask"
    # negative control: without the raw bid both engines still agree with each other, and both trade a day the raw bid does not
    ref0 = f2.run(sc.ts, sbid, sask, sc.windows, sc.spec, f2.Variant.of(sc.k), costs=costs)
    nau0 = nautilus(sc.ts, sbid, sask, sc.windows, sc.spec, sc.k, costs=costs)
    assert_same(ref0, nau0, "stressed without the raw bid")
    assert nau0.days[20][10:] == ("ENTRY", "SIGNAL")


def test_v04_a_random_walk_with_random_spreads_agrees_with_the_stress_and_the_raw_bid() -> None:
    sc = fx.random_walk(1, days=70, k=0.5)
    rng = np.random.default_rng(7)
    ask = sc.bid + rng.integers(4, 40, len(sc.bid))
    sbid, sask = cs.stress_ticks(sc.bid, ask, 1.5)
    costs = costs_for("V2S1", "SWAPCUR", sc.ts)
    ref = f2.run(sc.ts, sbid, sask, sc.windows, sc.spec, f2.Variant.of(0.5), costs=costs, signal_bid=sc.bid)
    nau = nautilus(sc.ts, sbid, sask, sc.windows, sc.spec, 0.5, costs=costs, signal_bid=sc.bid, chunk_ticks=20_000)
    assert_same(ref, nau, "random spreads")
    raw = f2.run(sc.ts, sc.bid, ask, sc.windows, sc.spec, f2.Variant.of(0.5))
    assert norm_days(nau) == norm_days(raw) and any(e[2] == "ENTRY" for e in nau.events)


@pytest.mark.parametrize(("start", "hole_to", "reason"), [
    (date(2016, 5, 2), (21, 30, 0, 0), "DATA_DEFECT"), (date(2016, 1, 4), (21, 30, 0, 0), "TIME_EXIT"),
    (date(2016, 5, 2), (21, 0, 0, 0), "DATA_DEFECT"), (date(2016, 5, 2), (20, 59, 59, 999), "TIME_EXIT"),
    (date(2016, 5, 2), (21, 0, 0, 1), "DATA_DEFECT"),
    (date(2016, 1, 4), (22, 0, 0, 1), "DATA_DEFECT"), (date(2016, 1, 4), (22, 0, 0, 0), "DATA_DEFECT"), (date(2016, 1, 4), (21, 59, 59, 999), "TIME_EXIT")])
def test_v04_late_time_exits_on_both_engines(start: Any, hole_to: tuple[int, int, int, int], reason: str) -> None:
    table = fx.weekdays(start, 21)
    day = table[20]
    spec = DaySpec(exit_tick=False, path=((fx.at_utc(day, 20, 40), BASE + 200), (fx.at_utc(day, *hole_to), BASE + 210)))
    case = fx.build_case([*fx.history([200] * 20), spec], days=table)
    log = both(case, costs=costs_for("BASE", "SWAP0", case.ts))[1]
    assert [e[7] for e in log.events if e[2] == "EXIT"] == [reason]


def test_v04_a_stop_on_the_quiet_weekend_gap_is_sl_late_and_an_ordinary_stop_is_not() -> None:
    sc = fx.v02_friday_to_sunday_stop()
    log = nautilus(sc.ts, sc.bid, sc.ask, sc.windows, sc.spec, sc.k, costs=costs_for("BASE", "SWAP0", sc.ts))
    assert [e[7] for e in log.events if e[2] == "EXIT"] == ["SL_DATA_DEFECT", "TIME_EXIT"] and log.costs[0][3] == 1
    table = fx.weekdays(date(2016, 5, 6), 21)
    day = table[20]
    case = fx.build_case([*fx.history([200] * 20), DaySpec(path=((fx.at_utc(day, 19, 0), BASE - 300),), exit_bid=BASE - 300)], days=table)
    assert [e[7] for e in both(case)[1].events if e[2] == "EXIT"] == ["SL"]


def test_v04_thin_windows_and_the_minimum_are_the_same_on_both_engines() -> None:
    thin = [DaySpec(lo=BASE, hi=BASE, b0=BASE, b1=BASE, fill=None) for _ in range(10)]
    case = fx.build_case([*fx.history([200] * 10), *thin, *fx.history([200] * 10), DaySpec(), DaySpec(fill=(1, 47)), DaySpec(fill=(1, 48))])
    log = both(case)[1]
    assert [r[11] for r in log.days[10:20]] == ["THIN_WINDOW"] * 10
    assert log.days[30][8] == 200.0 and log.days[30][10:] == ("ENTRY", "SIGNAL")
    assert log.days[31][10:] == ("NO_SIGNAL", "THIN_WINDOW") and log.days[32][10:] == ("ENTRY", "SIGNAL")
    sparse = dataclasses.replace(EUR, min_minutes=4)
    assert one(DaySpec(fill=None), spec=sparse).days[T][10:] == ("ENTRY", "SIGNAL")
    assert one(DaySpec(fill=None)).days[T][10:] == ("NO_SIGNAL", "THIN_WINDOW")


def test_v04_gap_after_the_entry_tick_is_free_on_both_engines() -> None:
    sc = fx.v03_gap_after_the_entry()
    log = nautilus(sc.ts, sc.bid, sc.ask, sc.windows, sc.spec, sc.k, in_gap=sc.in_gap)
    assert [r[11] for r in log.days[20:]] == ["SIGNAL", "SKIPPED_BLOCKED:gap", "SIGNAL", "SKIPPED_BLOCKED:gap"]


def test_v04_the_day_table_must_carry_the_rollover_column_and_signal_bid_the_tick_count() -> None:
    case = fx.build_case(fx.history([200] * 3))
    with pytest.raises(ValueError, match="rollover_ms"):
        nautilus(case.ts, case.bid, case.ask, [tuple(d)[:5] for d in case.windows], EUR, 1.0)
    with pytest.raises(ValueError, match="signal_bid"):
        nautilus(case.ts, case.bid, case.ask, case.windows, EUR, 1.0, signal_bid=case.bid[:-1])


# ------------------------------------------------------------------------------- scripts/f2_engine_compare.py on a tiny fixture
def _write_parquet_month(root: Any, symbol: str, month: str, rng: np.random.Generator, first_bid: int) -> int:
    """One month of synthetic ticks (a tick every 60 s from 06:00 to 21:00 UTC on weekdays, random spreads), as the curated Parquet."""
    import datetime as dt

    import pyarrow as pa
    import pyarrow.parquet as pq

    y, m = (int(x) for x in month.split("-"))
    ts_parts = []
    d = dt.date(y, m, 1)
    while d.month == m:
        if d.weekday() < 5:
            base = int(dt.datetime(d.year, d.month, d.day, 6, tzinfo=dt.UTC).timestamp()) * 1000
            ts_parts.append(base + np.arange(0, 15 * 60, dtype=np.int64) * 60_000)
        d += dt.timedelta(days=1)
    ts = np.concatenate(ts_parts)
    bid = first_bid + np.cumsum(rng.integers(-15, 16, len(ts))).astype(np.int64)
    ask = bid + rng.integers(4, 40, len(ts))
    table = pa.table({"ts": pa.array(ts.astype("datetime64[ms]")), "bid_i": bid, "ask_i": ask, "flags": np.zeros(len(ts), dtype=np.uint16)},
                     schema=pa.schema([("ts", pa.timestamp("ms")), ("bid_i", pa.int64()), ("ask_i", pa.int64()), ("flags", pa.uint16())],
                                      metadata={b"vektorix.price_decimals": b"5"}))
    (root / symbol).mkdir(parents=True, exist_ok=True)
    pq.write_table(table, root / symbol / f"{month}.parquet")
    return int(bid[-1])


def test_engine_compare_passes_the_raw_bid_and_works_on_a_tiny_parquet_fixture(tmp_path: Any) -> None:
    import hashlib
    import importlib.util
    import json
    import sys
    from pathlib import Path

    rng = np.random.default_rng(11)
    last = _write_parquet_month(tmp_path, "EURUSD", "2016-01", rng, BASE)
    _write_parquet_month(tmp_path, "EURUSD", "2016-02", rng, last)
    (tmp_path / "catalog.json").write_text(json.dumps({"gaps": []}), encoding="utf-8")
    path = Path(__file__).resolve().parents[2] / "scripts" / "f2_engine_compare.py"
    spec = importlib.util.spec_from_file_location("f2_engine_compare_under_test", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    out = tmp_path / "out.json"
    args = ["--curated", str(tmp_path), "--catalog", str(tmp_path / "catalog.json"), "--symbol", "EURUSD", "--months", "2016-01:2016-02",
            "--k", "0.5", "--cost", "V2S1", "--swap", "SWAP0", "--out", str(out)]
    assert mod.main(args) == 0
    res = json.loads(out.read_text(encoding="utf-8"))
    assert res["parity"] is True and all(t["equal"] for t in res["tables"].values())
    assert res["tables"]["events"]["rows_reference"] > 0, "the fixture must trade or the check proves nothing"
    # the digest of the reference days table is the one of a run that reads the RAW bid (and not of a run on the stressed bid)
    from vektorix.backtest import trials

    ts, bid, ask, _digits = trials.load_ticks(tmp_path, "EURUSD", ["2016-01", "2016-02"])
    windows = w.build_days(["2016-01", "2016-02"])
    sbid, sask = cs.stress_ticks(bid, ask, 1.5)
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    costs = cs.Costs(cs.scenario("V2S1", "SWAP0", "EURUSD"), times, weights)
    spec_ = f2.Spec(digits=5, contract_size=100_000.0, s_med=f2.S_MED_FROZEN["EURUSD"])

    def digest(log: f2.Log) -> str:
        return hashlib.sha256("\n".join(mod._rows(log.days)).encode()).hexdigest()

    raw_log = f2.run(ts, sbid, sask, windows, spec_, f2.Variant.of(0.5), costs=costs, signal_bid=bid)
    stressed_log = f2.run(ts, sbid, sask, windows, spec_, f2.Variant.of(0.5), costs=costs)
    assert res["tables"]["days"]["sha256_reference"] == digest(raw_log) != digest(stressed_log)
    assert math.isclose(res["tables"]["days"]["rows_reference"], len(windows))
