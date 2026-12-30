"""F1 parity: the Nautilus strategy reproduces the reference log on hand-built and randomised multi-day tick series."""

from datetime import date, timedelta

import numpy as np
import pytest

from vektorix.backtest import costs as cs
from vektorix.backtest import f1_nautilus as f1n
from vektorix.backtest import f1_reference as f1
from vektorix.backtest import f1_windows as fw

SPREAD = 10
BASE = 110_000
SPEC = f1.Spec(digits=5, contract_size=100_000.0, s_med=7)
MIN = 60_000


def series(days: list[fw.F1Day], seed: int, hole_day: int | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One tick a minute from each day's a0 to 21:30 UTC, a random walk with occasional jumps; optional data hole."""
    rng = np.random.default_rng(seed)
    ts: list[int] = []
    px: list[int] = []
    p = BASE
    for i, d in enumerate(days):
        t = d.a0_ms
        end = d.rollover_ms + 30 * MIN
        while t < end:
            if hole_day == i and d.a1_ms + 3_600_000 < t < d.rollover_ms + 10 * MIN:
                t += MIN
                continue
            p += int(rng.integers(-12, 13)) + (int(rng.integers(-300, 301)) if rng.random() < 0.003 else 0)
            ts.append(t)
            px.append(p)
            t += MIN
    bid = np.array(px, dtype=np.int64)
    return np.array(ts, dtype=np.int64), bid, bid + SPREAD


def weekdays(start: date, n: int) -> list[fw.F1Day]:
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


@pytest.mark.parametrize("tp", [1, 2, None])
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_random_walk_parity(tp: float | None, seed: int) -> None:
    days = weekdays(date(2016, 7, 4), 8)
    ts, bid, ask = series(days, seed)
    v = f1.Variant.of(tp)
    ref = f1.run(ts, bid, ask, days, SPEC, v)
    assert any(e[2] == "ENTRY" for e in ref.events), "the scenario must trade"
    same(ref, f1n.run(ts, bid, ask, days, SPEC, v, chunk_ticks=997))


def test_parity_with_costs_stress_and_raw_signal() -> None:
    days = weekdays(date(2016, 1, 4), 8)
    ts, bid, ask = series(days, 7)
    sc = cs.scenario("V2S1", "SWAPCUR", "EURUSD")
    raw, raw_ask = bid.copy(), ask.copy()
    sbid, sask = cs.stress_ticks(bid.copy(), ask.copy(), sc.spread_mult)
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    costs = cs.Costs(sc, times, weights)
    v = f1.Variant.of(1)
    ref = f1.run(ts, sbid, sask, days, SPEC, v, costs=costs, signal_bid=raw, signal_ask=raw_ask)
    same(ref, f1n.run(ts, sbid, sask, days, SPEC, v, costs=costs, signal_bid=raw, signal_ask=raw_ask, chunk_ticks=1500))


def test_parity_with_a_data_hole_over_the_rollover() -> None:
    days = weekdays(date(2016, 7, 4), 6)
    for seed in range(4, 12):
        ts, bid, ask = series(days, seed, hole_day=3)
        ref = f1.run(ts, bid, ask, days, SPEC, f1.Variant.of(None))
        if any(e[2] == "EXIT" and "DATA_DEFECT" in e[7] for e in ref.events):
            break
    else:
        pytest.skip("no seed produced a data-defect exit")
    same(ref, f1n.run(ts, bid, ask, days, SPEC, f1.Variant.of(None)))


def test_parity_with_gap_policy_and_warmup() -> None:
    days = weekdays(date(2016, 7, 4), 8)
    ts, bid, ask = series(days, 9)
    gap_at = days[2].a1_ms + 40 * MIN
    in_gap = lambda a, b: a < gap_at < b  # noqa: E731
    blocked = np.zeros(len(ts), dtype=np.int8)
    blocked[int(np.searchsorted(ts, days[4].a1_ms)):int(np.searchsorted(ts, days[4].e1_ms))] = 1
    trade_from = int(np.searchsorted(ts, days[1].a0_ms))
    v = f1.Variant.of(2)
    ref = f1.run(ts, bid, ask, days, SPEC, v, trade_from=trade_from, in_gap=in_gap, blocked=blocked)
    same(ref, f1n.run(ts, bid, ask, days, SPEC, v, trade_from=trade_from, in_gap=in_gap, blocked=blocked))


@pytest.mark.parametrize("cost", ["BASE", "V2S1"])
def test_parity_on_the_raw_ask_trigger_and_raw_l3_scenario(cost: str) -> None:
    """D-109: ask-triggered long, L3 on the raw fill (D = 102 / 104 / 105), both sides on one tick, in a stressed view too."""
    from tests.fixtures import f1_scenarios as sc_mod

    sc = sc_mod.f08_ask_trigger_and_raw_l3()
    cost_sc = cs.scenario(cost, "SWAP0", "EURUSD")
    sbid, sask = cs.stress_ticks(sc.bid.copy(), sc.ask.copy(), cost_sc.spread_mult)
    times, weights = cs.rollovers(int(sc.ts[0]), int(sc.ts[-1]))
    costs = cs.Costs(cost_sc, times, weights)
    v = f1.Variant.of(None)
    kw = {"costs": costs, "signal_bid": sc.bid, "signal_ask": sc.ask}
    ref = f1.run(sc.ts, sbid, sask, sc.windows, SPEC, v, **kw)
    got = {r[0]: (r[6], r[7]) for r in ref.days}
    assert all(got[k] == want for k, want in sc.expected_days.items()), "the decisions do not depend on the cost view"
    same(ref, f1n.run(sc.ts, sbid, sask, sc.windows, SPEC, v, chunk_ticks=1500, **kw))


def test_signal_ask_length_is_checked() -> None:
    days = weekdays(date(2016, 7, 4), 1)
    ts, bid, ask = series(days, 1)
    with pytest.raises(ValueError, match="array lengths"):
        f1n.run(ts, bid, ask, days, SPEC, f1.Variant.of(None), signal_ask=ask[:-1])
    with pytest.raises(ValueError, match="signal_ask"):
        f1.run(ts, bid, ask, days, SPEC, f1.Variant.of(None), signal_ask=ask[:-1])
