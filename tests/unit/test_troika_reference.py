"""The Troika parity reference: bars and ADR against an independent computation, rule invariants, hand-built cases."""

import math
from collections.abc import Callable

import numpy as np
import pandas as pd
import pytest

from vektorix.backtest import costs as cs
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest import troika_reference as tz

H1 = 3_600_000
DAY = 86_400_000
T0 = 1_500_000_000_000 // DAY * DAY + 21 * H1  # an instant at 21:00 UTC
SHIFT = 3 * H1  # day clock = UTC + 3 h: a "day" starts at 21:00 UTC and holds exactly 24 hourly bars
SPEC = tz.Spec(digits=5, contract_size=100_000.0)
D1_TP1, D1_TP3, H1_TP1, H1_TP3 = (tz.Variant("D1", 1), tz.Variant("D1", 3), tz.Variant("H1", 1), tz.Variant("H1", 3))
BUF = 20  # 2 pip at 5 digits, in points
STEP_VALUE = 100_000.0 * 0.01 / 100_000  # account currency per point for one 0.01 lot step


def walk(bars: int = 1440, per_bar: int = 40, seed: int = 1, drift: float = 0.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``bars`` one-hour bars of ``per_bar`` ticks each, random-walk bid, spread 8 points."""
    rng = np.random.default_rng(seed)
    n = bars * per_bar
    ts = T0 + np.arange(n, dtype=np.int64) * (H1 // per_bar)
    bid = 110_000 + np.cumsum(rng.integers(-9, 10, n) + drift).astype(np.int64)
    return ts, bid, bid + 8


def go(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, variant: tz.Variant, spec: tz.Spec = SPEC, shift: int = SHIFT,
       trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None, costs: cs.Costs | None = None) -> tz.Log:
    return tz.run(ts, ts, bid, ask, ts + shift, variant, spec, trade_from=trade_from, in_gap=in_gap, costs=costs)


def frame(log: tz.Log) -> pd.DataFrame:
    return pd.DataFrame(log.bars, columns=["open_ms", "o", "h", "l", "c", "adr", "pattern", "signal"])


def rhu(x: float) -> int:
    return math.floor(x + 0.5)


# ---------------------------------------------------------------- hand-built ticks
B0, R = 110_000, 300  # alternating history bars all span [B0, B0 + R]: every day range is exactly R
MIRROR = 2 * B0 + R


def green_bar() -> list[int]:
    return [B0 + 10, B0, B0 + R, B0 + R - 10]


def red_bar() -> list[int]:
    return [B0 + R - 10, B0 + R, B0, B0 + 10]


def hist(n: int) -> list[list[int]]:
    """Alternating red, green, ... : never three of one colour; the last bar is red when ``n`` is odd."""
    return [red_bar() if k % 2 == 0 else green_bar() for k in range(n)]


SIG = [[110_050, 110_040, 110_120, 110_100], [110_100, 110_090, 110_180, 110_160], [110_160, 110_150, 110_230, 110_220]]
# three green bars: lowest low 110_040 -> SL = 110_020; with the first bid 110_225 (ask 110_233) the stop distance is 213


def mirrored(bars: list[list[int]]) -> list[list[int]]:
    return [[MIRROR - p for p in bar] for bar in bars]


def feed(bars: list[list[int]], spread: int = 8) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """One list of bids per hour; ticks one minute apart inside the hour."""
    ts = [T0 + h * H1 + k * 60_000 for h, bar in enumerate(bars) for k in range(len(bar))]
    bid = np.array([p for bar in bars for p in bar], dtype=np.int64)
    return np.array(ts, dtype=np.int64), bid, bid + spread


def scenario(after: list[list[int]], side: str = "L", n_hist: int = 189, variant: tz.Variant = D1_TP1, spec: tz.Spec = SPEC,
             spread: int = 8, **kw: object) -> tuple[tz.Log, np.ndarray, np.ndarray, np.ndarray, int]:
    """hist + three signal bars + ``after``; returns the log, the ticks and the index of the entry tick."""
    bars = hist(n_hist) + SIG + after
    if side == "S":
        bars = mirrored(bars)
    ts, bid, ask = feed(bars, spread)
    log = tz.run(ts, ts, bid, ask, ts + SHIFT, variant, spec, **kw)  # type: ignore[arg-type]
    return log, ts, bid, ask, 4 * (n_hist + 3)


def kinds(log: tz.Log) -> list[tuple[int, str, str]]:
    return [(e[0], e[2], e[7]) for e in log.events]


# ---------------------------------------------------------------- bars and ADR against pandas
def independent(ts: np.ndarray, bid: np.ndarray, shift: int) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    ticks = pd.DataFrame({"bar": ts // H1 * H1, "day": (ts + shift) // DAY, "p": bid})
    hb = ticks.groupby("bar")["p"].agg(["first", "max", "min", "last"]).iloc[:-1].reset_index()
    daily = ticks.groupby("day")["p"].agg(lambda s: int(s.max() - s.min()))
    next_day = ticks.groupby("bar")["day"].first().shift(-1).iloc[:-1]  # day of the tick that closes each bar
    return hb, daily, next_day.reset_index(drop=True)


def test_bars_and_adr_match_an_independent_pandas_computation() -> None:
    ts, bid, ask = walk()
    hb, daily, next_day = independent(ts, bid, SHIFT)
    for variant in (D1_TP1, H1_TP3):
        f = frame(go(ts, bid, ask, variant))
        assert len(f) == 1439, "the last, still open bar must not be logged"
        assert (f[["open_ms", "o", "h", "l", "c"]].to_numpy() == hb.to_numpy()).all()
        if variant.adr_method == "D1":
            want = [float(daily[daily.index < d].iloc[-8:].mean()) if (daily.index < d).sum() >= 8 else math.nan for d in next_day]
        else:
            want = (hb["max"] - hb["min"]).rolling(192).mean().mul(24).tolist()
        assert np.allclose(f["adr"].to_numpy(dtype=float), np.array(want), rtol=0, atol=1e-9, equal_nan=True)
        assert f["adr"].isna().sum() > 0


def test_pattern_column_matches_the_colour_rule() -> None:
    ts, bid, ask = walk(seed=4)
    hb, _, _ = independent(ts, bid, SHIFT)
    f = frame(go(ts, bid, ask, D1_TP1))
    green, red = (hb["last"] > hb["first"]).to_numpy(), (hb["last"] < hb["first"]).to_numpy()
    want = [""] * len(hb)
    for j in range(3, len(hb)):
        if green[j] and green[j - 1] and green[j - 2] and not green[j - 3]:
            want[j] = "L"
        elif red[j] and red[j - 1] and red[j - 2] and not red[j - 3]:
            want[j] = "S"
    assert f["pattern"].tolist() == want
    assert {"L", "S"} <= set(want)


def test_doji_is_neither_green_nor_red_and_the_fourth_candle_must_differ() -> None:
    g, r, d = [100, 100, 100, 110], [110, 110, 100, 100], [100, 110, 100, 100]  # d: close == open
    cases = {"L": [r, g, g, g], "L doji4": [d, g, g, g], "S": [g, r, r, r], "S doji4": [d, r, r, r],
             "none 4 green": [g, g, g, g], "none 4 red": [r, r, r, r], "none doji inside": [r, g, d, g], "none doji inside red": [g, r, d, r]}
    for name, seq in cases.items():
        ts, bid, ask = feed([*seq, [100]])
        pattern = frame(go(ts, bid, ask, D1_TP1))["pattern"].tolist()
        want = "L" if name.startswith("L") else "S" if name.startswith("S") else ""
        assert pattern == ["", "", "", want], name


def test_the_day_that_ends_at_the_signal_tick_is_included_but_the_running_day_is_not() -> None:
    wide = [[110_160, 110_150, 110_400, 110_220]]  # high 110_400: the day gets 400 points instead of 300
    bars = hist(189) + SIG[:2] + wide  # the third bar of the day-8 pattern widens day 8 to 400
    ts, bid, ask = feed([*bars, [110_225]])
    adr = frame(go(ts, bid, ask, D1_TP1))["adr"].tolist()[-1]
    assert adr == (7 * 300 + 400) / 8, "day 8 ends at this very tick and must be counted (D1 bar closes first)"
    mid = hist(190) + SIG + [[110_000, 111_500, 110_200, 110_300], [110_300]]  # bar 192 is inside day 9; its range is 1_500
    ts, bid, ask = feed(mid)
    f = frame(go(ts, bid, ask, D1_TP1))
    assert f["adr"].iloc[192] == 300.0, "a running day must never leak into the ADR"
    assert f["adr"].iloc[191] == 300.0


def test_h1_method_uses_192_bars_times_24_and_d1_days_follow_the_day_clock() -> None:
    bars = hist(193) + SIG + [[110_225]]
    ts, bid, ask = feed(bars)
    f = frame(go(ts, bid, ask, H1_TP1))
    rng = (f["h"] - f["l"]).to_numpy()
    assert f["adr"].iloc[-1] == int(rng[-192:].sum()) / 8 == rng[-192:].mean() * 24
    ts, bid, ask = walk(bars=700, seed=2)
    mine, other = frame(go(ts, bid, ask, D1_TP1)), frame(go(ts, bid, ask, D1_TP1, shift=12 * H1))  # another day clock
    both = mine["adr"].notna() & other["adr"].notna()
    assert both.any() and (mine.loc[both, "adr"] != other.loc[both, "adr"]).any(), "ADR days follow day_ts, not bar_ts"


def test_bar_clock_can_differ_from_the_log_clock() -> None:
    ts, bid, ask = walk(bars=400)
    a = tz.run(ts, ts, bid, ask, ts + SHIFT, D1_TP1, SPEC)
    b = tz.run(ts + 7 * H1, ts, bid, ask, ts + SHIFT, D1_TP1, SPEC)  # the same grid moved by whole hours: other stamps
    assert [x[1:] for x in a.bars] == [x[1:] for x in b.bars]
    assert a.events == b.events, "events are logged on the UTC clock"


def test_the_ny_close_clock_of_the_project_works_as_day_clock() -> None:
    ts, bid, ask = walk(bars=24 * 20)
    day_ts = mt.ny_close_server_ms_np(ts)
    log = tz.run(ts, ts, bid, ask, day_ts, D1_TP1, SPEC)
    f = frame(log)
    assert f["adr"].notna().any()
    assert f["adr"].dropna().iloc[0] > 0


# ---------------------------------------------------------------- warm-up
def test_warm_up_needs_eight_completed_days_or_196_hourly_bars() -> None:
    def signals(n_hist: int, variant: tz.Variant) -> tuple[str, float]:
        log, *_ = scenario([[110_225]], n_hist=n_hist, variant=variant)
        row = log.bars[n_hist + 2]
        return row[7], row[5]

    assert signals(189, D1_TP1)[0] == "L", "8 completed days exist at the tick that closes bar 192"
    sig, adr = signals(165, D1_TP1)
    assert sig == "" and math.isnan(adr), "only 7 completed days at the tick that closes bar 168"
    sig, adr = signals(189, H1_TP1)
    assert sig == "" and adr == adr, "192 bars give an ADR but not yet a signal: 192 + 4 are needed"
    assert signals(193, H1_TP1)[0] == "L"
    assert signals(191, H1_TP1)[0] == "", "195 bars are not enough"
    log, *_ = scenario([[110_225]], n_hist=165)
    assert log.events == [], "silenced signals leave no event"


def test_random_walk_warm_up_bound_and_signal_rule_against_the_position_state() -> None:
    ts, bid, ask = walk(bars=1200, seed=6)
    _, daily, next_day = independent(ts, bid, SHIFT)
    closing_tick = np.flatnonzero(np.diff(ts // H1) != 0) + 1
    for variant in (D1_TP1, H1_TP1):
        log = go(ts, bid, ask, variant)
        f = frame(log)
        trades = [(e[0], x[0]) for e, x in zip((e for e in log.events if e[2] == "ENTRY"), (e for e in log.events if e[2] == "EXIT"), strict=True)]
        for j, row in f.iterrows():
            idx = int(j)
            warm = (int((daily.index < next_day[idx]).sum()) >= 8 and idx + 1 >= 4) if variant.adr_method == "D1" else idx + 1 >= 196
            busy = any(i < closing_tick[idx] <= x for i, x in trades)  # step 1 of the tick runs BEFORE the protective block
            assert row["signal"] == (row["pattern"] if warm and not busy else ""), (variant, idx)
        assert any(r[7] for r in log.bars)


# ---------------------------------------------------------------- hand-built trades: numbers
def test_entry_numbers_long() -> None:
    log, ts, _, _, i = scenario([[110_225, 110_230, 110_240, 110_235]])
    fill, sl = 110_233, 110_020  # ask of the first tick of bar t+1; lowest of the three lows 110_040 - 20
    steps = math.floor(100.0 / (213 * STEP_VALUE) + 1e-9)
    assert steps == 46
    assert log.events[0] == (i, int(ts[i]), "ENTRY", "L", fill, sl, steps, "SIGNAL", fill + 300)
    assert log.events[-1] == (len(ts) - 1, int(ts[-1]), "EXIT", "L", 110_235, sl, steps, "END_OF_TEST", fill + 300)
    assert len(log.events) == 2
    row = log.bars[191]
    assert row[1:5] == (110_160, 110_230, 110_150, 110_220) and row[5] == 300.0 and row[6] == row[7] == "L"


def test_tp1_and_tp3_levels_and_the_break_even_step() -> None:
    after = [[110_225, 110_300]]
    for variant, tp in ((D1_TP1, 110_533), (D1_TP3, 111_133)):
        log, _, _, _, _ = scenario(after, variant=variant)
        assert log.events[0][8] == tp, "TP = fill + 1 x ADR or fill + 3 x ADR"
    # step = ADR / 3 = 100: bid 110_332 does not move the stop, bid 110_333 does
    log, _, _, _, i = scenario([[110_225, 110_332, 110_333]])
    log0, *_ = scenario([[110_225, 110_332, 110_332]])
    assert not [e for e in log0.events if e[2] == "MODIFY"], "one point below the break-even level: no move"
    assert kinds(log) == [(i, "ENTRY", "SIGNAL"), (i + 2, "MODIFY", "BREAKEVEN"), (i + 2, "EXIT", "END_OF_TEST")]
    modify = log.events[1]
    assert modify[3:8] == ("L", 110_333, 110_233, log.events[0][6], "BREAKEVEN") and modify[8] == 110_533


def test_break_even_then_stop_at_the_entry_price_fills_at_the_tick_price() -> None:
    # tick after entry: 110_340 (break-even), 110_240 (above the new stop), 110_233 (touches it), 110_100 (ignored)
    log, _, _, _, i = scenario([[110_225, 110_340, 110_240, 110_233, 110_100]])
    assert kinds(log) == [(i, "ENTRY", "SIGNAL"), (i + 1, "MODIFY", "BREAKEVEN"), (i + 3, "EXIT", "SL")]
    assert log.events[2][4:6] == (110_233, 110_233), "stop = fill after break-even; first tick that reaches it"
    log, _, _, _, i = scenario([[110_225, 110_340, 110_240, 110_100]])
    assert log.events[2][4:6] == (110_100, 110_233), "a gap through the stop fills at the tick bid, not at the stop"


def test_stop_loss_before_break_even_fills_at_the_tick_bid() -> None:
    log, _, _, _, i = scenario([[110_225, 110_021, 110_000]])
    assert kinds(log) == [(i, "ENTRY", "SIGNAL"), (i + 2, "EXIT", "SL")]
    assert log.events[1][4:6] == (110_000, 110_020)
    assert not [e for e in log.events if e[2] == "MODIFY"]


def test_take_profit_fills_at_its_level_even_when_the_tick_jumps_over_it() -> None:
    log, _, _, _, i = scenario([[110_225, 110_340, 110_600, 110_700]])
    assert kinds(log) == [(i, "ENTRY", "SIGNAL"), (i + 1, "MODIFY", "BREAKEVEN"), (i + 2, "EXIT", "TP")]
    assert log.events[2][4:6] == (110_533, 110_233), "TP1 = 110_533 even though the bid was 110_600"
    log3, _, _, _, i = scenario([[110_225, 110_340, 110_600, 110_700]], variant=D1_TP3)
    assert log3.events[-1][7] == "END_OF_TEST" and not [e for e in log3.events if e[7] == "TP"], "TP3 = 111_133 is not reached"
    log3, _, _, _, i = scenario([[110_225, 111_500]], variant=D1_TP3)
    assert (log3.events[-1][4], log3.events[-1][7]) == (111_133, "TP")


def test_break_even_and_exit_on_the_same_tick_log_the_modify_first() -> None:
    log, _, _, _, i = scenario([[110_225, 110_700]])
    assert kinds(log) == [(i, "ENTRY", "SIGNAL"), (i + 1, "MODIFY", "BREAKEVEN"), (i + 1, "EXIT", "TP")]


def test_short_is_the_mirror_image_and_uses_the_ask_for_protection() -> None:
    # mirrored long scenario: first bid 110_075 (fill, short sells at bid), SL = 110_260 + 20 = 110_280, distance 205
    log, ts, _, _, i = scenario([[110_225, 110_340, 110_600, 110_700]], side="S")
    steps = math.floor(100.0 / (205 * STEP_VALUE) + 1e-9)
    assert steps == 48
    assert log.events[0] == (i, int(ts[i]), "ENTRY", "S", 110_075, 110_280, steps, "SIGNAL", 110_075 - 300)
    # break-even level 109_975: bid 109_960 -> ask 109_968 reaches it; the TP1 level 109_775 is reached by ask 109_708
    assert kinds(log) == [(i, "ENTRY", "SIGNAL"), (i + 1, "MODIFY", "BREAKEVEN"), (i + 2, "EXIT", "TP")]
    assert log.events[1][3:8] == ("S", 109_968, 110_075, steps, "BREAKEVEN")
    assert log.events[2][4:6] == (109_775, 110_075)
    log, _, _, _, i = scenario([[110_225, 110_300, 110_200]], side="S")  # asks 110_008 ... then 110_108 ... stays below 110_280
    assert log.events[-1][7] == "END_OF_TEST" and log.events[-1][4] == 220_300 - 110_200 + 8
    log, _, _, _, i = scenario([[110_225, 110_000]], side="S")  # bid 110_300 -> ask 110_308 >= SL 110_280
    assert (log.events[-1][2], log.events[-1][4], log.events[-1][5], log.events[-1][7]) == ("EXIT", 110_308, 110_280, "SL")


def test_a_signal_formed_while_a_position_is_open_is_ignored_even_if_that_tick_closes_it() -> None:
    # entry bar red (stays between SL and break-even), three green bars, then a tick that jumps over TP1
    after = [[110_225, 110_230, 110_200, 110_210], [110_210, 110_205, 110_260, 110_250], [110_250, 110_245, 110_290, 110_280],
             [110_280, 110_275, 110_320, 110_310], [110_700, 110_690]]
    log, _, _, _, i = scenario(after)
    k = i + 16  # first tick of the bar after the three green bars
    assert kinds(log) == [(i, "ENTRY", "SIGNAL"), (k, "MODIFY", "BREAKEVEN"), (k, "EXIT", "TP")]
    row = log.bars[195]  # bars 0..191 are hist + signal bars, 192 is the entry bar, 193..195 the three green ones
    assert row[6] == "L" and row[7] == "", "the pattern is there, the signal is not (single signal, SS-42)"
    assert log.bars[195][0] == T0 + 195 * H1


def test_reverse_signal_does_not_replace_the_open_position() -> None:
    # long entry, then three red bars (4th candle green) form a SELL pattern while the long is open and in profit
    after = [[110_225, 110_240, 110_330, 110_235], [110_235, 110_230, 110_232, 110_190], [110_190, 110_170, 110_180, 110_150],
             [110_150, 110_140, 110_130, 110_120], [110_125, 110_121]]
    log, *_ = scenario(after)
    row = log.bars[195]  # the third red bar (entry bar 192 is green, so the 4th candle is not red)
    assert row[6] == "S" and row[7] == "", "a SELL pattern exists but the open long blocks it"
    assert not [e for e in log.events if e[3] == "S"], "no short is opened or logged while the long is open"
    assert [e[2] for e in log.events] == ["ENTRY", "EXIT"], "the long is never replaced"


# ---------------------------------------------------------------- skip reasons
def test_warm_up_data_skip_and_last_tick_skip() -> None:
    log, *_ = scenario([[110_225, 110_230]], trade_from=10**9)
    assert [(e[2], e[7]) for e in log.events] == [("SKIP", "WARMUP_DATA")]
    log, _, _, _, i = scenario([[110_225]])
    assert kinds(log) == [(i, "SKIP", "LAST_TICK")]


def test_gap_blocks_the_entry_and_a_gap_inside_the_three_candles_blocks_the_signal() -> None:
    n = 189
    base = 4 * n  # first tick of the first signal bar

    def gap_at(tick: int) -> Callable[[int, int], bool]:
        stamp = T0 + (tick // 4) * H1 + (tick % 4) * 60_000
        return lambda a, b: b == stamp

    reasons = {}
    for name, tick in (("before t+1", base + 12), ("inside t", base + 9), ("start of t", base + 8), ("start of t-2", base),
                       ("inside t-3", base - 2), ("start of t-3", base - 4), ("before t-3", base - 5)):
        log, *_ = scenario([[110_225, 110_230]], in_gap=gap_at(tick))
        reasons[name] = log.events[0][7]
    assert reasons == {"before t+1": "SKIPPED_BLOCKED:gap", "inside t": "SKIPPED_CONTIGUITY", "start of t": "SKIPPED_CONTIGUITY",
                       "start of t-2": "SKIPPED_CONTIGUITY", "inside t-3": "SKIPPED_CONTIGUITY", "start of t-3": "SIGNAL",
                       "before t-3": "SIGNAL"}, "t-3 counts only from its second tick; t-2..t from their first tick"
    log, *_ = scenario([[110_225, 110_230]], in_gap=lambda a, b: True)
    assert [e[7] for e in log.events] == ["SKIPPED_BLOCKED:gap"], "boundary gap wins and nothing is entered"
    assert all(e[2] == "SKIP" for e in log.events)


def test_beyond_level_size_and_margin_skips() -> None:
    log, *_ = scenario([[110_000, 110_001]])  # ask 110_008 <= SL 110_020
    assert (log.events[0][2], log.events[0][7], log.events[0][5]) == ("SKIP", "SKIPPED_BEYOND_LEVEL", 110_020)
    log, *_ = scenario([[110_000, 110_001]], side="S")  # bid 110_300 >= SL 110_280
    assert log.events[0][7] == "SKIPPED_BEYOND_LEVEL"
    log, *_ = scenario([[110_100, 110_110]])  # ask 110_108 > SL 110_020: a valid long, distance 88
    assert log.events[0][2] == "ENTRY"
    log, *_ = scenario([[110_225, 110_230]], spec=tz.Spec(digits=5, contract_size=100_000.0, start_balance=5.0))
    assert log.events[0][7] == "SKIPPED_SIZE" and log.events[0][6] == 0
    log, *_ = scenario([[110_225, 110_230]], spec=tz.Spec(digits=5, contract_size=100_000.0, leverage=0.5))
    assert log.events[0][7] == "SKIPPED_MARGIN" and log.events[0][6] == 46
    assert len(log.events) == 1


def test_every_skip_reason_is_produced() -> None:
    seen = set()
    for kw in ({"trade_from": 10**9}, {"in_gap": lambda a, b: True}, {"spec": tz.Spec(digits=5, contract_size=1e5, start_balance=5.0)},
               {"spec": tz.Spec(digits=5, contract_size=1e5, leverage=0.5)}):
        log, *_ = scenario([[110_225, 110_230]], **kw)
        seen |= {e[7] for e in log.events if e[2] == "SKIP"}
    seen |= {e[7] for e in scenario([[110_225]])[0].events}
    seen |= {e[7] for e in scenario([[110_000, 110_001]])[0].events}
    base = 4 * 189
    stamp = T0 + ((base + 9) // 4) * H1 + ((base + 9) % 4) * 60_000
    seen |= {e[7] for e in scenario([[110_225, 110_230]], in_gap=lambda a, b: b == stamp)[0].events}
    _, ts, *_ = scenario([[110_225, 110_230]])
    for code in (1, 2, 3):
        seen |= {e[7] for e in scenario([[110_225, 110_230]], blocked=np.full(len(ts), code, dtype=np.uint8))[0].events}
    assert {r for r in seen if r != "SIGNAL" and r != "END_OF_TEST"} == set(tz.SKIP_REASONS)


# ---------------------------------------------------------------- the variants differ as the specification says
def test_exit_target_changes_the_level_and_the_timing_only() -> None:
    ts, bid, ask = walk(bars=2400, seed=1)
    a, b = go(ts, bid, ask, D1_TP1), go(ts, bid, ask, D1_TP3)
    assert [x[:7] for x in a.bars] == [x[:7] for x in b.bars], "bars, ADR and patterns do not depend on the exit target"
    first_a, first_b = next(e for e in a.events if e[2] == "ENTRY"), next(e for e in b.events if e[2] == "ENTRY")
    assert first_a[:7] == first_b[:7], "same first signal, same fill, same SL, same size"
    adr = next(r for r in a.bars if r[0] == int(ts[first_a[0] - 1]) // H1 * H1)[5]
    assert first_a[8] - first_a[4] == rhu(adr) and first_b[8] - first_b[4] == rhu(3 * adr)
    assert {e[7] for e in a.events if e[2] == "EXIT"} >= {"TP"} and len([e for e in b.events if e[7] == "TP"]) < len([e for e in a.events if e[7] == "TP"])


def test_adr_method_changes_the_adr_and_the_warm_up() -> None:
    ts, bid, ask = walk(bars=1200, seed=3)
    d, h = frame(go(ts, bid, ask, D1_TP1)), frame(go(ts, bid, ask, H1_TP1))
    both = d["adr"].notna() & h["adr"].notna()
    assert both.any() and (d.loc[both, "adr"] != h.loc[both, "adr"]).all()
    assert d["adr"].notna().idxmax() == h["adr"].notna().idxmax() == 191, "8 days and 192 hours coincide on this grid"
    assert d.index[d["signal"] != ""].min() >= 191 and h.index[h["signal"] != ""].min() >= 195, "H1 needs 192 + 4 bars"


def test_variants_are_validated_and_there_are_exactly_four() -> None:
    assert len(set(tz.VARIANTS)) == 4
    for bad in (("W1", 1), ("D1", 2), ("D1", 0), ("h1", 1)):
        with pytest.raises(ValueError):
            tz.Variant(*bad)


# ---------------------------------------------------------------- rules over a long random walk
def check_trades(log: tz.Log, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, variant: tz.Variant) -> int:
    """Re-derive every trade from the bars and the ticks with an independent tick scan; return the number of trades."""
    rows = {b[0]: (k, b) for k, b in enumerate(log.bars)}
    balance = SPEC.start_balance
    events = log.events
    last = len(ts) - 1
    n_trades = 0
    for k, e in enumerate(events):
        if e[2] != "ENTRY":
            continue
        i, _, _, side, fill, sl, steps, _, tp = e
        assert ts[i] // H1 != ts[i - 1] // H1, "entries only on the first tick of a bar"
        j, row = rows[int(ts[i - 1]) // H1 * H1]  # the bar that closed on this tick
        assert row[6] == side and row[7] == side, "the bar that just closed must carry this signal"
        assert fill == (ask[i] if side == "L" else bid[i])
        sign = 1 if side == "L" else -1
        three = log.bars[j - 2:j + 1]
        assert sl == (min(x[3] for x in three) - BUF if side == "L" else max(x[2] for x in three) + BUF)
        adr = row[5]
        d_tp, d_step = rhu(variant.exit_tp * adr), rhu(adr / 3)
        assert tp == fill + sign * d_tp
        distance = sign * (fill - sl)
        assert distance > 0
        assert steps == math.floor(SPEC.risk * balance / (distance * STEP_VALUE) + 1e-9), "1% of the realised balance"
        # independent scan of the ticks after the entry
        stop, modify_at = sl, None
        want = (last, int(bid[last] if side == "L" else ask[last]), "END_OF_TEST")
        for m in range(i + 1, last + 1):
            price = int(bid[m] if side == "L" else ask[m])
            if modify_at is None and sign * (price - fill) >= d_step:
                stop, modify_at = fill, m
            if sign * (price - stop) <= 0:
                want = (m, price, "SL")
                break
            if sign * (price - tp) >= 0:
                want = (m, tp, "TP")
                break
        later = events[k + 1:]
        exit_ev = next(x for x in later if x[2] == "EXIT")
        assert (exit_ev[0], exit_ev[4], exit_ev[7]) == want, "stop/target fires on the FIRST tick that reaches it"
        assert exit_ev[3] == side and exit_ev[6] == steps and exit_ev[8] == tp and exit_ev[5] == stop
        between = later[:later.index(exit_ev)]
        assert [x[2] for x in between] == (["MODIFY"] if modify_at is not None else []), "one break-even move, none after the exit"
        if modify_at is not None:
            mod = between[0]
            assert (mod[0], mod[4], mod[5], mod[6], mod[8]) == (modify_at, int(bid[modify_at] if side == "L" else ask[modify_at]), fill, steps, tp)
        balance += sign * (exit_ev[4] - fill) * steps * STEP_VALUE
        n_trades += 1
    return n_trades


def test_every_trade_follows_the_rules_for_all_four_variants() -> None:
    total = 0
    reasons: set[str] = set()
    for seed in (1, 3):
        ts, bid, ask = walk(bars=2400, seed=seed)
        for variant in tz.VARIANTS:
            log = go(ts, bid, ask, variant)
            total += check_trades(log, ts, bid, ask, variant)
            reasons |= {e[7] for e in log.events}
            seq = [e[2] for e in log.events if e[2] in ("ENTRY", "EXIT")]
            assert seq == ["ENTRY", "EXIT"] * (len(seq) // 2), "every entry closed exactly once, no overlap"
    assert total >= 100
    assert {"SL", "TP", "END_OF_TEST", "BREAKEVEN"} <= reasons


def test_open_position_is_closed_on_the_last_tick() -> None:
    ts, bid, ask = walk(bars=700, seed=1, drift=0.5)
    for variant in tz.VARIANTS:
        ev = go(ts, bid, ask, variant).events
        exits = [e for e in ev if e[7] == "END_OF_TEST"]
        for e in exits:
            assert e[0] == len(ts) - 1 and e[4] == (bid[-1] if e[3] == "L" else ask[-1])
    ts2, bid2, ask2 = walk(bars=150, seed=1)
    assert not [e for e in go(ts2, bid2, ask2, D1_TP1).events if e[2] == "ENTRY"], "no ADR yet: no trade"


def test_warm_up_data_and_gaps_build_the_same_bars() -> None:
    ts, bid, ask = walk(bars=1500, seed=5)
    free = go(ts, bid, ask, D1_TP1)
    cut = len(ts) // 2
    held = go(ts, bid, ask, D1_TP1, trade_from=cut)
    assert [x[:7] for x in free.bars] == [x[:7] for x in held.bars], "warm-up data builds exactly the same bars, ADR and patterns"
    assert all(e[0] >= cut for e in held.events if e[2] == "ENTRY")
    assert any(e[7] == "WARMUP_DATA" for e in held.events)
    gapped = go(ts, bid, ask, D1_TP1, in_gap=lambda a, b: True)
    assert not [e for e in gapped.events if e[2] == "ENTRY"]
    assert {e[7] for e in gapped.events} == {"SKIPPED_BLOCKED:gap"}
    assert [x[:7] for x in free.bars] == [x[:7] for x in gapped.bars]


def test_random_gaps_block_exactly_the_signals_with_a_gap_in_the_span() -> None:
    ts, bid, ask = walk(bars=1500, seed=7)

    def holes(a: int, b: int) -> bool:
        return (b // 60_000) % 331 == 0

    hole = np.array([False] + [holes(int(ts[m - 1]), int(ts[m])) for m in range(1, len(ts))])
    log = go(ts, bid, ask, D1_TP1, in_gap=holes)
    first_tick = {int(ts[m]) // H1: m for m in range(len(ts)) if m == 0 or ts[m] // H1 != ts[m - 1] // H1}
    decided = [e for e in log.events if e[2] in ("SKIP", "ENTRY")]
    assert {"SKIPPED_CONTIGUITY", "SKIPPED_BLOCKED:gap", "SIGNAL"} <= {e[7] for e in decided}
    for e in decided:
        i = e[0]
        bar_t = int(ts[i - 1]) // H1
        inside = bool(hole[first_tick[bar_t - 3] + 1:i].any())  # from the 2nd tick of bar t-3 to the tick before t+1
        want = "SKIPPED_BLOCKED:gap" if hole[i] else "SKIPPED_CONTIGUITY" if inside else "SIGNAL"
        assert e[7] == want, (i, e)


def test_round_half_up_and_arithmetic_of_the_adr() -> None:
    assert [tz.round_half_up(x) for x in (0.49, 0.5, 1.5, 2.4999, 2.5)] == [0, 1, 2, 2, 3]
    s = 2412  # 8 daily ranges: ADR 301.5, step 100.5, TP3 904.5
    adr = s / 8
    assert (rhu(adr), rhu(3 * adr), rhu(adr / 3)) == (302, 905, 101)
    assert 24 * (s / 192) == pytest.approx(s / 8, abs=1e-12)


# ---------------------------------------------------------------- SS-49: a stop that is already in the market
# Spread 12 so that a trade with its stop at the bid is still affordable (distance 12 points -> 833 steps, margin 9 163 < 10 000).
# Long: SL = 110_020. Short (mirrored series): SL = 110_280. A long is triggered by the BID, a short by the ASK.
def test_stop_already_reached_on_the_entry_tick_skips_the_long() -> None:
    for bid_first, reached in ((110_020, True), (110_015, True), (110_021, False)):  # SL 110_020; ask = bid + 12
        log, ts, _, _, i = scenario([[bid_first, 110_030]], spread=12)
        if reached:
            assert log.events == [(i, int(ts[i]), "SKIP", "L", bid_first + 12, 110_020, 0, "SKIPPED_BEYOND_LEVEL", bid_first + 12 + 300)], bid_first
            assert not log.costs
        else:  # the stop one point further away: the very same series enters (negative test of the new rule)
            entry = log.events[0]
            assert (entry[2], entry[4], entry[5]) == ("ENTRY", 110_033, 110_020), bid_first
            assert entry[6] == math.floor(100.0 / (13 * STEP_VALUE) + 1e-9)


def test_stop_already_reached_on_the_entry_tick_skips_the_short() -> None:
    # ``after`` is written in long coordinates and mirrored (p -> 220_300 - p): bid 110_268 + spread 12 = ask 110_280 = SL
    for first, reached in ((110_032, True), (110_020, True), (110_033, False)):
        log, ts, _, _, i = scenario([[first, 110_030]], side="S", spread=12)
        bid_first = 220_300 - first
        if reached:
            assert log.events == [(i, int(ts[i]), "SKIP", "S", bid_first, 110_280, 0, "SKIPPED_BEYOND_LEVEL", bid_first - 300)], first
            assert not log.costs
        else:
            entry = log.events[0]
            assert (entry[2], entry[4], entry[5]) == ("ENTRY", bid_first, 110_280), first
            assert entry[6] == math.floor(100.0 / (13 * STEP_VALUE) + 1e-9)


def test_the_stop_test_uses_the_exit_side_of_the_quote_not_the_fill_side() -> None:
    # long: the fill (ask) is above the stop, so SS-34 alone would let it through; SS-49 looks at the bid
    log, *_ = scenario([[110_020, 110_030]], spread=12)
    assert log.events[0][4] > log.events[0][5], "ask above the stop: the old rule would not have skipped"
    assert log.events[0][7] == "SKIPPED_BEYOND_LEVEL"


# ---------------------------------------------------------------- costs (SS-50)
GOLD = tz.Spec(digits=3, contract_size=100.0, sl_buffer=0.20)


def gold_walk(bars: int = 2400, seed: int = 3) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ts, bid5, _ = walk(bars=bars, seed=seed)
    bid = 1_500_000 + (bid5 - 110_000) * 15  # 3 digits, prices around 1 500.000
    return ts, bid, bid + 160


def cost_case(name: str, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, tz.Spec, cs.Costs]:
    """Ticks (spread already stressed), spec and cost functions (rollovers over the walk's time range) of a named scenario."""
    if name == "gold":
        scn, spec = cs.scenario("SS06A", "SWAP2X", "XAUUSD"), GOLD
        ts, bid, ask = gold_walk(seed=seed)
    else:
        scn = cs.scenario("SS06A", "SWAPCUR", "EURUSD") if name == "fx-ss06a" else cs.scenario("SS06B", "SWAPCUR", "EURUSD")
        spec = SPEC
        ts, bid, ask = walk(bars=2400, seed=seed)
    bid, ask = cs.stress_ticks(bid, ask, scn.spread_mult)
    times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
    return ts, bid, ask, spec, cs.Costs(scn, times, weights)


COST_CASES = [(name, seed) for name in ("fx-ss06a", "fx-ss06b", "gold") for seed in (1, 3)]


def check_cost_ledger(log: tz.Log, bid: np.ndarray, ask: np.ndarray, spec: tz.Spec, k: cs.Costs) -> set[int]:
    """Recompute every cost row AND every position size from the logged events, with plain loops and the scenario numbers.

    The balance is recomputed here only to check the sizes; no total is asserted or printed. Returns the swap weights seen.
    """
    scn = k.scenario
    step_value = spec.contract_size * spec.lot_step / 10**spec.digits
    max_steps = rhu(spec.lot_max / spec.lot_step)
    balance = spec.start_balance
    rows = iter(log.costs)
    weights: set[int] = set()
    entry: tuple[int, int, int, int, int] | None = None  # tick, ms, sign, raw price, steps
    n_exits = 0
    for e in log.events:
        if e[2] == "ENTRY":
            i, t, _, side, raw, stop, steps, *_ = e
            want = min(math.floor(spec.risk * balance / (abs(raw - stop) * step_value) + 1e-9), max_steps)
            assert steps == want, "size = 1% of the balance recomputed WITH costs"
            entry = (i, t, 1 if side == "L" else -1, raw, steps)
        elif e[2] == "EXIT":
            assert entry is not None
            n_exits += 1
            i0, t0, sign, raw_in, steps = entry
            i, t1, _, _, raw_out, *_ = e
            slip_in = scn.slip_points + math.floor(scn.slip_spread_mult * int(ask[i0] - bid[i0]) + 0.5)
            slip_out = scn.slip_points + math.floor(scn.slip_spread_mult * int(ask[i] - bid[i]) + 0.5)
            booked_in = raw_in + slip_in if sign > 0 else raw_in - slip_in  # a long enters by buying
            booked_out = raw_out - slip_out if sign > 0 else raw_out + slip_out  # a long exits by selling
            weight = sum(w for r, w in zip(k.roll_ms, k.roll_w, strict=True) if t0 < r <= t1)
            swap = (scn.swap_long if sign > 0 else scn.swap_short) * weight * steps * step_value
            commission = scn.commission_per_lot * steps * spec.lot_step
            row = next(rows)
            assert row[:4] == (i, slip_in, slip_out, weight)
            assert row[4] == pytest.approx(swap, rel=1e-12, abs=1e-12) and row[5] == pytest.approx(commission, rel=1e-12, abs=1e-12)
            balance += sign * (booked_out - booked_in) * steps * step_value + swap - commission
            weights.add(weight)
            entry = None
    assert n_exits == len(log.costs) and next(rows, None) is None, "one cost row per closed position"
    return weights


def test_zero_costs_give_the_same_logs_as_no_costs() -> None:
    for seed in (1, 3):
        ts, bid, ask = walk(bars=2400, seed=seed)
        for variant in (D1_TP1, D1_TP3, H1_TP1):
            plain = go(ts, bid, ask, variant)
            for zero in (cs.ZERO, cs.Costs(cs.scenario("BASE", "SWAP0", "EURUSD"))):
                same = go(ts, bid, ask, variant, costs=zero)
                assert same.events == plain.events
                assert repr(same.bars) == repr(plain.bars), "bars (NaN included) identical"
                assert same.costs == plain.costs
                assert len(same.costs) == sum(1 for e in same.events if e[2] == "EXIT") > 0
                assert all(r[1:] == (0, 0, 0, 0.0, 0.0) for r in same.costs), "all zeros"


def test_costs_change_the_booking_not_the_logged_prices() -> None:
    ts, bid, ask, _, k = cost_case("fx-ss06b", 1)
    plain, costed = go(ts, bid, ask, D1_TP1), go(ts, bid, ask, D1_TP1, costs=k)
    assert costed.events[0] == plain.events[0], "the first entry is sized on the unchanged balance: same raw price, stop, size"
    assert costed.costs[0][1:3] == (10, 10)
    assert any(r[5] > 0 for r in costed.costs), "SS-06B commission is booked"
    assert costed.events != plain.events, "the balance differs after the first trade, so later sizes differ"


def test_cost_rows_and_sizes_match_an_independent_recomputation() -> None:
    seen: set[int] = set()
    for name, seed in COST_CASES:
        ts, bid, ask, spec, k = cost_case(name, seed)
        for variant in (D1_TP1, D1_TP3):
            log = go(ts, bid, ask, variant, spec=spec, costs=k)
            assert len(log.costs) >= 5, (name, seed, variant)
            seen |= check_cost_ledger(log, bid, ask, spec, k)
    # How a weight of 3 was made sure of: these walks start on Friday 2017-07-14 21:00 UTC and run 100 days, so they hold
    # fourteen Wednesday rollovers (weight 3); the assertion checks that some trade really spans exactly one of them.
    assert 3 in seen and {0, 1} <= seen


def datetime_utc(ms: int) -> str:
    return pd.Timestamp(ms, unit="ms", tz="UTC").strftime("%Y-%m-%d %H:%M")


def test_a_trade_spanning_exactly_one_wednesday_rollover_has_weight_three() -> None:
    # The entry tick is moved to Tuesday 2017-07-25 21:00 UTC, which IS Tuesday's rollover (opened at the instant: not
    # charged); the last tick is Wednesday 2017-07-26 21:03 UTC (after Wednesday's rollover at 21:00: weight 3).
    flat = [[110_235, 110_236, 110_234, 110_235]] * 24
    for side, rate in (("L", -1.3), ("S", -1.4)):
        bars = hist(189) + SIG + [[110_225, 110_230, 110_240, 110_235], *flat]
        ts, bid, ask = feed(mirrored(bars) if side == "S" else bars)
        ts = ts + 3 * DAY  # whole days: the day clock keeps its alignment
        assert datetime_utc(int(ts[4 * 192])) == "2017-07-25 21:00" and datetime_utc(int(ts[-1])) == "2017-07-26 21:03"
        times, weights = cs.rollovers(int(ts[0]), int(ts[-1]))
        k = cs.Costs(cs.scenario("SS06B", "SWAPCUR", "GBPUSD"), times, weights)
        log = go(ts, bid, ask, D1_TP1, costs=k)
        entry, exit_ = log.events[0], log.events[-1]
        assert entry[2] == "ENTRY" and exit_[7] == "END_OF_TEST" and len(log.events) == 2
        assert int(ts[4 * 192]) in times, "Tuesday's rollover is exactly at the entry tick"
        row = log.costs[0]
        assert row[:4] == (len(ts) - 1, 10, 10, 3)
        assert row[4] == pytest.approx(rate * 3 * entry[6] * STEP_VALUE) and row[5] == pytest.approx(7.0 * entry[6] * 0.01)


def test_a_break_even_exit_is_booked_with_slippage_and_the_modify_costs_nothing() -> None:
    k = cs.Costs(cs.scenario("SS06A", "SWAP0", "EURUSD"))  # slippage 10 points, no commission, no swap
    log, _, _, _, i = scenario([[110_225, 110_340, 110_240, 110_233, 110_100]], costs=k)
    assert kinds(log) == [(i, "ENTRY", "SIGNAL"), (i + 1, "MODIFY", "BREAKEVEN"), (i + 3, "EXIT", "SL")]
    assert log.events[2][4] == 110_233, "the logged exit price is the raw tick price"
    assert log.costs == [(i + 3, 10, 10, 0, 0.0, 0.0)], "one row for the whole trade: nothing is charged for the MODIFY"
    log, *_ = scenario([[110_225, 110_340, 110_240, 110_233, 110_100]], side="S", costs=k)  # the short mirror
    assert log.costs[0][1:3] == (10, 10)


def test_take_profit_is_booked_at_its_level_with_the_spread_of_the_triggering_tick() -> None:
    gold = cs.Costs(cs.scenario("SS06A", "SWAP0", "XAUUSD"))  # slippage = round_half_up(0.5 * spread)
    log, _, _, _, i = scenario([[110_225, 110_340, 110_600, 110_700]], spread=9, costs=gold)
    assert [e[7] for e in log.events] == ["SIGNAL", "BREAKEVEN", "TP"] and log.events[2][4] == 110_534  # fill 110_234 (ask, spread 9) + 300
    assert log.costs == [(i + 2, 5, 5, 0, 0.0, 0.0)], "0.5 * 9 = 4.5 -> 5 points on both executions"


# --- data policy (SS-35, 7.6): ``blocked`` refuses a NEW ENTRY only, right after the gap check ---------------------------------

POLICY_EXITS = {
    "stop-loss": [[110_225, 110_021, 110_000]],
    "take-profit": [[110_225, 110_340, 110_600, 110_700]],
    "break-even-then-stop": [[110_225, 110_340, 110_240, 110_233, 110_100]],
    "break-even-and-tp-same-tick": [[110_225, 110_700]],
    "end-of-test": [[110_225, 110_230, 110_240, 110_235]],
    "signal-while-open": [[110_225, 110_230, 110_200, 110_210], [110_210, 110_205, 110_260, 110_250],
                          [110_250, 110_245, 110_290, 110_280], [110_280, 110_275, 110_320, 110_310], [110_700, 110_690]],
}
MIXED = np.array([0, 1, 2, 3], dtype=np.uint8)


def same_log(a: tz.Log, b: tz.Log) -> bool:
    return a.events == b.events and repr(a.bars) == repr(b.bars) and a.costs == b.costs


def flagged(n: int, ticks: set[int], code: int = 1) -> np.ndarray:
    out = np.zeros(n, dtype=np.uint8)
    out[sorted(ticks)] = code
    return out


def all_but(n: int, free: set[int], code: int = 1) -> np.ndarray:
    out = np.full(n, code, dtype=np.uint8)
    out[sorted(free)] = 0
    return out


def attempts(log: tz.Log) -> set[int]:
    """Ticks on which the run tried to open a position (an ENTRY row or a SKIP row)."""
    return {e[0] for e in log.events if e[2] in ("ENTRY", "SKIP")}


def hist_len(variant: tz.Variant) -> int:
    return 193 if variant.adr_method == "H1" else 189


@pytest.mark.parametrize("variant", tz.VARIANTS, ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
def test_policy_p0_none_and_all_zero_equal_a_run_without_the_parameter(variant: tz.Variant) -> None:
    ts, bid, ask = walk(bars=2400, seed=3)
    plain = go(ts, bid, ask, variant)
    assert any(e[2] == "ENTRY" for e in plain.events)
    for blocked in (None, np.zeros(len(ts), dtype=np.uint8)):
        assert same_log(plain, tz.run(ts, ts, bid, ask, ts + SHIFT, variant, SPEC, blocked=blocked))


@pytest.mark.parametrize("variant", tz.VARIANTS, ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
@pytest.mark.parametrize("side", ["L", "S"])
def test_policy_refused_entry_tick_is_a_skip_and_the_same_series_with_code_0_enters(variant: tz.Variant, side: str) -> None:
    after = [[110_225, 110_230, 110_240, 110_235]]
    base, ts, bid, ask, i = scenario(after, side=side, n_hist=hist_len(variant), variant=variant)
    assert base.events[0][2] == "ENTRY"
    fill = int(ask[i]) if side == "L" else int(bid[i])
    for code in (0, 1, 2, 3):
        log, *_ = scenario(after, side=side, n_hist=hist_len(variant), variant=variant, blocked=flagged(len(ts), {i}, code))
        if code == 0:
            assert same_log(base, log)
        else:
            assert log.events == [(i, int(ts[i]), "SKIP", side, fill, 0, 0, f"SKIPPED_BLOCKED:P{code}", 0)], "dropped, nothing carried on"
            assert not log.costs
            assert [x[:7] for x in log.bars] == [x[:7] for x in base.bars]


@pytest.mark.parametrize("variant", tz.VARIANTS, ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
@pytest.mark.parametrize("side", ["L", "S"])
@pytest.mark.parametrize("name", list(POLICY_EXITS))
def test_policy_exits_and_break_even_on_refused_ticks_are_unchanged(name: str, side: str, variant: tz.Variant) -> None:
    base, ts, *_, i = scenario(POLICY_EXITS[name], side=side, n_hist=hist_len(variant), variant=variant)
    assert base.events[0][2] == "ENTRY" and i == base.events[0][0]
    for code in (1, 2, 3):
        log, *_ = scenario(POLICY_EXITS[name], side=side, n_hist=hist_len(variant), variant=variant, blocked=all_but(len(ts), {i}, code))
        assert same_log(base, log), "every tick except the entry tick is flagged: nothing but the entry may notice"


def test_policy_hand_built_cases_contain_every_protective_event() -> None:
    seen: set[str] = set()
    for name in POLICY_EXITS:
        _, ts, *_, i = scenario(POLICY_EXITS[name])
        log, *_ = scenario(POLICY_EXITS[name], blocked=all_but(len(ts), {i}))
        seen |= {e[7] for e in log.events if e[2] in ("EXIT", "MODIFY")}
    assert seen == {"SL", "TP", "BREAKEVEN", "END_OF_TEST"}


@pytest.mark.parametrize("variant", tz.VARIANTS, ids=lambda v: f"{v.adr_method}-TP{v.exit_tp}")
def test_policy_exits_on_refused_ticks_on_random_walks(variant: tz.Variant) -> None:
    seen: set[str] = set()
    for seed in (1, 3):
        ts, bid, ask = walk(bars=2400, seed=seed)
        base = go(ts, bid, ask, variant)
        blocked = all_but(len(ts), attempts(base))  # every tick refused except the entry attempts
        log = tz.run(ts, ts, bid, ask, ts + SHIFT, variant, SPEC, blocked=blocked)
        assert same_log(base, log)
        seen |= {e[7] for e in log.events if e[2] in ("EXIT", "MODIFY") and blocked[e[0]] != 0}
    assert {"SL", "BREAKEVEN", "END_OF_TEST"} | ({"TP"} if variant.exit_tp == 1 else set()) <= seen, seen  # TP3 is rarely reached


def test_policy_reason_order_gap_first_then_policy_then_contiguity_then_the_rest() -> None:
    base = 4 * 189  # first tick of the first signal bar; the entry tick is base + 12

    def gap_at(tick: int) -> Callable[[int, int], bool]:
        stamp = T0 + (tick // 4) * H1 + (tick % 4) * 60_000
        return lambda a, b: b == stamp

    _, ts, *_ = scenario([[110_225, 110_230]])
    ones = np.ones(len(ts), dtype=np.uint8)
    # a gap right before the entry tick: the gap reason only, the policy reason is not logged
    log, *_ = scenario([[110_225, 110_230]], in_gap=gap_at(base + 12), blocked=ones)
    assert [e[7] for e in log.events] == ["SKIPPED_BLOCKED:gap"]
    # a contiguity gap inside bar t: without the policy SKIPPED_CONTIGUITY, with it the policy comes first
    log, *_ = scenario([[110_225, 110_230]], in_gap=gap_at(base + 9))
    assert [e[7] for e in log.events] == ["SKIPPED_CONTIGUITY"]
    for code in (1, 2, 3):
        log, *_ = scenario([[110_225, 110_230]], in_gap=gap_at(base + 9), blocked=flagged(len(ts), {base + 12}, code))
        assert [e[7] for e in log.events] == [f"SKIPPED_BLOCKED:P{code}"], "gap -> policy -> contiguity"
    # warm-up and last tick beat the policy
    log, *_ = scenario([[110_225, 110_230]], trade_from=10**9, blocked=ones)
    assert [e[7] for e in log.events] == ["WARMUP_DATA"]
    log, *_ = scenario([[110_225]], blocked=np.ones(len(ts) - 1, dtype=np.uint8))
    assert [e[7] for e in log.events] == ["LAST_TICK"]
    # the policy beats BEYOND_LEVEL, SIZE and MARGIN (the strategy-specific reasons come after it)
    flag = flagged(len(ts), {base + 12}, 2)
    cases = (([[110_000, 110_001]], SPEC, "L"), ([[110_000, 110_001]], SPEC, "S"),
             ([[110_225, 110_230]], tz.Spec(digits=5, contract_size=100_000.0, start_balance=5.0), "L"),
             ([[110_225, 110_230]], tz.Spec(digits=5, contract_size=100_000.0, leverage=0.5), "L"))
    for after, spec, side in cases:
        open_log, *_ = scenario(after, side=side, spec=spec)
        assert open_log.events[0][7] in ("SKIPPED_BEYOND_LEVEL", "SKIPPED_SIZE", "SKIPPED_MARGIN")
        log, *_ = scenario(after, side=side, spec=spec, blocked=flag)
        assert [(e[2], e[7], e[5], e[6], e[8]) for e in log.events] == [("SKIP", "SKIPPED_BLOCKED:P2", 0, 0, 0)]


def test_policy_random_blocked_array_refuses_some_entries_takes_others_for_every_variant() -> None:
    ts, bid, ask = walk(bars=2400, seed=3)
    blocked = np.random.default_rng(11).choice(MIXED, size=len(ts), p=[0.5, 0.2, 0.15, 0.15])
    for variant in tz.VARIANTS:
        free = go(ts, bid, ask, variant)
        log = tz.run(ts, ts, bid, ask, ts + SHIFT, variant, SPEC, blocked=blocked)
        refused = [e for e in log.events if e[2] == "SKIP" and e[7].startswith("SKIPPED_BLOCKED:P")]
        taken = [e for e in log.events if e[2] == "ENTRY"]
        assert len(refused) >= 3 and len(taken) >= 3, (variant, len(refused), len(taken))
        assert all(e[7] == f"SKIPPED_BLOCKED:P{blocked[e[0]]}" for e in refused)
        assert all(blocked[e[0]] == 0 for e in taken), "no entry on a flagged tick"
        assert [x[:6] for x in free.bars] == [x[:6] for x in log.bars], "bars and ADR never see the policy"


@pytest.mark.parametrize("chunk", [1, 3, 7])
def test_policy_path_is_the_same_for_any_chunk_size(chunk: int, monkeypatch: pytest.MonkeyPatch) -> None:
    rng = np.random.default_rng(5)
    runs: list[tuple[tz.Variant, np.ndarray, np.ndarray, np.ndarray, np.ndarray, tz.Log]] = []
    for variant in tz.VARIANTS:
        for after, side in (([[110_225, 110_340, 110_600, 110_700]], "L"), ([[110_225, 110_230, 110_240, 110_235]], "S")):
            bars = hist(hist_len(variant)) + SIG + after
            ts, bid, ask = feed(mirrored(bars) if side == "S" else bars)
            blocked = rng.choice(MIXED, size=len(ts), p=[0.5, 0.2, 0.15, 0.15])
            blocked[4 * (hist_len(variant) + 3)] = 2  # the entry tick of this series is refused
            runs.append((variant, ts, bid, ask, blocked, tz.run(ts, ts, bid, ask, ts + SHIFT, variant, SPEC, blocked=blocked)))
    ts, bid, ask = walk(bars=700, seed=1)
    blocked = rng.choice(MIXED, size=len(ts), p=[0.5, 0.2, 0.15, 0.15])
    for variant in (D1_TP1, H1_TP3):
        runs.append((variant, ts, bid, ask, blocked, tz.run(ts, ts, bid, ask, ts + SHIFT, variant, SPEC, blocked=blocked)))
    monkeypatch.setattr(tz, "CHUNK_TICKS", chunk)
    for variant, ts, bid, ask, blocked, want in runs:
        assert same_log(tz.run(ts, ts, bid, ask, ts + SHIFT, variant, SPEC, blocked=blocked), want), (variant, chunk)
    assert any(e[7] == "SKIPPED_BLOCKED:P2" for *_, want in runs for e in want.events)
