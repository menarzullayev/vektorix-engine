"""F9 event universe (C1-C5) and entry signal on synthetic quotes."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from vektorix.backtest import f9_events as f9

MIN = f9.MIN
DAY = 86_400_000
T0 = int(datetime(2020, 3, 6, 13, 30, tzinfo=UTC).timestamp() * 1000)
CALENDAR = Path(__file__).parents[2] / "docs/research/f9/events_2016_2026.csv"


def quotes(
    t0: int, jump: int, spread: int = 6, spread_at_entry: int | None = None, t_min: int = 5
) -> f9.Ticks:
    """One quote per second from -10 to +6 min; the price jumps by ``jump`` points one second after the release."""
    ts = np.arange(t0 - 10 * MIN, t0 + 6 * MIN, 1000, dtype=np.int64)
    bid = np.where(ts > t0, 110_000 + jump, 110_000).astype(np.int64)
    ask = bid + spread
    if spread_at_entry is not None:
        ask[ts >= t0 + t_min * MIN] = bid[-1] + spread_at_entry
    return ts, bid, ask


def series(jumps: list[int], name: str = "NFP") -> tuple[list[f9.Plan], dict[int, f9.Ticks]]:
    todo = [
        f9.Plan(name, 1, T0 + i * 30 * DAY, T0 + i * 30 * DAY + f9.HOLD_MS)
        for i in range(len(jumps))
    ]
    return todo, {p.t0: quotes(p.t0, j) for p, j in zip(todo, jumps, strict=True)}


def run(todo: list[f9.Plan], ticks: dict[int, f9.Ticks], k: float = 1.0) -> list[f9.Signal]:
    return f9.signals(todo, ticks, "EURUSD", 5, k, buffer=7)


def test_warmup_threshold_direction_and_stop() -> None:
    todo, ticks = series([100] * 6 + [100, -100, 99])
    got = run(todo, ticks)
    assert [s.status for s in got] == ["WARMUP"] * 6 + ["ENTRY", "ENTRY", "NO_MOVE"]
    long, short = got[6], got[7]
    assert (long.side, long.entry, long.stop) == (1, 110_106, 110_000 - 7)
    assert (short.side, short.entry, short.stop) == (-1, 109_900, 110_006 + 7)
    assert long.entry_ms == todo[6].t0 + 5 * MIN
    assert [s.status for s in run(todo, ticks, k=1.5)][6:] == ["NO_MOVE"] * 3


def test_nothing_at_or_after_the_entry_tick_changes_the_decision() -> None:
    todo, ticks = series([100] * 7)
    before = run(todo, ticks)[6]
    ts, bid, ask = ticks[todo[6].t0]
    late = ts > before.entry_ms
    bid2, ask2 = bid.copy(), ask.copy()
    bid2[late] += 5_000
    ask2[late] += 5_000
    assert run(todo, {**ticks, todo[6].t0: (ts, bid2, ask2)})[6] == before


def test_later_releases_do_not_change_an_earlier_threshold() -> None:
    todo, ticks = series([100] * 7 + [900])
    assert run(todo, ticks)[:7] == run(todo[:7], ticks)


def test_spread_gate_and_missing_quotes() -> None:
    todo, ticks = series([100] * 8)
    ticks[todo[6].t0] = quotes(todo[6].t0, 100, spread_at_entry=16)
    ts, bid, ask = ticks[todo[7].t0]
    cut = ts < todo[7].t0 - 9 * MIN
    ticks[todo[7].t0] = (ts[cut], bid[cut], ask[cut])
    assert [s.status for s in run(todo, ticks)][6:] == ["SKIPPED_SPREAD", "NO_QUOTE"]


def test_wider_account_spread_moves_entry_and_stop_but_not_the_signal() -> None:
    todo, ticks = series([100] * 7 + [-100, 99])
    one = run(todo, ticks)
    two = f9.signals(todo, ticks, "EURUSD", 5, 1.0, buffer=7, spread_mult=2.0)
    assert [(s.status, s.side, s.move) for s in one] == [(s.status, s.side, s.move) for s in two]
    assert (two[6].entry, two[6].stop) == (one[6].entry + 3, one[6].stop - 3)
    assert (two[7].entry, two[7].stop) == (one[7].entry - 3, one[7].stop + 3)


def test_gold_waits_five_minutes_after_fomc_only() -> None:
    assert f9.delay_ms("FOMC", "XAUUSD", 1) == 5 * MIN
    assert f9.delay_ms("NFP", "XAUUSD", 1) == MIN
    assert f9.delay_ms("FOMC", "EURUSD", 1) == MIN


def test_hold_stops_one_minute_before_the_press_conference() -> None:
    e = f9.Event("FOMC", T0, T0 + 30 * MIN)
    (p,) = f9.plans([e], "EURUSD", (1,))
    assert p.exit_by == T0 + 29 * MIN and p.truncated


def test_universe_and_unscheduled() -> None:
    ev = [
        f9.Event("ECB", T0),
        f9.Event("BOE", T0 + DAY),
        f9.Event("FOMC", T0 + 2 * DAY, scheduled=False),
        f9.Event("GDP_REV", T0 + 3 * DAY),
        f9.Event("NFP", T0 + 4 * DAY),
    ]
    names = {s: [p.name for p in f9.plans(ev, s, (1, 2))] for s in f9.UNIVERSE}
    assert names == {"EURUSD": ["ECB", "NFP"], "GBPUSD": ["BOE", "NFP"], "XAUUSD": ["NFP"]}


def test_collisions() -> None:
    ecb = f9.Event("ECB", T0, T0 + 30 * MIN)
    cpi = f9.Event("CPI", T0 + 15 * MIN)
    gdp = f9.Event("GDP_ADV", T0 + 15 * MIN)
    pce = f9.Event("PCE", T0 + 15 * MIN)
    (only,) = f9.plans([ecb, cpi], "EURUSD", (1, 2))  # tier 1 is traded and tagged
    assert only.name == "ECB" and only.contaminated
    (merged,) = f9.plans([ecb, gdp], "EURUSD", (1,))  # two tier-1 releases: the earlier instant
    assert (merged.name, merged.t0, merged.contaminated) == ("ECB", T0, True)
    (kept,) = f9.plans(
        [cpi, replace(pce, t0=T0 + 20 * MIN)], "XAUUSD", (1, 2)
    )  # the later one is dropped
    assert kept.name == "CPI" and kept.contaminated
    assert f9.plans([ecb, cpi], "EURUSD", (2,)) == []


def test_calendar_is_complete_and_on_time() -> None:
    ev = [e for e in f9.load_events(CALENDAR) if e.scheduled]
    n = Counter(e.name for e in ev)
    # 121 months; the US shutdown of 2025 cancelled one CPI and merged one NFP release
    assert (n["NFP"], n["CPI"]) == (120, 120)
    assert (n["FOMC"], n["ECB"], n["BOE"]) == (80, 81, 79)
    assert n["GDP_ADV"] == 41
    assert len({(e.name, e.t0) for e in ev}) == len(ev)
    assert all(e.next_comm is None or 28 * MIN <= e.next_comm - e.t0 <= 45 * MIN for e in ev)
