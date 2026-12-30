"""F1 reference (Asian-range breakout): hand-checked synthetic scenarios, positive and negative."""

from datetime import date

import numpy as np
import pytest

from vektorix.backtest import costs as cs
from vektorix.backtest import f1_reference as f1
from vektorix.backtest import f1_windows as fw
from vektorix.backtest import f2_windows as w

SPREAD = 10
S_MED = 7
BASE = 110_000
SPEC = f1.Spec(digits=5, contract_size=100_000.0, s_med=S_MED)
MIN = 60_000


def day_ticks(day: fw.F1Day, low: int, high: int, path: list[tuple[int, int]], exit_tick: bool = True,
              range_minutes: int = 420) -> list[tuple[int, int]]:
    """Range ticks once a minute (bid alternating low/high), then ``path`` = (ms after a1, bid), then the exit tick."""
    out = [(day.a0_ms + i * MIN, low if i % 2 else high) for i in range(range_minutes)]
    out += [(day.a1_ms + off, b) for off, b in path]
    if exit_tick:
        out.append((day.exit_ms, out[-1][1]))
    return out


def arrays(ticks: list[tuple[int, int]]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ts = np.array([t for t, _ in ticks], dtype=np.int64)
    bid = np.array([b for _, b in ticks], dtype=np.int64)
    return ts, bid, bid + SPREAD


def one_day(path, tp=None, low=BASE, high=BASE + 300, d=date(2016, 7, 5), **kw):
    day = fw.make_day(d)
    ts, bid, ask = arrays(day_ticks(day, low, high, path, **kw))
    return f1.run(ts, bid, ask, [day], SPEC, f1.Variant.of(tp)), day


def exits(log):
    return [(e[4], e[7]) for e in log.events if e[2] == "EXIT"]


def test_window_is_london_local_with_dst() -> None:
    summer, winter = fw.make_day(date(2016, 7, 5)), fw.make_day(date(2016, 1, 5))
    assert summer.a1_ms - summer.a0_ms == 7 * 3_600_000 and summer.e1_ms - summer.a1_ms == 5 * 3_600_000
    assert summer.a0_ms == w._utc_ms(__import__("datetime").datetime(2016, 7, 4, 23, 0, tzinfo=w.UTC))
    assert winter.a0_ms == w._utc_ms(__import__("datetime").datetime(2016, 1, 5, 0, 0, tzinfo=w.UTC))
    assert fw.make_day(date(2016, 7, 1), "EURUSD").exit_ms == w.make_day(date(2016, 7, 1), "EURUSD").exit_ms
    assert "2016-03-25" not in {r.day_key for r in fw.build_days(["2016-03"], symbol="XAUUSD")}


def test_long_breakout_with_buffer_then_time_exit() -> None:
    # H = BASE + 300; the long trigger needs the raw ASK >= H + 7 (D-109, spread 10): the ask H + 6 (bid H - 4) does NOT trigger
    # (negative), the ask H + 7 (bid H - 3) does, and the fill is that ask.
    log, day = one_day([(60_000, BASE + 296), (120_000, BASE + 297), (180_000, BASE + 320)])
    entry = next(e for e in log.events if e[2] == "ENTRY")
    assert entry[1] == day.a1_ms + 120_000 and entry[3] == "L" and entry[4] == BASE + 307
    assert entry[5] == BASE - S_MED  # stop = L - b
    assert exits(log) == [(BASE + 320, "TIME_EXIT")]
    assert log.days[0][6:] == ("ENTRY", "SIGNAL")


def test_short_breakout_stop_is_h_plus_buffer() -> None:
    log, _ = one_day([(60_000, BASE - 7), (120_000, BASE + 400)])
    entry = next(e for e in log.events if e[2] == "ENTRY")
    assert entry[3] == "S" and entry[4] == BASE - 7 and entry[5] == BASE + 300 + S_MED
    assert exits(log) == [(BASE + 400 + SPREAD, "SL")]  # short stop on ask, filled at the tick price


@pytest.mark.parametrize(("tp", "hit_bid", "reason", "price"), [
    (1, BASE + 317 + 300, "TP", BASE + 317 + 300),  # target = fill + 1 * R exactly reached: filled at the target
    (1, BASE + 317 + 299, "TIME_EXIT", BASE + 317 + 299),  # one point short: not reached
    (2, BASE + 317 + 300, "TIME_EXIT", BASE + 317 + 300),  # 2R needs 600
    (None, BASE + 317 + 900, "TIME_EXIT", BASE + 317 + 900),
])
def test_take_profit_is_a_limit_filled_at_the_target(tp, hit_bid, reason, price) -> None:
    log, _ = one_day([(60_000, BASE + 307), (120_000, hit_bid)], tp=tp)  # fill = ask = BASE + 317
    assert exits(log) == [(price, reason)]


def test_take_profit_gap_beyond_target_still_fills_at_target_with_zero_slippage() -> None:
    day = fw.make_day(date(2016, 7, 5))
    ts, bid, ask = arrays(day_ticks(day, BASE, BASE + 300, [(60_000, BASE + 307), (120_000, BASE + 2000)]))
    sc = cs.scenario("V2S1", "SWAP0", "EURUSD")
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    log = f1.run(ts, bid, ask, [day], SPEC, f1.Variant.of(1), costs=cs.Costs(sc, times, weights))
    assert exits(log) == [(BASE + 317 + 300, "TP")] and log.costs[0][2] == 0


def test_stop_before_target_on_the_same_tick_is_impossible_but_stop_wins_ties() -> None:
    # a long whose stop and target are reached on different ticks: the earlier wins
    log, _ = one_day([(60_000, BASE + 307), (120_000, BASE - 7), (180_000, BASE + 2000)], tp=1)
    assert exits(log)[0][1] == "SL"


def test_no_break_thin_and_flat_days() -> None:
    log, _ = one_day([(60_000, BASE + 296), (120_000, BASE - 6)])
    assert log.days[0][6:] == ("NO_SIGNAL", "NO_BREAK") and not log.events
    log, _ = one_day([(60_000, BASE + 400)], range_minutes=299)
    assert log.days[0][6:] == ("NO_SIGNAL", "THIN_WINDOW")
    log, _ = one_day([(60_000, BASE + 400)], low=BASE, high=BASE)
    assert log.days[0][6:] == ("NO_SIGNAL", "FLAT_RANGE")


def test_break_after_entry_window_is_ignored() -> None:
    log, _ = one_day([(5 * 3_600_000, BASE + 400)])  # exactly e1: outside [a1, e1)
    assert log.days[0][6:] == ("NO_SIGNAL", "NO_BREAK")


def test_l3_skips_a_small_range() -> None:
    # range 50 points: D = fill - (L - 7) = 50 + 7 + 7 + 10 = 74 < 105 -> SKIPPED_COST
    log, _ = one_day([(60_000, BASE + 57)], high=BASE + 50)
    assert log.days[0][6:] == ("SKIP", "SKIPPED_COST")


def test_gap_before_trigger_blocks_and_one_trade_per_day() -> None:
    day = fw.make_day(date(2016, 7, 5))
    ts, bid, ask = arrays(day_ticks(day, BASE, BASE + 300, [(60_000, BASE + 307), (120_000, BASE - 100)]))
    log = f1.run(ts, bid, ask, [day], SPEC, f1.Variant.of(None), in_gap=lambda a, b: a < day.a1_ms + 30_000 < b)
    assert log.days[0][6:] == ("SKIP", "SKIPPED_BLOCKED:gap")
    log = f1.run(ts, bid, ask, [day], SPEC, f1.Variant.of(None))
    assert sum(1 for e in log.events if e[2] == "ENTRY") == 1


def test_data_defect_label_and_g9() -> None:
    log, day = one_day([(60_000, BASE + 307), (15 * 3_600_000, BASE + 320)], exit_tick=False)
    # summer: a1 = 06:00 UTC, so a1 + 15 h is exactly the 21:00 UTC rollover (at or after it: DATA_DEFECT)
    assert day.a1_ms + 15 * 3_600_000 == day.rollover_ms
    assert exits(log) == [(BASE + 320, "DATA_DEFECT")]
    assert f1.g9_data_defects(log)["unexplained"] is True


def test_variant_guard() -> None:
    with pytest.raises(ValueError):
        f1.Variant.of(1.5)
