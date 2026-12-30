"""Gate 2 bar-construction parity, Nautilus side.

Measured on Nautilus 1.231: its internal time-bar aggregator cannot reproduce the reference rule (a tick exactly on
a boundary opens the new bar; an empty interval gives no bar) in a backtest. These tests pin the observed behaviour
so a change in a later version is noticed, and check that the in-strategy ``TickBarBuilder`` does reproduce it.
Skipped without the ``nautilus`` extra.
"""

from __future__ import annotations

import itertools

import pytest

pytest.importorskip("nautilus_trader")

from vektorix.backtest import cross_engine_fixtures as cx
from vektorix.backtest import cross_engine_nautilus as nt
from vektorix.backtest.tick_bars import M1_MS, time_bars

FX = cx.gt11_bars()
ROWS = [(t.ts_ms, t.bid, t.ask) for t in FX.ticks]
REFERENCE = [b.ohlc() for b in time_bars(ROWS, M1_MS)]
T0 = FX.ticks[0].ts_ms
SPEC = "1-MINUTE-BID-INTERNAL"


def rel(bars: list[tuple[int, int, int, int, int]]) -> list[tuple[int, int, int, int, int]]:
    """(seconds from the first tick, OHLC as points relative to 110_000) - easier to read in an assertion."""
    return [((ts - T0) // 1000, o - 110_000, h - 110_000, lo - 110_000, c - 110_000) for ts, o, h, lo, c in bars]


def test_own_builder_inside_a_strategy_reproduces_the_reference_bars() -> None:
    s = nt.run(FX, own_bars_ms=M1_MS)
    assert [[*b.ohlc(), b.ticks] for b in s.own_bars] == FX.expected["closed_m1_bid_bars"]
    assert s.own_bar_closed_at_tick == [3, 5, 7, 8]  # each bar closes on the tick that opens a later one


def test_default_aggregator_puts_the_boundary_tick_into_the_closing_bar_and_fills_empty_minutes() -> None:
    bars = rel(nt.run(FX, SPEC).bars)  # stamped with the CLOSE time
    assert bars == [(0, 0, 0, 0, 0),            # the very first tick sits on a boundary: a one-tick bar "closing" at 10:00
                    (60, 50, 50, -10, 20),      # (10:00, 10:01]: the 10:01:00.000 tick is this bar's close
                    (120, 30, 30, 30, 30),
                    (180, 30, 30, 30, 30),      # no ticks: a bar is synthesised from the previous close
                    (240, 30, 30, 30, 30),
                    (300, 100, 100, 90, 95),    # (10:04, 10:05]: again includes the boundary tick
                    (360, 95, 95, 95, 95)]      # synthesised; the last tick (10:06:30) never appears in a bar


def test_closest_setting_still_differs_only_by_the_boundary_tick() -> None:
    bars = rel(nt.run(FX, SPEC, nt.NAUTILUS_CLOSEST_BARS).bars)
    assert bars == [(0, 0, 0, 0, 0), (60, 50, 50, -10, 20), (120, 30, 30, 30, 30), (300, 100, 100, 90, 95)]  # no synthetic bars
    closes = {ts - T0: c for ts, _o, _h, _lo, c in REFERENCE}  # reference close by OPEN time
    assert closes[0] - 110_000 == -10 and closes[240_000] - 110_000 == 90  # reference closes exclude the boundary tick


def test_no_option_combination_reproduces_the_reference() -> None:
    for itype, on_close, no_updates in itertools.product(("left-open", "right-open"), (True, False), (True, False)):
        options = {"time_bars_interval_type": itype, "time_bars_timestamp_on_close": on_close, "time_bars_build_with_no_updates": no_updates}
        bars = nt.run(FX, SPEC, options).bars
        assert bars != REFERENCE[:-1], options
        assert (110_050, 110_050, 109_990, 110_020) in [b[1:] for b in bars], options  # boundary tick in the closing bar every time


def test_open_time_stamping_mislabels_the_bar_after_an_empty_interval() -> None:
    options = {"time_bars_interval_type": "right-open", "time_bars_timestamp_on_close": False, "time_bars_build_with_no_updates": False}
    bars = rel(nt.run(FX, SPEC, options).bars)
    assert bars[-1] == (120, 100, 100, 90, 95)  # ticks of 10:04:00.001-10:05:00.000 stamped 10:02: do not use this combination


def test_boundary_tick_is_delivered_before_the_bar_that_it_closes() -> None:
    events = [(kind, (ts - T0) // 1000) for kind, ts in nt.run(FX, SPEC).events]
    assert events.index(("tick", 60)) < events.index(("bar", 60))
