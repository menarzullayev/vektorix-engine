"""The Breakout Targets parity reference: indicators and boxes against an independent computation, and rule invariants."""

import itertools
import math

import numpy as np
import pandas as pd
import pytest

from vektorix.backtest import breakout_reference as br
from vektorix.backtest import costs as cm

H1 = 3_600_000
M15 = 900_000
SPEC = br.Spec(digits=5, contract_size=100_000.0)
GOLD = br.Spec(digits=3, contract_size=100.0)
V1, V2, V3 = br.Variant(1), br.Variant(2), br.Variant(3)
Ticks = tuple[np.ndarray, np.ndarray, np.ndarray]
STEP_VALUE = 0.01  # account currency per point for one lot step of the EURUSD-like spec above


def walk(bars: int = 4000, per_bar: int = 40, seed: int = 11) -> Ticks:
    """``bars`` one-hour bars of ``per_bar`` ticks each; spread 8 points."""
    rng = np.random.default_rng(seed)
    n = bars * per_bar
    ts = 1_500_000_000_000 // H1 * H1 + np.arange(n, dtype=np.int64) * (H1 // per_bar)
    bid = 110_000 + np.cumsum(rng.integers(-9, 10, n)).astype(np.int64)
    return ts, bid, bid + 8


def go(t: Ticks, variant: br.Variant = V1, frame: int = H1, spec: br.Spec = SPEC, **kw: object) -> br.Log:
    return br.run(t[0], t[0], t[1], t[2], frame, spec, variant, **kw)  # type: ignore[arg-type]


def frame(log: br.Log) -> pd.DataFrame:
    return pd.DataFrame(log.bars, columns=list(br.BAR_COLUMNS))


