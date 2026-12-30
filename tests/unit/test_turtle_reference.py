"""The Turtle 20/10 parity reference: indicator values against an independent computation, and rule invariants."""

import itertools
import math
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest

from vektorix.backtest import costs as cm
from vektorix.backtest import turtle_reference as tr

H1 = 3_600_000
SPEC = tr.Spec(digits=5, contract_size=100_000.0)
GOLD_LIKE = tr.Spec(digits=3, contract_size=100.0)


def walk(bars: int = 600, per_bar: int = 40, seed: int = 11, drift: float = 0.0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """``bars`` one-hour bars of ``per_bar`` ticks each; spread 8 points."""
    rng = np.random.default_rng(seed)
    n = bars * per_bar
    ts = 1_500_000_000_000 // H1 * H1 + np.arange(n, dtype=np.int64) * (H1 // per_bar)
    bid = 110_000 + np.cumsum(rng.integers(-9, 10, n) + drift).astype(np.int64)
    return ts, bid, bid + 8


def stop_through_a_signal(per_bar: int = 4, bars: int = 140, gap_bar: int = 120) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    """A steady rise: every bar after the warm-up closes above the channel, so a long opens and every later bar carries an
    ``L`` signal that is formed while that long is open. The first tick of bar ``gap_bar`` gaps far below the stop.
    Returns the ticks and the index of that tick."""
    n = bars * per_bar
    ts = 1_500_000_000_000 // H1 * H1 + np.arange(n, dtype=np.int64) * (H1 // per_bar)
    bid = 110_000 + np.arange(n, dtype=np.int64) * 3
    first = gap_bar * per_bar
    bid[first:] = bid[first - 1] - 5_000 - np.arange(n - first, dtype=np.int64) * 3  # keeps falling
    return ts, bid, bid + 8, first


def frame(log: tr.Log) -> pd.DataFrame:
    return pd.DataFrame(log.bars, columns=["open_ms", "o", "h", "l", "c", "dhe", "dle", "dhx", "dlx", "atr", "sig"])


def test_indicators_match_an_independent_pandas_computation() -> None:
    ts, bid, ask = walk()
    f = frame(tr.run(ts, ts, bid, ask, H1, SPEC))
    assert len(f) == 599, "the last, still open bar must not be logged"
    ticks = pd.DataFrame({"bar": ts // H1 * H1, "p": bid})
    ref = ticks.groupby("bar")["p"].agg(["first", "max", "min", "last"]).iloc[:-1].reset_index()
    assert (f[["open_ms", "o", "h", "l", "c"]].to_numpy() == ref.to_numpy()).all()
    for col, src, length, fn in (("dhe", "max", 20, "max"), ("dle", "min", 20, "min"), ("dhx", "max", 10, "max"), ("dlx", "min", 10, "min")):
        want = getattr(ref[src].rolling(length), fn)().shift(1)  # the current bar is excluded
        have = f[col].where(f.index >= 20)
        assert (have.iloc[20:].to_numpy() == want.iloc[20:].to_numpy()).all(), col
    prev_close = ref["last"].shift(1)
    true_range = pd.concat([ref["max"] - ref["min"], (ref["max"] - prev_close).abs(), (ref["min"] - prev_close).abs()], axis=1).max(axis=1)
    atr = [math.nan] * len(ref)
    atr[20] = float(true_range.iloc[1:21].mean())  # TR exists from the second bar; the first ATR needs 20 of them
    for k in range(21, len(ref)):
        atr[k] = (atr[k - 1] * 19 + float(true_range.iloc[k])) / 20
    assert f["atr"].iloc[:20].isna().all()
    assert np.allclose(f["atr"].iloc[20:].to_numpy(), np.array(atr[20:]), rtol=0, atol=1e-9)


def test_no_order_before_the_hundred_bar_warm_up() -> None:
    ts, bid, ask = walk()
    log = tr.run(ts, ts, bid, ask, H1, SPEC)
    f = frame(log)
    assert (f["sig"].iloc[:100] == "").all(), "bars 1..100 may not carry a signal"
    assert log.events, "the walk must trade for this test to mean anything"
    first_allowed = int(f["open_ms"].iloc[100]) + H1  # first tick after bar number 101 closed
    assert min(e[1] for e in log.events) >= first_allowed


def test_every_entry_has_one_exit_and_follows_the_rules() -> None:
    ts, bid, ask = walk(bars=1500, seed=5)
    log = tr.run(ts, ts, bid, ask, H1, SPEC)
    trades = [e for e in log.events if e[2] in ("ENTRY", "EXIT")]
    assert len(trades) >= 20
    assert [e[2] for e in trades] == ["ENTRY", "EXIT"] * (len(trades) // 2), "entries and exits must alternate"
    signals = dict(zip((b[0] for b in log.bars), (b[10] for b in log.bars), strict=True))
    balance = SPEC.start_balance
    for entry, exit_ in zip(trades[::2], trades[1::2], strict=True):
        i, t, _, side, price, stop, steps, _ = entry
        assert t % H1 == 0 or ts[i] // H1 != ts[i - 1] // H1, "entries only on the first tick of a bar"
        assert side in signals[ts[i] // H1 * H1 - H1], "the bar that just closed must carry this signal"
        assert price == (ask[i] if side == "L" else bid[i])
        distance = abs(price - stop)
        assert steps == math.floor(SPEC.risk * balance / (distance * 0.01) + 1e-9), "1% of the realised balance over the stop distance"
        j, _, _, xside, xprice, xstop, xsteps, reason = exit_
        assert (xside, xstop, xsteps) == (side, stop, steps) and j > i
        assert xprice == (bid[j] if side == "L" else ask[j])
        assert reason in ("SL", "CHANNEL", "END_OF_TEST")
        if reason == "SL":
            assert xprice <= stop if side == "L" else xprice >= stop
            between = bid[i + 1:j] if side == "L" else ask[i + 1:j]
            assert (between > stop).all() if side == "L" else (between < stop).all(), "the stop must fire on the FIRST tick that reaches it"
        balance += (1 if side == "L" else -1) * (xprice - price) * steps * 0.01


def test_reversal_exits_before_it_enters_on_the_same_tick() -> None:
    ts, bid, ask = walk(bars=3000, seed=2)
    ev = tr.run(ts, ts, bid, ask, H1, SPEC).events
    same = [(a, b) for a, b in itertools.pairwise(ev) if a[0] == b[0]]
    assert same, "this walk must contain at least one same-tick pair"
    for a, b in same:
        assert (a[2], b[2]) in (("EXIT", "ENTRY"), ("EXIT", "SKIP")), (a, b)


def test_open_position_is_closed_on_the_last_tick() -> None:
    ts, bid, ask = walk(bars=400, seed=3, drift=0.6)  # steady rise: a long is open at the end
    ev = tr.run(ts, ts, bid, ask, H1, SPEC).events
    assert ev[-1][2] == "EXIT" and ev[-1][7] == "END_OF_TEST" and ev[-1][0] == len(ts) - 1
    assert ev[-1][4] == bid[-1]


def test_warm_up_data_and_gaps_block_entries_but_not_bars() -> None:
    ts, bid, ask = walk(bars=1500, seed=5)
    free = tr.run(ts, ts, bid, ask, H1, SPEC)
    cut = len(ts) // 2
    held = tr.run(ts, ts, bid, ask, H1, SPEC, trade_from=cut)
    entry_only = lambda s: "+".join(x for x in s.split("+") if x in ("L", "S"))  # noqa: E731 - exit signals depend on the position
    assert [(*x[:10], entry_only(x[10])) for x in free.bars] == [(*x[:10], entry_only(x[10])) for x in held.bars],         "warm-up data must build exactly the same bars, indicators and entry signals"
    assert all(e[0] >= cut for e in held.events if e[2] == "ENTRY")
    assert any(e[7] == "WARMUP_DATA" for e in held.events)
    gapped = tr.run(ts, ts, bid, ask, H1, SPEC, in_gap=lambda a, b: True)
    assert not [e for e in gapped.events if e[2] == "ENTRY"]
    assert {e[7] for e in gapped.events} == {"SKIPPED_BLOCKED:gap"}


def test_bar_clock_can_differ_from_the_log_clock() -> None:
    ts, bid, ask = walk()
    shifted = ts + 7 * H1  # the same grid moved by whole hours: the same bars, other stamps
    a, b = tr.run(ts, ts, bid, ask, H1, SPEC), tr.run(shifted, ts, bid, ask, H1, SPEC)
    assert [x[1:] for x in a.bars] == [x[1:] for x in b.bars]
    assert a.events == b.events, "events are logged on the UTC clock"


def test_too_small_and_unaffordable_sizes_are_skipped_with_a_reason() -> None:
    ts, bid, ask = walk(bars=800, seed=5)
    poor = tr.run(ts, ts, bid, ask, H1, tr.Spec(digits=5, contract_size=100_000.0, start_balance=5.0))
    assert {e[7] for e in poor.events} == {"SKIPPED_SIZE"}
    tight = tr.run(ts, ts, bid, ask, H1, tr.Spec(digits=5, contract_size=100_000.0, leverage=0.5))
    assert "SKIPPED_MARGIN" in {e[7] for e in tight.events}


def test_round_half_up() -> None:
    assert [tr.round_half_up(x) for x in (0.49, 0.5, 1.5, 2.4999, 2.5)] == [0, 1, 2, 2, 3]


def test_ss43_a_signal_formed_with_a_position_open_is_ignored_even_if_the_stop_closes_it() -> None:
    ts, bid, ask, k = stop_through_a_signal()
    log = tr.run(ts, ts, bid, ask, H1, SPEC)
    signal_of = {b[0]: b[10] for b in log.bars}
    assert signal_of[int(ts[k]) // H1 * H1 - H1] == "L", "the bar before the gap carries an entry signal and no channel exit"
    assert [(e[2], e[7]) for e in log.events if e[0] == k] == [("EXIT", "SL")], "the stop closes the long and nothing else happens on that tick"
    assert not [e for e in log.events if e[0] == k and e[2] in ("ENTRY", "SKIP")], "no entry and no SKIP row for the ignored signal"


def test_ss43_a_steady_rise_opens_exactly_one_long() -> None:
    ts, bid, ask, _ = stop_through_a_signal()
    log = tr.run(ts, ts, bid, ask, H1, SPEC)
    entries = [e for e in log.events if e[2] == "ENTRY"]
    assert len(entries) == 1, "the rise opens exactly one long: later signals formed with it open are ignored"


def test_ss43_reversal_still_enters_even_when_the_stop_fires_first_on_that_tick() -> None:
    reversals = stop_first = 0
    for seed in (2, 182, 202):
        ts, bid, ask = walk(bars=3000 if seed == 2 else 1500, seed=seed)
        log = tr.run(ts, ts, bid, ask, H1, SPEC)
        signal_of = {b[0]: b[10] for b in log.bars}
        for a, b in itertools.pairwise(log.events):
            if a[0] == b[0] and a[2] == "EXIT" and b[2] == "ENTRY":
                assert "X" in signal_of[int(ts[a[0]]) // H1 * H1 - H1], "an entry after an exit on one tick needs the bar's own exit signal"
                reversals += 1
                stop_first += a[7] == "SL"
    assert reversals and stop_first, "both a channel reversal and a stop-first reversal must be present"


# --- SS-50: costs in the private ledger ------------------------------------------------------------------------------

COST_WALKS = [{"bars": 1500, "seed": 5}, {"bars": 3000, "seed": 2}]
# id -> (cost, swap, symbol), spec, gold-like prices.  SS06A/SWAPCUR is the FX stress (10 points of slippage per
# execution, 1.5 x spread, only the long pays swap); SS06B/SWAP2X on GBPUSD adds the commission and charges both
# sides; the gold-like case slips half a spread per execution and pays twice the nominal swap.
COST_CASES: dict[str, tuple[tuple[str, str, str], tr.Spec, bool]] = {
    "fx-stress": (("SS06A", "SWAPCUR", "EURUSD"), SPEC, False),
    "ss06b-two-sided-swap": (("SS06B", "SWAP2X", "GBPUSD"), SPEC, False),
    "gold-like": (("SS06A", "SWAP2X", "XAUUSD"), GOLD_LIKE, True),
}


def cost_case(case: str, kw: dict[str, Any]) -> tuple[np.ndarray, np.ndarray, np.ndarray, tr.Spec, cm.Scenario, cm.Costs]:
    """Ticks of ``walk(**kw)`` with a spread that varies tick by tick, widened by the scenario's stress factor, and the
    ``Costs`` object (rollovers over the walk's own time range)."""
    (cost, swap, symbol), spec, gold = COST_CASES[case]
    scn = cm.scenario(cost, swap, symbol)
    ts, bid, _ = walk(**kw)
    idx = np.arange(len(ts), dtype=np.int64)
    if gold:
        bid = 1_200_000 + (bid - 110_000) * 15
        ask = bid + 160 + (idx % 9) * 7
    else:
        ask = bid + 8 + idx % 5
    bid, ask = cm.stress_ticks(bid, ask, scn.spread_mult)
    roll_ms, roll_w = cm.rollovers(int(ts[0]), int(ts[-1]))
    return ts, bid, ask, spec, scn, cm.Costs(scn, roll_ms, roll_w)


def brute_force_weight(open_ms: int, close_ms: int) -> int:
    """Swap weight by looking at every New York calendar day (17:00 local, Monday..Friday, Wednesday x3) one by one."""
    ny = ZoneInfo("America/New_York")
    day = datetime.fromtimestamp(open_ms / 1000, UTC).astimezone(ny).date() - timedelta(days=1)
    last = datetime.fromtimestamp(close_ms / 1000, UTC).astimezone(ny).date() + timedelta(days=1)
    weight = 0
    while day <= last:
        if day.weekday() < 5:
            r = round(datetime(day.year, day.month, day.day, 17, tzinfo=ny).timestamp() * 1000)
            if open_ms < r <= close_ms:
                weight += 3 if day.weekday() == 2 else 1
        day += timedelta(days=1)
    return weight


def check_cost_rows(log: tr.Log, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, spec: tr.Spec, scn: cm.Scenario) -> list[int]:
    """Recompute every ``log.costs`` row, and every entry size, from the logged events alone. Returns the weights."""
    step_value = spec.contract_size * spec.lot_step / 10**spec.digits
    max_steps = round(spec.lot_max / spec.lot_step)
    balance = spec.start_balance  # recomputed only to check the sizes; never asserted on or printed
    rows = iter(log.costs)
    weights: list[int] = []
    opened: tuple[int, int, int, int, int] | None = None  # open ms, booked price, side, steps, entry slip
    for i, t, kind, side, price, stop, steps, _ in log.events:
        if kind not in ("ENTRY", "EXIT"):
            continue
        assert t == ts[i]
        spread = int(ask[i] - bid[i])
        slip = scn.slip_points + math.floor(scn.slip_spread_mult * spread + 0.5)
        sign = 1 if side == "L" else -1
        if kind == "ENTRY":
            distance = abs(price - stop)
            assert steps == min(math.floor(spec.risk * balance / (distance * step_value) + 1e-9), max_steps), "size from the cost-adjusted balance"
            opened = (t, price + sign * slip, sign, steps, slip)  # a buy is booked higher, a sell lower
            continue
        assert opened is not None
        open_ms, entry_booked, entry_sign, entry_steps, entry_slip = opened
        assert (sign, steps) == (entry_sign, entry_steps)
        exit_booked = price - sign * slip  # a long exit sells (lower), a short exit buys (higher)
        weight = brute_force_weight(open_ms, t)
        swap = (scn.swap_long if sign > 0 else scn.swap_short) * weight * steps * step_value
        commission = scn.commission_per_lot * steps * spec.lot_step
        row = next(rows)
        assert row[:4] == (i, entry_slip, slip, weight), row
        assert row[4] == pytest.approx(swap, rel=1e-12, abs=1e-12) and row[5] == pytest.approx(commission, rel=1e-12, abs=1e-12)
        balance += sign * (exit_booked - entry_booked) * steps * step_value + swap - commission
        weights.append(weight)
    assert next(rows, None) is None, "one cost row per closed position, no more"
    return weights


@pytest.mark.parametrize("kw", [*COST_WALKS, {"bars": 600, "seed": 11}])
def test_zero_costs_leave_the_logs_unchanged_and_log_zero_cost_rows(kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    plain = tr.run(ts, ts, bid, ask, H1, SPEC)
    zero = tr.run(ts, ts, bid, ask, H1, SPEC, costs=cm.ZERO)
    assert plain.events == zero.events
    assert repr(plain.bars) == repr(zero.bars), "bars compared as text because the warm-up ATR is nan"
    exits = [e for e in plain.events if e[2] == "EXIT"]
    assert exits, "the walk must trade"
    assert plain.costs == zero.costs == [(e[0], 0, 0, 0, 0.0, 0.0) for e in exits]


@pytest.mark.parametrize("kw", COST_WALKS)
@pytest.mark.parametrize("case", list(COST_CASES))
def test_cost_rows_and_sizes_match_an_independent_recomputation(case: str, kw: dict[str, Any]) -> None:
    ts, bid, ask, spec, scn, costs = cost_case(case, kw)
    log = tr.run(ts, ts, bid, ask, H1, spec, costs=costs)
    weights = check_cost_rows(log, ts, bid, ask, spec, scn)
    assert len(weights) >= 10, "the walk must trade for this to mean anything"
    rows = log.costs
    if scn.slip_points or scn.slip_spread_mult:
        assert all(r[1] > 0 and r[2] > 0 for r in rows), "every execution slips"
    if scn.commission_per_lot:
        assert all(r[5] > 0 for r in rows)
    if scn.swap_long or scn.swap_short:
        assert any(r[4] != 0 for r in rows)
    assert any(w > 0 for w in weights)


def test_a_wednesday_rollover_gives_a_swap_weight_of_three() -> None:
    # How this is made sure of: the weights come from ``brute_force_weight`` (every New York calendar day looked at one
    # by one), and this test additionally demands a position whose open/close span a Wednesday 17:00 New York
    # rollover, found with plain datetime arithmetic - not only a "3" read off the cost row.
    ts, bid, ask, spec, scn, costs = cost_case("fx-stress", {"bars": 1500, "seed": 5})
    log = tr.run(ts, ts, bid, ask, H1, spec, costs=costs)
    check_cost_rows(log, ts, bid, ask, spec, scn)
    ny = ZoneInfo("America/New_York")
    entries = [e for e in log.events if e[2] == "ENTRY"]
    exits = [e for e in log.events if e[2] == "EXIT"]
    triple = 0
    for entry, exit_, row in zip(entries, exits, log.costs, strict=True):
        opened = datetime.fromtimestamp(entry[1] / 1000, UTC).astimezone(ny)
        closed = datetime.fromtimestamp(exit_[1] / 1000, UTC).astimezone(ny)
        days = (opened.date() + timedelta(days=n) for n in range((closed.date() - opened.date()).days + 1))
        if any(d.weekday() == 2 and opened < datetime(d.year, d.month, d.day, 17, tzinfo=ny) <= closed for d in days):
            assert row[3] >= 3, row
            triple += 1
    assert triple >= 1, "no position of this walk spans a Wednesday rollover"


def test_costs_change_the_sizes_but_not_the_order_flow() -> None:
    ts, bid, ask, spec, _, costs = cost_case("ss06b-two-sided-swap", {"bars": 3000, "seed": 2})
    with_costs = tr.run(ts, ts, bid, ask, H1, spec, costs=costs)
    without = tr.run(ts, ts, bid, ask, H1, spec)
    assert repr(with_costs.bars) == repr(without.bars)
    first = lambda log: next(e for e in log.events if e[2] == "ENTRY")  # noqa: E731
    assert first(with_costs)[:6] == first(without)[:6], "the first entry is sized from the untouched start balance, at the raw price"
    assert [e[6] for e in with_costs.events if e[2] == "ENTRY"] != [e[6] for e in without.events if e[2] == "ENTRY"], "later sizes follow the cost-adjusted balance"


# --- SS-49: a stop that is already in the market on the entry tick ------------------------------------------------------


def stop_in_market_series(side: str, per_bar: int = 4, bars: int = 140) -> tuple[np.ndarray, np.ndarray, np.ndarray, int, int]:
    """A steady rise (``L``) or fall (``S``) that signals on the first allowed bar. Returns the ticks with a spread of
    8, the index of the first entry tick and the stop distance in points."""
    n = bars * per_bar
    ts = 1_500_000_000_000 // H1 * H1 + np.arange(n, dtype=np.int64) * (H1 // per_bar)
    moved = np.arange(n, dtype=np.int64) * 3
    bid = 110_000 + moved if side == "L" else 112_000 - moved
    ask = bid + 8
    first = next(e for e in tr.run(ts, ts, bid, ask, H1, SPEC).events if e[2] == "ENTRY")
    assert first[3] == side
    return ts, bid, ask, first[0], abs(first[4] - first[5])


def ss49_row(side: str, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, k: int, distance: int) -> tuple[int, int, str, str, int, int, int, str]:
    fill = int(ask[k]) if side == "L" else int(bid[k])
    level = fill - distance if side == "L" else fill + distance
    return (k, int(ts[k]), "SKIP", side, fill, level, 0, "SKIPPED_BEYOND_LEVEL")


@pytest.mark.parametrize("side", ["L", "S"])
def test_ss49_a_stop_already_reached_on_the_entry_tick_is_skipped(side: str) -> None:
    ts, bid, ask, k, distance = stop_in_market_series(side)
    assert distance > 8, "the ordinary spread is far inside the stop"
    wide = ask.copy()
    wide[k] = bid[k] + distance  # long: bid == stop (reached); short: ask == stop (reached)
    log = tr.run(ts, ts, bid, wide, H1, SPEC)
    assert [e for e in log.events if e[0] == k] == [ss49_row(side, ts, bid, wide, k, distance)]
    near = ask.copy()
    near[k] = bid[k] + distance - 1  # the stop one point further away from the exit side of the quote
    entered = [e for e in tr.run(ts, ts, bid, near, H1, SPEC).events if e[0] == k]
    fill = int(near[k]) if side == "L" else int(bid[k])
    assert entered == [(k, int(ts[k]), "ENTRY", side, fill, fill - distance if side == "L" else fill + distance, entered[0][6], "SIGNAL")]


# --- data policy (SS-35, 7.6): ``blocked`` refuses a NEW ENTRY only, right after the gap check -------------------------------

POLICY_WALKS: list[dict[str, Any]] = [{"bars": 1500, "seed": 5}, {"bars": 3000, "seed": 2}, {"bars": 400, "seed": 3, "drift": 0.6}, {"bars": 1500, "seed": 182}]


def rising_series(bars: int = 140, per_bar: int = 4, extra: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A steady rise of ``bars`` full bars (spread 8) plus ``extra`` ticks: ``extra=1`` ends on the first tick of a new bar."""
    n = bars * per_bar + extra
    ts = 1_500_000_000_000 // H1 * H1 + np.arange(n, dtype=np.int64) * (H1 // per_bar)
    bid = 110_000 + np.arange(n, dtype=np.int64) * 3
    return ts, bid, bid + 8


def attempt_ticks(log: tr.Log) -> set[int]:
    """Ticks on which the run tried to open a position (an ENTRY row or a SKIP row)."""
    return {e[0] for e in log.events if e[2] in ("ENTRY", "SKIP")}


def blocked_except(n: int, free: set[int], code: int = 1) -> np.ndarray:
    out = np.full(n, code, dtype=np.uint8)
    out[sorted(free)] = 0
    return out


def same_log(a: tr.Log, b: tr.Log) -> bool:
    return a.events == b.events and repr(a.bars) == repr(b.bars) and a.costs == b.costs


def reversal_ticks(kw: dict[str, Any]) -> list[tuple[int, str]]:
    """(tick, exit reason) of every tick on which the run exits and then enters (a reversal)."""
    ts, bid, ask = walk(**kw)
    ev = tr.run(ts, ts, bid, ask, H1, SPEC).events
    return [(a[0], a[7]) for a, b in itertools.pairwise(ev) if a[0] == b[0] and (a[2], b[2]) == ("EXIT", "ENTRY")]


@pytest.mark.parametrize("kw", POLICY_WALKS)
def test_policy_p0_none_and_all_zero_equal_a_run_without_the_parameter(kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    plain = tr.run(ts, ts, bid, ask, H1, SPEC)
    assert plain.events
    assert same_log(plain, tr.run(ts, ts, bid, ask, H1, SPEC, blocked=None))
    assert same_log(plain, tr.run(ts, ts, bid, ask, H1, SPEC, blocked=np.zeros(len(ts), dtype=np.uint8)))


@pytest.mark.parametrize("side", ["L", "S"])
def test_policy_refused_entry_tick_logs_a_skip_and_drops_the_signal(side: str) -> None:
    ts, bid, ask, k, _ = stop_in_market_series(side)
    base = tr.run(ts, ts, bid, ask, H1, SPEC)
    blocked = np.zeros(len(ts), dtype=np.uint8)
    blocked[k] = 1
    log = tr.run(ts, ts, bid, ask, H1, SPEC, blocked=blocked)
    fill = int(ask[k]) if side == "L" else int(bid[k])
    assert [e for e in log.events if e[0] == k] == [(k, int(ts[k]), "SKIP", side, fill, 0, 0, "SKIPPED_BLOCKED:P1")]
    assert not [e for e in log.events if k < e[0] < k + 4], "nothing is carried to a later tick of the same bar"
    assert next(e for e in base.events if e[0] == k)[2] == "ENTRY", "the same series with code 0 enters"
    assert [e for e in log.events if e[0] < k] == [e for e in base.events if e[0] < k]
    assert repr(log.bars) == repr(base.bars), "bars and indicators are never affected"


@pytest.mark.parametrize("code", [1, 2, 3])
def test_policy_codes_give_their_reason_text(code: int) -> None:
    ts, bid, ask, k, _ = stop_in_market_series("L")
    blocked = np.zeros(len(ts), dtype=np.uint8)
    blocked[k] = code
    skip = next(e for e in tr.run(ts, ts, bid, ask, H1, SPEC, blocked=blocked).events if e[0] == k)
    assert (skip[2], skip[7]) == ("SKIP", f"SKIPPED_BLOCKED:P{code}")


def test_policy_exits_on_refused_ticks_still_happen() -> None:
    seen: set[str] = set()
    for kw in POLICY_WALKS:
        ts, bid, ask = walk(**kw)
        base = tr.run(ts, ts, bid, ask, H1, SPEC)
        blocked = blocked_except(len(ts), attempt_ticks(base))  # every tick refused except the entry attempts
        log = tr.run(ts, ts, bid, ask, H1, SPEC, blocked=blocked)
        assert same_log(base, log)
        seen |= {e[7] for e in log.events if e[2] == "EXIT" and blocked[e[0]] != 0}
    assert {"SL", "CHANNEL", "END_OF_TEST"} <= seen, seen


def test_policy_reason_order_gap_first_warm_up_and_last_tick_before_policy() -> None:
    ts, bid, ask = walk(bars=1500, seed=5)
    ones = np.ones(len(ts), dtype=np.uint8)
    gapped = tr.run(ts, ts, bid, ask, H1, SPEC, in_gap=lambda a, b: True, blocked=ones)
    assert gapped.events and {e[7] for e in gapped.events} == {"SKIPPED_BLOCKED:gap"}, "gap first: the policy reason is not logged"
    cut = len(ts) // 2
    held = tr.run(ts, ts, bid, ask, H1, SPEC, trade_from=cut, blocked=ones)
    assert {e[7] for e in held.events if e[0] < cut} == {"WARMUP_DATA"}
    assert {e[7] for e in held.events if e[0] >= cut} == {"SKIPPED_BLOCKED:P1"}
    ts, bid, ask = rising_series(extra=1)  # the last tick is the first tick of a bar that follows a signal
    last = tr.run(ts, ts, bid, ask, H1, SPEC, blocked=np.ones(len(ts), dtype=np.uint8)).events[-1]
    assert (last[0], last[2], last[7]) == (len(ts) - 1, "SKIP", "LAST_TICK")


def test_policy_beats_the_strategy_specific_reasons() -> None:
    ts, bid, ask, k, distance = stop_in_market_series("L")
    wide = ask.copy()
    wide[k] = bid[k] + distance  # without the policy this tick is SKIPPED_BEYOND_LEVEL (SS-49)
    blocked = np.zeros(len(ts), dtype=np.uint8)
    blocked[k] = 2
    assert [e for e in tr.run(ts, ts, bid, wide, H1, SPEC, blocked=blocked).events if e[0] == k] == [
        (k, int(ts[k]), "SKIP", "L", int(wide[k]), 0, 0, "SKIPPED_BLOCKED:P2")]
    poor = tr.Spec(digits=5, contract_size=100_000.0, start_balance=5.0)  # SKIPPED_SIZE without the policy
    assert [e[7] for e in tr.run(ts, ts, bid, ask, H1, poor, blocked=blocked).events if e[0] == k] == ["SKIPPED_BLOCKED:P2"]


@pytest.mark.parametrize("kw", [{"bars": 3000, "seed": 2}, {"bars": 1500, "seed": 182}], ids=["channel-reversal", "stop-first-reversal"])
def test_policy_reversal_executes_the_exit_and_refuses_only_the_entry(kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    base = tr.run(ts, ts, bid, ask, H1, SPEC)
    k, _ = reversal_ticks(kw)[0]
    blocked = np.zeros(len(ts), dtype=np.uint8)
    blocked[k] = 3
    log = tr.run(ts, ts, bid, ask, H1, SPEC, blocked=blocked)
    exit_row, entry_row = (e for e in base.events if e[0] == k)
    assert [e for e in log.events if e[0] == k] == [exit_row, (k, int(ts[k]), "SKIP", entry_row[3], entry_row[4], 0, 0, "SKIPPED_BLOCKED:P3")]
    assert [e for e in log.events if e[0] < k] == [e for e in base.events if e[0] < k]
    assert len([c for c in log.costs if c[0] == k]) == 1, "the exit is booked"
