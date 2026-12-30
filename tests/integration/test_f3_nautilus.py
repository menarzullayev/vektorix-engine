"""F3 parity: the Nautilus strategy reproduces the reference log on randomised multi-day tick series."""

from datetime import date, timedelta

import numpy as np
import pytest

from vektorix.backtest import costs as cs
from vektorix.backtest import f2_windows as fw
from vektorix.backtest import f3_nautilus as f1n
from vektorix.backtest import f3_reference as f1

SPREAD = 10
BASE = 110_000
SPEC = f1.make_spec(5, 100_000.0, 7)
MIN = 60_000


def series(days: list[fw.Day], seed: int, hole_day: int | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One tick a minute from 3 h before each day.s t0 to 21:30 UTC, a random walk with occasional jumps; optional data hole."""
    rng = np.random.default_rng(seed)
    ts: list[int] = []
    px: list[int] = []
    p = BASE
    anchor = BASE
    for i, d in enumerate(days):
        t = d.t0_ms - 3 * 3_600_000
        end = d.rollover_ms + 30 * MIN
        while t < end:
            if hole_day == i and d.t0_ms + 7 * 3_600_000 < t < d.rollover_ms + 10 * MIN:
                t += MIN
                continue
            if t == d.t0_ms:
                anchor = p
            # random walk, rare large jumps and a pull back towards the session open: overreactions that revert
            p += int(rng.integers(-12, 13)) + (int(rng.integers(-500, 501)) if rng.random() < 0.004 else 0)
            p += int(rng.choice([-1, 1])) * 1500 if rng.random() < 0.002 else 0
            if t >= d.t0_ms:
                p -= (p - anchor) // 120
            ts.append(t)
            px.append(p)
            t += MIN
    bid = np.array(px, dtype=np.int64)
    return np.array(ts, dtype=np.int64), bid, bid + SPREAD


def weekdays(start: date, n: int) -> list[fw.Day]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(fw.make_day(d))
        d += timedelta(days=1)
    return out


def same(ref: f1.Log, nt: f1.Log) -> None:
    assert nt.days == ref.days
    assert nt.events == ref.events
    assert len(nt.costs) == len(ref.costs)
    for x, y in zip(nt.costs, ref.costs, strict=True):
        assert x[:4] == y[:4] and x[4:] == pytest.approx(y[4:])


@pytest.mark.parametrize("tp", [1, 1.5, 2])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_random_walk_parity(tp: float | None, seed: int) -> None:
    days = weekdays(date(2016, 6, 1), 34)
    ts, bid, ask = series(days, seed)
    v = f1.Variant.of(tp)
    ref = f1.run(ts, bid, ask, days, SPEC, v)
    same(ref, f1n.run(ts, bid, ask, days, SPEC, v, chunk_ticks=997))


def test_parity_with_costs_stress_and_raw_signal() -> None:
    days = weekdays(date(2016, 1, 4), 34)
    ts, bid, ask = series(days, 7)
    sc = cs.scenario("V2S1", "SWAPCUR", "EURUSD")
    raw = bid.copy()
    sbid, sask = cs.stress_ticks(bid.copy(), ask.copy(), sc.spread_mult)
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    costs = cs.Costs(sc, times, weights)
    v = f1.Variant.of(1)
    ref = f1.run(ts, sbid, sask, days, SPEC, v, costs=costs, signal_bid=raw)
    same(ref, f1n.run(ts, sbid, sask, days, SPEC, v, costs=costs, signal_bid=raw, chunk_ticks=1500))


def test_parity_with_a_data_hole_over_the_rollover() -> None:
    days = weekdays(date(2016, 6, 1), 30)
    for seed in range(4, 12):
        ts, bid, ask = series(days, seed, hole_day=25)
        ref = f1.run(ts, bid, ask, days, SPEC, f1.Variant.of(1))
        if any(e[2] == "EXIT" and "DATA_DEFECT" in e[7] for e in ref.events):
            break
    else:
        pytest.skip("no seed produced a data-defect exit")
    same(ref, f1n.run(ts, bid, ask, days, SPEC, f1.Variant.of(1)))


def test_parity_with_gap_policy_and_warmup() -> None:
    days = weekdays(date(2016, 6, 1), 34)
    ts, bid, ask = series(days, 9)
    gap_at = days[24].t0_ms + 40 * MIN
    in_gap = lambda a, b: a < gap_at < b  # noqa: E731
    blocked = np.zeros(len(ts), dtype=np.int8)
    blocked[int(np.searchsorted(ts, days[26].t0_ms)):int(np.searchsorted(ts, days[26].t0_ms + 6 * 3_600_000))] = 1
    trade_from = int(np.searchsorted(ts, days[22].t0_ms))
    v = f1.Variant.of(1)
    ref = f1.run(ts, bid, ask, days, SPEC, v, trade_from=trade_from, in_gap=in_gap, blocked=blocked)
    same(ref, f1n.run(ts, bid, ask, days, SPEC, v, trade_from=trade_from, in_gap=in_gap, blocked=blocked))


def test_the_random_scenarios_cover_every_exit_kind() -> None:
    kinds = set()
    for m in (1, 1.5, 2):
        for seed in (1, 2, 3):
            days = weekdays(date(2016, 6, 1), 34)
            ts, bid, ask = series(days, seed)
            kinds |= {e[7] for e in f1.run(ts, bid, ask, days, SPEC, f1.Variant.of(m)).events if e[2] == "EXIT"}
    assert {"SL", "TP", "TIME_EXIT"} <= kinds


@pytest.mark.parametrize("name", ["G-10", "G-01", "G-09", "G-04"])
def test_parity_on_the_fixture_scenarios_including_ticks_stamped_t0(name: str) -> None:
    """D-109 (audit L-6): ticks stamped exactly t0 never trigger in the reference either; Nautilus agrees with it row by row."""
    from tests.fixtures import f3_scenarios as fx

    sc = fx.ALL[name]()
    ref = sc.run()
    same(ref, f1n.run(sc.ts, sc.bid, sc.ask, sc.windows, sc.spec, f1.Variant.of(sc.m), chunk_ticks=2000))
    got = {r[0]: (r[9], r[10]) for r in ref.days}
    assert all(got[k] == v for k, v in sc.expected_days.items())
