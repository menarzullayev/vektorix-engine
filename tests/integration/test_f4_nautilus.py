"""F4 parity: the Nautilus strategy reproduces the reference log on randomised multi-week tick series."""

from datetime import UTC, date, datetime, timedelta

import numpy as np
import pytest

from vektorix.backtest import costs as cs
from vektorix.backtest import f2_windows as w
from vektorix.backtest import f4_nautilus as f4n
from vektorix.backtest import f4_reference as f4

SPREAD = 10
BASE = 110_000
MIN = 60_000


def table(start: date, n: int, symbol: str) -> list[w.Day]:
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(w.make_day(d, symbol))
        d += timedelta(days=1)
    return out


def series(days: list[w.Day], seed: int, step_min: int = 5, drift: int = 2, gold_break: bool = False,
           hole: tuple[int, int] | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Ticks every ``step_min`` minutes from the first close - 20 h to the last close + 2 h, skipping weekends (Friday
    close to Sunday 21:00 UTC), the gold daily break when asked, and the ``hole`` (ms span); a trending random walk."""
    rng = np.random.default_rng(seed)
    ts, px = [], []
    p = BASE
    t = days[0].rollover_ms - 20 * 3_600_000
    end = days[-1].rollover_ms + 2 * 3_600_000
    trend = drift
    while t < end:
        wd = datetime.fromtimestamp(t / 1000, tz=UTC).weekday()
        hour = (t // 3_600_000) % 24
        weekend = wd == 5 or (wd == 6 and hour < 21) or (wd == 4 and hour >= 21)
        in_break = False
        if gold_break and any(d.rollover_ms - 2 * MIN <= t < f4.reopen_ms(d.day_key, d.rollover_ms, "XAUUSD") for d in days):
            in_break = True
        if not weekend and not in_break and not (hole and hole[0] <= t < hole[1]):
            if rng.random() < 0.002:
                trend = -trend
            p += trend + int(rng.integers(-15, 16)) + (int(rng.integers(-600, 601)) if rng.random() < 0.001 else 0)
            ts.append(t)
            px.append(p)
        t += step_min * MIN
    bid = np.array(px, dtype=np.int64)
    return np.array(ts, dtype=np.int64), bid, bid + SPREAD


def same(ref: f4.Log, nt: f4.Log) -> None:
    assert nt.days == ref.days
    assert nt.events == ref.events
    assert len(nt.costs) == len(ref.costs)
    for x, y in zip(nt.costs, ref.costs, strict=True):
        assert x[:4] == y[:4] and x[4:] == pytest.approx(y[4:])


@pytest.mark.parametrize("n", [10, 20, 60])
@pytest.mark.parametrize("seed", [1, 2])
def test_random_parity_forex(n: int, seed: int) -> None:
    days = table(date(2016, 3, 1), 120, "EURUSD")
    ts, bid, ask = series(days, seed)
    spec = f4.make_spec(5, 100_000.0, 7, "EURUSD")
    ref = f4.run(ts, bid, ask, days, spec, f4.Variant.of(n))
    same(ref, f4n.run(ts, bid, ask, days, spec, f4.Variant.of(n), chunk_ticks=4999))


def test_random_parity_gold_with_break_costs_and_swap() -> None:
    days = table(date(2016, 9, 1), 100, "XAUUSD")
    ts, bid, ask = series(days, 5, gold_break=True)
    spec = f4.make_spec(5, 100_000.0, 7, "XAUUSD")
    sc = cs.scenario("V2S1", "SWAPCUR", "EURUSD")
    raw = bid.copy()
    sbid, sask = cs.stress_ticks(bid.copy(), ask.copy(), sc.spread_mult)
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    costs = cs.Costs(sc, times, weights)
    ref = f4.run(ts, sbid, sask, days, spec, f4.Variant.of(10), costs=costs, signal_bid=raw)
    same(ref, f4n.run(ts, sbid, sask, days, spec, f4.Variant.of(10), costs=costs, signal_bid=raw))


def test_random_parity_with_a_catalogued_hole() -> None:
    days = table(date(2016, 3, 1), 100, "GBPUSD")
    hole = (days[60].rollover_ms - 3 * 3_600_000, days[62].rollover_ms - 2 * 3_600_000)
    ts, bid, ask = series(days, 8, hole=hole)
    in_gap = lambda a, b: a < hole[1] and b > hole[0] and b - a > 5 * MIN  # noqa: E731
    spec = f4.make_spec(5, 100_000.0, 9, "GBPUSD")
    blocked = np.zeros(len(ts), dtype=np.int8)
    blocked[len(ts) // 3: len(ts) // 3 + 500] = 2
    for n in (10, 20):
        ref = f4.run(ts, bid, ask, days, spec, f4.Variant.of(n), in_gap=in_gap, blocked=blocked, trade_from=200)
        same(ref, f4n.run(ts, bid, ask, days, spec, f4.Variant.of(n), in_gap=in_gap, blocked=blocked, trade_from=200))


def test_the_random_scenarios_cover_the_exit_kinds() -> None:
    kinds: set[str] = set()
    for n in (10, 20, 60):
        for seed in (1, 2):
            days = table(date(2016, 3, 1), 120, "EURUSD")
            ts, bid, ask = series(days, seed)
            log = f4.run(ts, bid, ask, days, f4.make_spec(5, 100_000.0, 7, "EURUSD"), f4.Variant.of(n))
            kinds |= {e[7] for e in log.events if e[2] in ("EXIT", "SKIP")}
    assert {"SL", "TIME_EXIT", "SIGNAL_EXIT"} <= kinds, kinds


@pytest.mark.parametrize("name", ["H-17", "H-18", "H-08", "H-03", "H-12", "H-02"])
def test_parity_on_the_d109_fixture_scenarios(name: str) -> None:
    """Calendar weekly exit (Friday missing from the table), lateness-only DATA_DEFECT, a stop through a gap stays SL."""
    from tests.fixtures import f4_scenarios as fx

    sc = fx.ALL[name]()
    ref = sc.run()
    same(ref, f4n.run(sc.ts, sc.bid, sc.ask, sc.windows, sc.spec, f4.Variant.of(sc.n), in_gap=sc.in_gap, chunk_ticks=2000))
    got = {r[0]: (r[8], r[9]) for r in ref.days}
    assert all(got[k] == v for k, v in sc.expected_days.items())