def trades(log: br.Log) -> list[tuple[br.EventRow, br.EventRow]]:
    pairs = [e for e in log.events if e[2] in ("ENTRY", "EXIT")]
    assert [e[2] for e in pairs] == ["ENTRY", "EXIT"] * (len(pairs) // 2), "entries and exits must alternate"
    return list(zip(pairs[::2], pairs[1::2], strict=True))


def first_entry(log: br.Log) -> br.EventRow:
    return next(e for e in log.events if e[2] == "ENTRY")


def touches(side: str, bid: int, ask: int, level: int, kind: str) -> bool:
    """Long levels are compared with bid, short levels with ask; a target is above a long and below a short."""
    if side == "L":
        return bid >= level if kind == "TP" else bid <= level
    return ask <= level if kind == "TP" else ask >= level


def one_tick_bars(prices: list[int]) -> Ticks:
    """One tick per hourly bar, so that O = H = L = C = the price."""
    ts = 1_500_000_000_000 // H1 * H1 + np.arange(len(prices), dtype=np.int64) * H1
    bid = np.array(prices, dtype=np.int64)
    return ts, bid, bid + 8


def test_bars_and_indicators_match_an_independent_pandas_computation() -> None:
    t = walk()
    ts, bid, _ = t
    f = frame(go(t))
    assert len(f) == 3999, "the last, still open bar must not be logged"
    ticks = pd.DataFrame({"bar": ts // H1 * H1, "p": bid})
    ref = ticks.groupby("bar")["p"].agg(["first", "max", "min", "last"]).iloc[:-1].reset_index()
    assert (f[["open_ms", "o", "h", "l", "c"]].to_numpy() == ref.to_numpy()).all()
    o, h, lo, c = (ref[k].to_numpy() for k in ("first", "max", "min", "last"))
    # ATR: Wilder RMA seeded with the mean of the first 14 true ranges
    prev = np.roll(c, 1)
    true_range = np.maximum.reduce([h - lo, np.abs(h - prev), np.abs(lo - prev)])[1:]  # TR exists from the second bar
    atr = np.full(len(ref), np.nan)
    atr[14] = true_range[:14].mean()
    for k in range(15, len(ref)):
        atr[k] = (atr[k - 1] * 13 + true_range[k - 1]) / 14
    assert f["atr"].iloc[:14].isna().all() and not f["atr"].iloc[14:].isna().any()
    assert np.allclose(f["atr"].to_numpy()[14:], atr[14:], rtol=0, atol=1e-9)
    # WMA and EMA of the body
    body = pd.Series(np.abs(c - o), dtype=float)
    wma = body.rolling(99).apply(lambda x: float(np.dot(np.arange(1, 100), x)) / 4950.0, raw=True)
    ema = np.full(len(ref), np.nan)
    ema[98] = body.iloc[:99].mean()  # seeded with the simple mean of the first 99 bodies
    for k in range(99, len(ref)):
        ema[k] = 0.02 * body.iloc[k] + 0.98 * ema[k - 1]
    assert f["v1"].iloc[:98].isna().all() and f["v2"].iloc[:98].isna().all()
    assert np.allclose(f["v1"].to_numpy()[98:], wma.to_numpy()[98:], rtol=0, atol=1e-9)
    assert np.allclose(f["v2"].to_numpy()[98:], ema[98:], rtol=1e-12, atol=0)
    cross = (wma < ema) & (wma.shift(1) >= pd.Series(ema).shift(1))
    assert (f["cross"].to_numpy() == cross.to_numpy().astype(int)).all()
    assert f["cross"].sum() > 20, "the walk must contain crossunders for this test to mean anything"


def test_pivots_are_strict_and_confirmed_forty_nine_bars_late() -> None:
    f = frame(go(walk()))
    h, lo = f["h"], f["l"]
    for name, src, cmp, idx_col, lvl_col in (("high", h, lambda s, o: s > o, "piv_hi_idx", "piv_hi_lvl"),
                                             ("low", lo, lambda s, o: s < o, "piv_lo_idx", "piv_lo_lvl")):
        agg = "max" if name == "high" else "min"
        left = getattr(src.shift(1).rolling(49), agg)()
        right = getattr(src[::-1].shift(1).rolling(49), agg)()[::-1]
        pivot = cmp(src, left) & cmp(src, right)
        marked = pd.Series(np.where(pivot, np.arange(len(f)), np.nan)).shift(49).ffill().fillna(-1).astype(int)
        assert (f[idx_col].to_numpy() == marked.to_numpy()).all(), name
        have = f[idx_col] >= 0
        assert (f.loc[have, lvl_col].to_numpy() == src.to_numpy()[f.loc[have, idx_col].to_numpy()]).all()
        assert f[idx_col].iloc[:98].eq(-1).all(), "no pivot can be known before bar 98 (look-ahead)"
        assert pivot.sum() > 20


@pytest.mark.parametrize("side", ["high", "low"])
@pytest.mark.parametrize("tie_at", [None, 30, 40, 60, 70])
def test_a_tied_price_inside_the_window_means_no_pivot(side: str, tie_at: int | None) -> None:
    extreme = 1200 if side == "high" else 800
    prices = [1000] * 130
    prices[49] = extreme
    if tie_at is not None:
        prices[tie_at] = extreme  # equal on the left or on the right of the candidate: SS-24 strict comparison
    f = frame(go(one_tick_bars(prices)))
    col = "piv_hi_idx" if side == "high" else "piv_lo_idx"
    assert (f[col].iloc[:98] == -1).all()
    if tie_at is None:
        assert (f[col].iloc[98:] == 49).all(), "confirmed exactly when the 49th later bar has closed"
    else:
        assert (f[col].iloc[98:] == -1).all()


def simulate_boxes(f: pd.DataFrame) -> pd.DataFrame:
    """A second, spec-literal implementation of the box machine on the logged bars (pivots from the log)."""
    boxes: list[dict[str, int]] = []
    wede = 0
    rows = []
    for t in range(len(f)):
        if boxes:
            wede = boxes[0]["right"]
        hi, lo_i = int(f["piv_hi_idx"][t]), int(f["piv_lo_idx"][t])
        c = int(f["c"][t])
        if f["cross"][t] and hi >= 0 and lo_i >= 0:
            if hi > lo_i:
                start, top, bot = hi, int(f["piv_hi_lvl"][t]), int(f["l"][hi + 1:t + 1].min())
            else:
                start, bot, top = lo_i, int(f["piv_lo_lvl"][t]), int(f["h"][lo_i + 1:t + 1].max())
            if bot <= c <= top and start > wede:
                boxes = [{"start": start, "top": top, "bot": bot, "right": t}, *boxes]
        row = (wede, len(boxes), *((boxes[0]["start"], boxes[0]["top"], boxes[0]["bot"]) if boxes else (-1, -1, -1)))
        sig = ""
        alive = []
        for b in reversed(boxes):
            if c > b["top"]:
                sig = "L"
            elif c < b["bot"]:
                sig = "S"
            else:
                b["right"] = t
                alive.append(b)
        boxes = alive[::-1]
        rows.append((*row, sig))
    return pd.DataFrame(rows, columns=["wede", "n_boxes", "box_start", "box_top", "box_bot", "signal"])


def test_boxes_wede_and_signals_match_an_independent_simulation() -> None:
    for seed in (11, 2, 7):
        f = frame(go(walk(seed=seed)))
        want = simulate_boxes(f)
        assert (f[list(want.columns)].to_numpy() == want.to_numpy()).all(), seed
        assert (f["signal"] != "").sum() >= 10


@pytest.mark.parametrize(("bars", "seed", "at_least"), [(4000, 11, 8), (3000, 68, 4)])  # seed 68: a pivot sits exactly on wede
def test_one_box_at_a_time_and_a_new_box_starts_at_or_after_the_breakout_bar(bars: int, seed: int, at_least: int) -> None:
    f = frame(go(walk(bars=bars, seed=seed)))
    alive_since: int | None = None  # box start while a box survives
    removed_at: int | None = None
    created = 0
    for t, (_, row) in enumerate(f.iterrows()):
        assert row["n_boxes"] <= 1
        if row["n_boxes"] == 1:
            if alive_since is None:  # a box was created on this very bar
                created += 1
                assert row["cross"] == 1, "boxes are only built on a crossunder"
                assert row["box_bot"] <= row["c"] <= row["box_top"] and row["signal"] == ""
                assert row["box_start"] <= t - 49 and row["box_start"] > row["wede"]
                if removed_at is not None:
                    assert row["box_start"] >= removed_at, "wede: the new box must start on or after the breakout bar"
                alive_since = int(row["box_start"])
            else:
                assert row["box_start"] == alive_since, "an open box is never rebuilt"
                assert row["wede"] == t - 1, "wede is the right edge written on the previous bar"
            if row["signal"] != "":
                alive_since, removed_at = None, t
                assert row["c"] > row["box_top"] if row["signal"] == "L" else row["c"] < row["box_bot"]
        else:
            alive_since = None
    assert created >= at_least


def test_a_breakout_on_the_creation_bar_is_impossible() -> None:
    """A box is only created when bot <= C <= top, so the creation bar is never a breakout bar (strict tests)."""
    f = frame(go(walk(seed=2)))
    prev_alive = False
    for _, row in f.iterrows():
        if row["n_boxes"] == 1 and not prev_alive:
            assert row["signal"] == ""
        prev_alive = bool(row["n_boxes"] == 1 and row["signal"] == "")


def test_no_request_before_the_warm_up_and_no_order_before_its_next_bar() -> None:
    log = go(walk())
    f = frame(log)
    assert br.WARM_UP_BARS == 495
    assert (f["signal"].iloc[:br.WARM_UP_BARS] != "").any(), "the box machine runs during warm-up (this walk breaks out there)"
    assert (f["request"].iloc[:br.WARM_UP_BARS] == "").all()
    assert (f["request"].iloc[br.WARM_UP_BARS:] != "").any()
    first = int(np.flatnonzero(f["request"].to_numpy() != "")[0])
    assert first >= br.WARM_UP_BARS
    assert min(e[1] for e in log.events) >= int(f["open_ms"].iloc[first]) + H1


def test_every_entry_has_one_exit_and_follows_the_rules() -> None:
    all_trades = 0
    for seed in (11, 2, 5, 4):
        for variant in (V1, V2, V3):
            ticks = walk(seed=seed)
            ts, bid, ask = ticks
            log = go(ticks, variant)
            f = frame(log)
            by_open = {int(o): k for k, o in enumerate(f["open_ms"])}
            balance = SPEC.start_balance
            mult = br.TP_MULT[variant.exit_target - 1]
            for entry, exit_ in trades(log):
                all_trades += 1
                i, _, _, side, price, stop, steps, _, tp = entry
                bar_open = int(ts[i] // H1 * H1)
                assert ts[i - 1] // H1 * H1 != bar_open, "entries only on the first tick of a bar"
                sig = f.iloc[by_open[bar_open - H1]]
                assert sig["request"] == side and sig["signal"] == side, "the bar that just closed must carry this signal"
                assert price == (ask[i] if side == "L" else bid[i])
                dist = math.floor(5.0 * sig["atr"] + 0.5)  # ATR frozen on the signal bar
                assert stop == (sig["l"] - dist if side == "L" else sig["h"] + dist)
                risk = abs(price - stop)
                assert risk > 0
                reach = math.floor(mult * risk + 0.5)
                assert tp == (price + reach if side == "L" else price - reach), "TP distance is measured from the fill, not from C"
                assert steps == math.floor(SPEC.risk * balance / (risk * STEP_VALUE) + 1e-9), "1% of the realised balance over R"
                j, _, _, xside, xprice, xstop, xsteps, reason, xtp = exit_
                assert (xside, xstop, xsteps, xtp) == (side, stop, steps, tp) and j > i
                assert reason in ("SL", "TP", "END_OF_TEST")
                for k in range(i + 1, j):
                    assert not touches(side, bid[k], ask[k], stop, "SL") and not touches(side, bid[k], ask[k], tp, "TP"), (
                        "a level must fire on the FIRST tick that reaches it")
                if reason == "SL":
                    assert touches(side, bid[j], ask[j], stop, "SL") and xprice == (bid[j] if side == "L" else ask[j]), "a stop fills at the tick price"
                elif reason == "TP":
                    assert touches(side, bid[j], ask[j], tp, "TP") and xprice == tp, "a take profit fills at its level"
                else:
                    assert j == len(ts) - 1 and xprice == (bid[j] if side == "L" else ask[j])
                balance += (1 if side == "L" else -1) * (xprice - price) * steps * STEP_VALUE
    assert all_trades >= 60


def test_exit_target_sets_the_take_profit_distance_and_nothing_else() -> None:
    took_profit = 0
    for seed in (11, 2, 5):
        ticks = walk(seed=seed)
        logs = {v.exit_target: go(ticks, v) for v in (V1, V2, V3)}
        entries = {k: first_entry(lg) for k, lg in logs.items()}
        base = entries[1]
        for e in entries.values():
            assert e[:2] == base[:2] and e[3:7] == base[3:7] and e[8] != 0, "same signal, fill, stop and size in every variant"
        risk = abs(base[4] - base[5])
        sign = 1 if base[3] == "L" else -1
        assert [entries[k][8] - base[4] for k in (1, 2, 3)] == [sign * math.floor(m * risk + 0.5) for m in (0.5, 1.0, 1.5)]
        # the closing tick of the first trade: a nearer target never fires later, and each variant exits at ITS level
        exits = {k: next(e for e in lg.events if e[2] == "EXIT") for k, lg in logs.items()}
        assert exits[1][0] <= exits[2][0] <= exits[3][0]
        for k, x in exits.items():
            if x[7] == "TP":
                took_profit += 1
                assert x[4] == entries[k][8]
    assert took_profit >= 3


def test_invalid_exit_targets_are_rejected() -> None:
    for bad in (0, 4, -1):
        with pytest.raises(ValueError, match="exit_target"):
            br.Variant(bad)


def test_frame_is_a_parameter_and_warm_up_counts_bars_not_time() -> None:
    ticks = walk(bars=1500, seed=5)
    h1, m15 = go(ticks, frame=H1), go(ticks, frame=M15)
    assert len(h1.bars) == 1499 and len(m15.bars) == 5999
    assert all(b[0] % M15 == 0 for b in m15.bars)
    f = frame(m15)
    assert (f["request"].iloc[:br.WARM_UP_BARS] == "").all()
    assert (f["request"] != "").any()


def test_no_bar_exists_for_an_interval_without_ticks() -> None:
    ts, bid, ask = walk(bars=700, seed=3)
    keep = (ts // H1 != ts[0] // H1 + 300)  # the 301st hour has no tick at all
    t = (ts[keep], bid[keep], ask[keep])
    f = frame(go(t))
    assert len(f) == 698
    assert int(f["open_ms"].diff().max()) == 2 * H1 and (f["open_ms"].diff().dropna() == H1).sum() == 696
    full = frame(go((ts, bid, ask)))
    assert f["open_ms"].iloc[300] == full["open_ms"].iloc[300] + H1 and f["open_ms"].iloc[299] == full["open_ms"].iloc[299], "consecutive bar indexes run over bars, not over time"


def test_signal_with_an_open_position_is_ignored_even_if_the_stop_closes_it_on_that_tick() -> None:
    """SS-11: bar close first (the position is still open: no request), then the protective level, then entries."""
    log = go(walk(), V1)
    f = frame(log)
    by_open = {int(o): k for k, o in enumerate(f["open_ms"])}
    ts = walk()[0]
    ignored = [k for k in range(br.WARM_UP_BARS, len(f)) if f["signal"][k] != "" and f["request"][k] == ""]
    assert ignored, "this walk has signals that arrive while a position is open"
    ticks_of_exits = {e[0]: e for e in log.events if e[2] == "EXIT"}
    same_tick = [e for i, e in ticks_of_exits.items() if i > 0 and ts[i - 1] // H1 != ts[i] // H1
                 and f["signal"][by_open[int(ts[i] // H1 * H1) - H1]] != ""]
    assert same_tick and all(e[7] in ("SL", "TP") for e in same_tick), "a level closes the position on the tick that closes the signal bar"
    for e in same_tick:
        assert [x for x in log.events if x[0] == e[0]] == [e], "no entry and no skip on that tick"
    for k in ignored:
        nxt = int(f["open_ms"][k]) + H1
        assert not [x for x in log.events if x[2] in ("ENTRY", "SKIP") and ts[x[0]] // H1 * H1 == nxt]
    for s in (11, 2, 5):
        ev = go(walk(seed=s)).events
        assert not [(a, b) for a, b in itertools.pairwise(ev) if a[0] == b[0] and a[2] == "EXIT" and b[2] in ("ENTRY", "SKIP")]


def test_open_position_is_closed_on_the_last_tick() -> None:
    ticks = walk(seed=4)
    log = go(ticks)
    last = log.events[-1]
    assert last[2] == "EXIT" and last[7] == "END_OF_TEST" and last[0] == len(ticks[0]) - 1
    assert last[4] == (ticks[1][-1] if last[3] == "L" else ticks[2][-1])


def test_warm_up_data_and_gaps_block_entries_but_not_bars() -> None:
    ticks = walk()
    free, cut = go(ticks), len(ticks[0]) // 2
    held = go(ticks, trade_from=cut)
    keep = [c for c in br.BAR_COLUMNS if c != "request"]  # the request depends on the position, the rest does not
    assert frame(free)[keep].equals(frame(held)[keep]), "warm-up data must build exactly the same bars, indicators and boxes"
    assert all(e[0] >= cut for e in held.events if e[2] == "ENTRY")
    assert any(e[7] == "WARMUP_DATA" for e in held.events)
    assert {e[7] for e in held.events if e[0] < cut} == {"WARMUP_DATA"}
    seen: list[tuple[int, int]] = []

    def always(a: int, b: int) -> bool:
        seen.append((a, b))
        return True

    gapped = go(ticks, in_gap=always)
    assert not [e for e in gapped.events if e[2] != "SKIP"]
    assert {e[7] for e in gapped.events} == {"SKIPPED_BLOCKED:gap"} and gapped.events
    ts = ticks[0]
    assert all(ts[e[0] - 1] == a and ts[e[0]] == b for e, (a, b) in zip(gapped.events, seen, strict=True)), "in_gap gets (previous ts, ts)"


def test_bar_clock_can_differ_from_the_log_clock() -> None:
    ts, bid, ask = walk(bars=1500, seed=5)
    shifted = ts + 7 * H1  # the same grid moved by whole hours: the same bars, other stamps
    a = br.run(ts, ts, bid, ask, H1, SPEC, V1)
    b = br.run(shifted, ts, bid, ask, H1, SPEC, V1)
    assert [x[1:] for x in a.bars] == [x[1:] for x in b.bars] and a.events == b.events


def test_too_small_and_unaffordable_sizes_are_skipped_with_a_reason() -> None:
    ticks = walk()
    poor = go(ticks, spec=br.Spec(digits=5, contract_size=100_000.0, start_balance=5.0))
    assert {e[7] for e in poor.events} == {"SKIPPED_SIZE"}
    assert all(e[6] == 0 for e in poor.events)
    tight = go(ticks, spec=br.Spec(digits=5, contract_size=100_000.0, leverage=0.5))
    assert "SKIPPED_MARGIN" in {e[7] for e in tight.events}
    capped = go(ticks, spec=br.Spec(digits=5, contract_size=100_000.0, lot_max=0.05))
    assert max(e[6] for e in capped.events if e[2] == "ENTRY") == 5


def test_entry_on_the_last_tick_is_skipped() -> None:
    ticks = walk()
    i = first_entry(go(ticks))[0]
    cut = tuple(x[:i + 1] for x in ticks)
    ev = go(cut).events  # type: ignore[arg-type]
    assert ev[-1][0] == i and ev[-1][2] == "SKIP" and ev[-1][6:8] == (0, "LAST_TICK")
    assert not [e for e in ev if e[2] == "ENTRY" and e[0] == i]


def tweak(ticks: Ticks, i: int, bid: int | None = None, ask: int | None = None) -> Ticks:
    ts, b, a = ticks[0], ticks[1].copy(), ticks[2].copy()
    if bid is not None:
        b[i] = bid
    if ask is not None:
        a[i] = ask
    return ts, b, a


def test_an_entry_beyond_the_stop_or_with_the_target_already_reached_is_skipped() -> None:
    ticks = walk()
    e = first_entry(go(ticks))
    i, side, stop = e[0], e[3], e[5]
    worse = tweak(ticks, i, ask=stop) if side == "L" else tweak(ticks, i, bid=stop)  # fill at or beyond the SL
    crossed = tweak(ticks, i, bid=e[4] + 1_000_000) if side == "L" else tweak(ticks, i, ask=e[4] - 1_000_000)  # other side already at the TP
    for t in (worse, crossed):
        ev = [x for x in go(t).events if x[0] == i]
        assert [x[2:4] + x[7:8] for x in ev] == [("SKIP", side, "SKIPPED_BEYOND_LEVEL")], ev
    assert ev[0][8] != 0, "the TP level is still reported when R is positive"
    ev = [x for x in go(worse).events if x[0] == i]
    assert ev[0][8] == 0, "no TP level when R is not positive"


def test_take_profit_fills_at_its_level_and_stop_at_the_tick_price_when_the_quote_jumps() -> None:
    ticks = walk()
    e = first_entry(go(ticks))
    i, side, stop, tp = e[0], e[3], e[5], e[8]
    jump = 500
    for target, reason in ((tp, "TP"), (stop, "SL")):
        beyond = target + jump if (side == "L") == (reason == "TP") else target - jump
        t = tweak(ticks, i + 1, bid=beyond, ask=beyond + 8) if side == "L" else tweak(ticks, i + 1, ask=beyond, bid=beyond - 8)
        x = next(v for v in go(t).events if v[2] == "EXIT")
        assert x[0] == i + 1 and x[7] == reason
        tick_price = beyond
        if reason == "TP":
            assert x[4] == tp and x[4] != tick_price, "SS-38: the level, not the better tick price"
        else:
            assert x[4] == tick_price and x[4] != stop, "a stop fills at the tick that triggers it"


def test_stop_and_target_fire_on_the_touching_tick_not_before() -> None:
    ticks = walk()
    e = first_entry(go(ticks))
    i, side, stop, tp = e[0], e[3], e[5], e[8]
    for level, kind in ((tp, "TP"), (stop, "SL")):
        toward_entry = -1 if (side == "L") == (kind == "TP") else 1
        for px, fires in ((level, True), (level + toward_entry, False)):  # exactly on the level / one point short of it
            t = tweak(ticks, i + 1, bid=px, ask=px + 8) if side == "L" else tweak(ticks, i + 1, ask=px, bid=px - 8)
            first_exit = next((v for v in go(t).events if v[2] == "EXIT"), None)
            if fires:
                assert first_exit is not None and first_exit[0] == i + 1 and first_exit[7] == kind
            else:
                assert first_exit is None or first_exit[0] > i + 1


def test_round_half_up_and_symmetric_target_rounding() -> None:
    assert [br.round_half_up(x) for x in (0.49, 0.5, 1.5, 2.4999, 2.5)] == [0, 1, 2, 2, 3]
    for seed in (11, 2, 5):
        for entry, _ in trades(go(walk(seed=seed), V1)):
            risk = abs(entry[4] - entry[5])
            assert abs(entry[8] - entry[4]) == math.floor(0.5 * risk + 0.5)


# --- costs in the private ledger (SS-50) ------------------------------------------------------------------------------


def jitter(t: Ticks, seed: int) -> Ticks:
    """The same bids, but the spread changes from tick to tick (8..16 points): a cost that uses the wrong tick shows up."""
    rng = np.random.default_rng(seed + 1000)
    return t[0], t[1], t[1] + 8 + rng.integers(0, 9, len(t[0]))


def to_gold(t: Ticks) -> Ticks:
    """3-digit prices around 1 500.000 and a spread fifteen times as wide (120..240 points)."""
    ts, bid, ask = t
    low = 1_500_000 + (bid - 110_000) * 15
    return ts, low, low + (ask - bid) * 15


FX_A = cm.scenario("SS06A", "SWAPCUR", "EURUSD")
COST_CASES = [
    pytest.param(FX_A, SPEC, False, id="fx-ss06a-swapcur"),
    pytest.param(cm.scenario("SS06B", "SWAP2X", "GBPUSD"), SPEC, False, id="fx-ss06b-swap2x"),
    pytest.param(cm.scenario("SS06A", "SWAP2X", "XAUUSD"), GOLD, True, id="gold-ss06a-swap2x"),
]
# (seed, variant). A walk is 3000 hourly bars = 125 days, so its range holds 18 Wednesday rollovers. A weight of 3 needs a
# TRADE open across one: the scan of seeds 1, 2, 5, 6, 11 and 18 showed that on seed 2 (TP2) several trades are, on seed 11
# (TP3) none is (that walk ends with END_OF_TEST). ``test_a_trade_open_across_a_wednesday_rollover_has_weight_three`` asserts
# it, so a changed walk cannot silently lose the case.
COST_WALKS = [pytest.param(2, V2, id="seed2-tp2"), pytest.param(11, V3, id="seed11-tp3")]


def cost_setup(sc: cm.Scenario, gold: bool, seed: int) -> tuple[Ticks, cm.Costs]:
    """Ticks as the replay is fed under a scenario (spread stress applied BEFORE the replay) and its cost functions."""
    t = jitter(walk(bars=3000, seed=seed), seed)
    ts, bid, ask = to_gold(t) if gold else t
    bid, ask = cm.stress_ticks(bid, ask, sc.spread_mult)
    return (ts, bid, ask), cm.Costs(sc, *cm.rollovers(int(ts[0]), int(ts[-1])))


def audit_costs(log: br.Log, t: Ticks, spec: br.Spec, sc: cm.Scenario, rolls: tuple[list[int], list[int]]) -> int:
    """Recompute every cost row and every position size from the logged raw events; independent of ``costs.py``.

    The balance lives only inside this function (it is never printed or asserted). Returns the number of trades whose
    size differs from the size a cost-free ledger would have given.
    """
    ts, bid, ask = t
    sv = spec.contract_size * spec.lot_step / 10**spec.digits
    pairs = trades(log)
    assert len(log.costs) == len(pairs)
    balance = free = spec.start_balance  # ``free``: what a cost-free ledger would hold
    max_steps = round(spec.lot_max / spec.lot_step)
    differs = 0
    for (entry, exit_), row in zip(pairs, log.costs, strict=True):
        i, _, _, side, price, stop, steps, _, _ = entry
        j, _, _, _, xprice, _, _, _, _ = exit_
        sign = 1 if side == "L" else -1
        assert price == (ask[i] if side == "L" else bid[i]), "the logged entry price stays the RAW fill"
        want = min(math.floor(spec.risk * balance / (abs(price - stop) * sv) + 1e-9), max_steps)
        assert steps == want, "size = 1% of the balance recomputed WITH costs, over the raw stop distance"
        differs += steps != min(math.floor(spec.risk * free / (abs(price - stop) * sv) + 1e-9), max_steps)
        entry_slip = sc.slip_points + math.floor(sc.slip_spread_mult * (int(ask[i]) - int(bid[i])) + 0.5)
        exit_slip = sc.slip_points + math.floor(sc.slip_spread_mult * (int(ask[j]) - int(bid[j])) + 0.5)
        entry_booked = price + sign * entry_slip  # a long buys higher, a short sells lower
        exit_booked = xprice - sign * exit_slip  # a long sells lower, a short buys higher
        weight = sum(w for r, w in zip(*rolls, strict=True) if int(ts[i]) < r <= int(ts[j]))
        swap = (sc.swap_long if sign > 0 else sc.swap_short) * weight * steps * sv
        commission = sc.commission_per_lot * steps * spec.lot_step
        assert row[:4] == (j, entry_slip, exit_slip, weight), (row, entry_slip, exit_slip, weight)
        assert math.isclose(row[4], swap, rel_tol=1e-12, abs_tol=1e-12)
        assert math.isclose(row[5], commission, rel_tol=1e-12, abs_tol=1e-12)
        balance += sign * (exit_booked - entry_booked) * steps * sv + swap - commission
        free += sign * (xprice - price) * steps * sv
    return differs


def test_zero_costs_change_nothing_and_leave_all_zero_cost_rows() -> None:
    for seed, variant in ((11, V1), (2, V2), (5, V3)):
        t = walk(seed=seed)
        plain, zero = go(t, variant), go(t, variant, costs=cm.ZERO)
        base = go(t, variant, costs=cm.Costs(cm.scenario("BASE", "SWAP0", "EURUSD")))
        assert plain.events == zero.events == base.events
        assert plain.bars == zero.bars == base.bars
        exits = [e for e in plain.events if e[2] == "EXIT"]
        assert exits
        assert plain.costs == zero.costs == base.costs == [(e[0], 0, 0, 0, 0.0, 0.0) for e in exits]


@pytest.mark.parametrize(("seed", "variant"), COST_WALKS)
@pytest.mark.parametrize(("sc", "spec", "gold"), COST_CASES)
def test_cost_rows_and_sizes_match_an_independent_recomputation(sc: cm.Scenario, spec: br.Spec, gold: bool, seed: int,
                                                                variant: br.Variant) -> None:
    ticks, costs = cost_setup(sc, gold, seed)
    log = go(ticks, variant, spec=spec, costs=costs)
    audit_costs(log, ticks, spec, sc, (costs.roll_ms, costs.roll_w))
    assert len(log.costs) >= 6
    assert any(r[1] > 0 and r[2] > 0 for r in log.costs), "slippage is booked on both executions"
    assert any(r[4] != 0.0 for r in log.costs), "swap is booked"
    assert any(r[5] > 0 for r in log.costs) == (sc.commission_per_lot > 0), "commission only in SS06B"
    assert {e[7] for e in log.events if e[2] == "EXIT"} >= {"SL", "TP"} or seed == 11


def test_a_trade_open_across_a_wednesday_rollover_has_weight_three_and_costs_move_sizes() -> None:
    ticks, costs = cost_setup(FX_A, False, 2)
    log = go(ticks, V2, costs=costs)
    assert set(costs.roll_w) == {1, 3}, "the walk's range holds ordinary and Wednesday rollovers"
    opens = [int(ticks[0][e[0]]) for e in log.events if e[2] == "ENTRY"]
    closes = [int(ticks[0][e[0]]) for e in log.events if e[2] == "EXIT"]
    straddled = [sum(w for r, w in zip(costs.roll_ms, costs.roll_w, strict=True) if o < r <= c) for o, c in zip(opens, closes, strict=True)]
    assert 3 in straddled, "the scan behind COST_WALKS: some trade is open across a Wednesday rollover"
    assert straddled == [r[3] for r in log.costs]
    assert audit_costs(log, ticks, SPEC, FX_A, (costs.roll_ms, costs.roll_w)) >= 1, (
        "the costs must move at least one position size, otherwise the size check proves nothing")


def test_the_audit_itself_rejects_a_wrong_cost_model() -> None:
    """Negative test of the independent recomputation: a log made with one scenario fails the audit of another."""
    ticks, costs = cost_setup(FX_A, False, 2)
    log = go(ticks, V2, costs=costs)
    audit_costs(log, ticks, SPEC, FX_A, (costs.roll_ms, costs.roll_w))
    for wrong in (cm.scenario("SS06B", "SWAPCUR", "EURUSD"), cm.scenario("SS06A", "SWAP2X", "EURUSD"), cm.scenario("BASE", "SWAPCUR", "EURUSD")):
        with pytest.raises(AssertionError):
            audit_costs(log, ticks, SPEC, wrong, (costs.roll_ms, costs.roll_w))


# --- SS-49: a stop that is already in the market when the entry would be sent --------------------------------------------


def first_entry_of(log: br.Log, side: str) -> br.EventRow:
    return next(e for e in log.events if e[2] == "ENTRY" and e[3] == side)


def stop_reached_and_one_point_farther(ticks: Ticks, e: br.EventRow) -> tuple[Ticks, Ticks]:
    """The entry tick of ``e`` with the exit side of the quote exactly ON the stop / one point on the safe side of it.

    Only the bid (long) or the ask (short) is moved, so the fill price and R of the request do not change.
    """
    i, side, stop = e[0], e[3], e[5]
    if side == "L":
        return tweak(ticks, i, bid=stop), tweak(ticks, i, bid=stop + 1)
    return tweak(ticks, i, ask=stop), tweak(ticks, i, ask=stop - 1)


@pytest.mark.parametrize("side", ["L", "S"])
def test_a_stop_reached_on_the_entry_tick_is_skipped_and_one_point_farther_it_still_enters(side: str) -> None:
    ticks = walk(bars=3000, seed=11)
    e = first_entry_of(go(ticks), side)
    i, stop = e[0], e[5]
    reached, farther = stop_reached_and_one_point_farther(ticks, e)
    for t in (reached, farther):  # the SS-34 test (fill against the stop) is satisfied in both: only SS-49 can tell them apart
        fill = int(t[2][i]) if side == "L" else int(t[1][i])
        assert (fill > stop) if side == "L" else (fill < stop)
    assert (int(reached[1][i]) <= stop) if side == "L" else (int(reached[2][i]) >= stop)
    assert (int(farther[1][i]) > stop) if side == "L" else (int(farther[2][i]) < stop)
    skipped = [x for x in go(reached).events if x[0] == i]
    assert skipped == [(i, int(ticks[0][i]), "SKIP", side, e[4], stop, 0, "SKIPPED_BEYOND_LEVEL", e[8])]
    assert [x for x in go(farther).events if x[0] == i] == [e]
    assert [x for x in go(reached).events if x[0] < i] == [x for x in go(farther).events if x[0] < i]


# --- data policy (SS-35, 7.6): ``blocked`` refuses a new entry and nothing else -----------------------------------------

POLICY_WALKS = [{"bars": 3000, "seed": 1}, {"bars": 3000, "seed": 11}]
VARIANT_SET = [pytest.param(V1, id="tp1"), pytest.param(V2, id="tp2"), pytest.param(V3, id="tp3")]


def blocked_at(n: int, ticks: dict[int, int]) -> np.ndarray:
    """A uint8 policy array of length ``n``, all zero except ``{tick index: code}``."""
    out = np.zeros(n, dtype=np.uint8)
    for k, code in ticks.items():
        out[k] = code
    return out


def blocked_except(n: int, allowed: set[int]) -> np.ndarray:
    """Every tick flagged (code 1) except the ``allowed`` ones."""
    out = np.full(n, 1, dtype=np.uint8)
    out[sorted(allowed)] = 0
    return out


def attempt_ticks(log: br.Log) -> set[int]:
    """Ticks on which the log shows an entry decision (ENTRY or SKIP)."""
    return {e[0] for e in log.events if e[2] in ("ENTRY", "SKIP")}


@pytest.mark.parametrize("variant", VARIANT_SET)
@pytest.mark.parametrize("kw", POLICY_WALKS)
def test_policy_p0_none_and_all_zero_equal_a_run_without_the_parameter(kw: dict[str, int], variant: br.Variant) -> None:
    ticks = walk(**kw)
    plain = go(ticks, variant)
    for blocked in (None, np.zeros(len(ticks[0]), dtype=np.uint8)):
        got = go(ticks, variant, blocked=blocked)
        assert got.events == plain.events and repr(got.bars) == repr(plain.bars) and got.costs == plain.costs
    assert any(e[2] == "ENTRY" for e in plain.events)


@pytest.mark.parametrize("side", ["L", "S"])
def test_policy_refused_entry_tick_is_a_skip_and_the_signal_is_dropped(side: str) -> None:
    ticks = walk(bars=3000, seed=11)
    n = len(ticks[0])
    base = go(ticks)
    e = first_entry_of(base, side)
    i = e[0]
    assert [x for x in go(ticks, blocked=blocked_at(n, {i: 0})).events if x[0] == i] == [e], "code 0 enters"
    next_bar = (int(ticks[0][i]) // H1 + 1) * H1
    for code in (1, 2, 3):
        log = go(ticks, blocked=blocked_at(n, {i: code}))
        assert [x for x in log.events if x[0] == i] == [(i, int(ticks[0][i]), "SKIP", side, e[4], e[5], 0, f"SKIPPED_BLOCKED:P{code}", e[8])]
        assert [x for x in log.events if x[0] < i] == [x for x in base.events if x[0] < i]
        assert not [x for x in log.events if i < x[0] and int(ticks[0][x[0]]) < next_bar], "nothing is carried to a later tick"


def test_policy_does_not_depend_on_the_take_profit_variant() -> None:
    """A tick where the target of TP1 is already reached but that of TP3 is not: the policy reason wins for all three."""
    ticks = walk(bars=3000, seed=11)
    n = len(ticks[0])
    e = first_entry(go(ticks, V1))
    i, side, fill, stop = e[0], e[3], e[4], e[5]
    assert all(first_entry(go(ticks, v))[0] == i for v in (V2, V3)), "the first request does not depend on the variant"
    reach1 = math.floor(0.5 * abs(fill - stop) + 0.5)
    t = tweak(ticks, i, bid=fill + reach1) if side == "L" else tweak(ticks, i, ask=fill - reach1)  # TP1 reached by the other side
    assert [x[7] for x in go(t, V1).events if x[0] == i] == ["SKIPPED_BEYOND_LEVEL"]
    assert [x[2] for x in go(t, V3).events if x[0] == i] == ["ENTRY"], "TP3 is still ahead: without the policy this tick enters"
    for v in (V1, V2, V3):
        for code in (1, 2, 3):
            row = [x for x in go(t, v, blocked=blocked_at(n, {i: code})).events if x[0] == i]
            assert [(x[2], x[3], x[6], x[7]) for x in row] == [("SKIP", side, 0, f"SKIPPED_BLOCKED:P{code}")]


def test_policy_exits_and_strategy_state_are_not_affected_by_flagged_ticks() -> None:
    seen: set[str] = set()
    for kw in POLICY_WALKS:
        for variant in (V1, V2, V3):
            ticks = walk(**kw)
            ts = ticks[0]
            base = go(ticks, variant)
            blocked = blocked_except(len(ts), attempt_ticks(base))  # every tick but the entry decisions is flagged
            log = go(ticks, variant, blocked=blocked)
            assert log.events == base.events and log.costs == base.costs and repr(log.bars) == repr(base.bars)
            exits = [e for e in log.events if e[2] == "EXIT"]
            assert exits and all(blocked[e[0]] == 1 for e in exits)
            seen |= {e[7] for e in exits}
            for e in exits:  # SS-43: a signal that closes while the position is open is ignored, flagged tick or not
                if e[0] > 0 and ts[e[0] - 1] // H1 != ts[e[0]] // H1:
                    assert [x for x in log.events if x[0] == e[0]] == [e]
    assert seen == {"SL", "TP", "END_OF_TEST"}, seen


def test_policy_end_of_test_close_runs_on_a_flagged_last_tick() -> None:
    ticks = walk(bars=3000, seed=11)
    n = len(ticks[0])
    base = go(ticks)
    assert base.events[-1][2] == "EXIT" and base.events[-1][7] == "END_OF_TEST" and base.events[-1][0] == n - 1
    assert go(ticks, blocked=blocked_at(n, {n - 1: 3})).events == base.events


def test_policy_reason_order_is_warm_up_then_last_tick_then_gap_then_policy() -> None:
    ticks = walk(bars=3000, seed=11)
    ts, n = ticks[0], len(ticks[0])
    i = first_entry(go(ticks))[0]
    one = blocked_at(n, {i: 1})
    assert [x[7] for x in go(ticks, blocked=one, trade_from=i + 1).events if x[0] == i] == ["WARMUP_DATA"]
    cut = tuple(x[:i + 1] for x in ticks)
    last = go(cut, blocked=one[:i + 1]).events[-1]  # type: ignore[arg-type]
    assert (last[0], last[2], last[6], last[7]) == (i, "SKIP", 0, "LAST_TICK")
    assert [x[7] for x in go(ticks, blocked=one, in_gap=lambda a, b: b == ts[i]).events if x[0] == i] == ["SKIPPED_BLOCKED:gap"]
    assert [x[7] for x in go(ticks, blocked=one).events if x[0] == i] == ["SKIPPED_BLOCKED:P1"]
    gapped = go(ticks, blocked=np.ones(n, dtype=np.uint8), in_gap=lambda a, b: True)
    assert gapped.events and {e[7] for e in gapped.events} == {"SKIPPED_BLOCKED:gap"}
    refused = go(ticks, blocked=np.ones(n, dtype=np.uint8))
    assert {e[7] for e in refused.events} <= {"SKIPPED_BLOCKED:P1", "LAST_TICK"} and "SKIPPED_BLOCKED:P1" in {e[7] for e in refused.events}
    assert not [e for e in refused.events if e[2] in ("ENTRY", "EXIT")], "everything refused: no position ever opens"


def test_policy_is_read_before_the_stop_in_market_and_size_checks() -> None:
    ticks = walk(bars=3000, seed=11)
    n = len(ticks[0])
    e = first_entry_of(go(ticks), "L")
    i = e[0]
    reached, _ = stop_reached_and_one_point_farther(ticks, e)  # the stop is already in the market on this tick (SS-49)
    assert [x[7] for x in go(reached).events if x[0] == i] == ["SKIPPED_BEYOND_LEVEL"]
    assert [x[7] for x in go(reached, blocked=blocked_at(n, {i: 2})).events if x[0] == i] == ["SKIPPED_BLOCKED:P2"]
    poor = br.Spec(digits=5, contract_size=100_000.0, start_balance=5.0)
    j = go(ticks, spec=poor).events[0][0]
    assert [x[7] for x in go(ticks, spec=poor).events if x[0] == j] == ["SKIPPED_SIZE"]
    assert [x[7] for x in go(ticks, spec=poor, blocked=blocked_at(n, {j: 3})).events if x[0] == j] == ["SKIPPED_BLOCKED:P3"]


@pytest.mark.parametrize("seed", [2, 5, 11])
def test_policy_random_blocked_array_refuses_only_entry_decisions(seed: int) -> None:
    ticks = walk(bars=3000, seed=seed)
    rng = np.random.default_rng(100 + seed)
    blocked = (rng.random(len(ticks[0])) < 0.5).astype(np.uint8) * rng.integers(1, 4, len(ticks[0])).astype(np.uint8)
    log = go(ticks, blocked=blocked)
    refused = [e for e in log.events if e[7].startswith("SKIPPED_BLOCKED:P")]
    entries = [e for e in log.events if e[2] == "ENTRY"]
    assert len(refused) >= 3 and len(entries) >= 3, (len(refused), len(entries))
    assert all(e[7] == f"SKIPPED_BLOCKED:P{blocked[e[0]]}" for e in refused)
    assert all(blocked[e[0]] == 0 for e in entries), "no entry on a flagged tick"
    keep = [c for c in br.BAR_COLUMNS if c != "request"]
    assert frame(log)[keep].equals(frame(go(ticks))[keep]), "bars, indicators, boxes and signals ignore the policy"
    assert trades(log), "every ENTRY still has its EXIT"
