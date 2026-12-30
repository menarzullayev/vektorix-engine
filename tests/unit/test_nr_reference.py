"""The NR2/NR20 parity reference: bar and setup values against an independent pandas computation, rule invariants on a
random walk, and scripted tick scenarios for every rule, every variant parameter and every reason string."""

from __future__ import annotations

import itertools
import math
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest

from vektorix.backtest import costs as cst
from vektorix.backtest import nr_reference as nr

H1 = 3_600_000
BASE = 1_500_000_000_000 // H1 * H1
SPEC = nr.Spec(digits=5, contract_size=100_000.0)
STEP_VALUE = SPEC.contract_size * SPEC.lot_step / 10**SPEC.digits  # 0.01 per point per lot step
HARD, CLOSE = nr.Variant(None, False), nr.Variant(None, True)
HARD20, CLOSE20 = nr.Variant(20, False), nr.Variant(20, True)

# --- random walk ---------------------------------------------------------------------------------------------------


def walk(bars: int = 2400, per_bar: int = 12, seed: int = 11, step: int = 9, spread: int = 8) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    n = bars * per_bar
    ts = BASE + np.arange(n, dtype=np.int64) * (H1 // per_bar)
    bid = 110_000 + np.cumsum(rng.integers(-step, step + 1, n)).astype(np.int64)
    return ts, bid, bid + spread


def ordinals(ts: np.ndarray) -> np.ndarray:
    """Bar ordinal of every tick (0 for the first bar)."""
    return np.concatenate(([0], np.cumsum(np.diff(ts // H1) != 0)))


# --- independent computation (pandas) ----------------------------------------------------------------------------------


def independent_bars(ts: np.ndarray, bid: np.ndarray) -> pd.DataFrame:
    ticks = pd.DataFrame({"bar": ts // H1 * H1, "p": bid})
    g = ticks.groupby("bar")["p"].agg(["first", "max", "min", "last"]).iloc[:-1].reset_index()
    g.columns = pd.Index(["open_ms", "o", "h", "l", "c"])
    g["ema"] = g["c"].astype(float).ewm(span=200, adjust=False).mean()
    return g


def independent_setups(g: pd.DataFrame, first: int) -> dict[int, tuple[int, int, int, int, int]]:
    """t -> (candidate mask, n*, rk(n*), Hi, Lo) for every bar t >= first, from pandas rolling windows."""
    nr_flag: dict[int, np.ndarray] = {}
    rk_cnt: dict[int, np.ndarray] = {}
    for n in range(2, 21):
        r = g["h"].rolling(n).max() - g["l"].rolling(n).min()
        nr_flag[n] = (r < r.shift(1).rolling(20).min()).to_numpy()
        rk_cnt[n] = (r.shift(1) <= r).astype(int).rolling(20).sum().to_numpy()
    h, lo = g["h"].to_numpy(), g["l"].to_numpy()
    out: dict[int, tuple[int, int, int, int, int]] = {}
    for t in range(first, len(g)):
        cands = [n for n in range(2, 21) if nr_flag[n][t]]
        if not cands:
            out[t] = (0, 0, 0, 0, 0)
            continue
        n_star = min(cands, key=lambda n: (rk_cnt[n][t], n))
        out[t] = (sum(1 << n for n in cands), n_star, int(rk_cnt[n_star][t]), int(h[t - n_star + 1:t + 1].max()),
                  int(lo[t - n_star + 1:t + 1].min()))
    return out


def test_bars_ema_and_setups_match_an_independent_pandas_computation() -> None:
    ts, bid, ask = walk()
    log = nr.run(ts, ts, bid, ask, H1, SPEC, HARD)
    g = independent_bars(ts, bid)
    assert len(log.bars) == len(g) == 2399, "the last, still open bar must not be logged"
    f = pd.DataFrame(log.bars, columns=["open_ms", "o", "h", "l", "c", "ema", "mask", "n", "rk", "hi", "lo", "sig"])
    assert (f[["open_ms", "o", "h", "l", "c"]].to_numpy() == g[["open_ms", "o", "h", "l", "c"]].to_numpy()).all()
    assert np.allclose(f["ema"].to_numpy(), g["ema"].to_numpy(), rtol=1e-12, atol=0.0)
    assert f["ema"].iloc[0] == float(g["c"].iloc[0]), "EMA is seeded with the first close"
    assert (f.iloc[:1000][["mask", "n", "rk", "hi", "lo"]] == 0).all().all() and (f.iloc[:1000]["sig"] == "").all(), "no setup in the warm-up"
    want = independent_setups(g, 1000)
    assert sum(1 for v in want.values() if v[0]) > 100, "the walk must produce setups for this test to mean anything"
    prev = False
    created: list[int] = []
    for t, (mask, n_star, rk, hi, lo) in want.items():
        row = f.iloc[t]
        assert (row["mask"], row["n"], row["rk"], row["hi"], row["lo"]) == (mask, n_star, rk, hi, lo), t
        now = mask != 0
        new = now and not prev
        prev = now
        parts = (["NEW"] + (["AL"] if row["c"] > row["ema"] else []) + (["AS"] if row["c"] < row["ema"] else [])) if new else (["SETUP"] if now else [])
        assert row["sig"] == "+".join(parts), t
        if new:
            created.append(t)
    pend = [e for e in log.events if e[2] == "PENDING"]
    assert len(pend) == len(created)
    for e, t in zip(pend, created, strict=True):  # created on the first tick of the bar after t
        n_star, hi, lo = want[t][1], want[t][3], want[t][4]
        assert e[1] == int(g["open_ms"].iloc[t]) + H1 and e[7] == f"NR{n_star}"
        assert (e[9], e[10], e[11]) == (hi, lo, t - n_star + 1)
        c, ema = float(g["c"].iloc[t]), float(g["ema"].iloc[t])
        assert e[3] == (("L" if c > ema else "") + ("S" if c < ema else "") or "-"), "trend filter frozen at the setup bar"


def test_no_setup_and_no_order_before_the_thousand_bar_warm_up() -> None:
    ts, bid, ask = walk()
    log = nr.run(ts, ts, bid, ask, H1, SPEC, HARD)
    assert nr.WARM_UP_BARS == 1000
    assert all(b[11] == "" and b[6] == 0 for b in log.bars[:1000]), "bars 0..999 may not carry a setup"
    assert log.events, "the walk must trade for this test to mean anything"
    first_allowed = log.bars[1000][0] + H1  # first tick after bar ordinal 1000 closed
    assert min(e[1] for e in log.events) >= first_allowed
    assert log.events[0][2] == "PENDING"


# --- audit of a whole run against the rules ------------------------------------------------------------------------------


def audit(log: nr.Log, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, variant: nr.Variant, spec: nr.Spec = SPEC,
          trade_from: int = 0) -> Counter[str]:
    """Check every event of ``log`` against the rules and the tick data. Returns counts by ``kind:reason``."""
    n = len(ts)
    ordn = ordinals(ts)
    step_value = spec.contract_size * spec.lot_step / 10**spec.digits
    entries = [e for e in log.events if e[2] == "ENTRY"]
    exits = [e for e in log.events if e[2] == "EXIT"]
    assert [e[2] for e in log.events if e[2] in ("ENTRY", "EXIT")] == ["ENTRY", "EXIT"] * len(entries), "every entry is closed exactly once"
    held = np.zeros(n, dtype=bool)  # True where a position is open DURING step 4 of the tick (entry < k < exit)
    for en, ex in zip(entries, exits, strict=True):
        held[en[0] + 1:ex[0]] = True
    counts: Counter[str] = Counter()
    pending: nr.Event | None = None
    balance = spec.start_balance
    last_entry_bar: int | None = None
    trade: nr.Event | None = None
    rank = {"CANCEL": 0, "PENDING": 1, "EXIT": 2, "ENTRY": 3, "SKIP": 3}
    for idx, e in enumerate(log.events):
        prev_e = log.events[idx - 1] if idx else None
        i, ts_ms, kind, side, price, stop, steps, reason, tp, hi, lo, left = e
        assert ts_ms == ts[i]
        counts[f"{kind}:{reason}" if kind != "PENDING" else "PENDING"] += 1
        if prev_e is not None and prev_e[0] == i:
            assert rank[prev_e[2]] <= rank[kind], f"SS-11 order inside one tick: {prev_e[2]} then {kind}"
        if kind == "PENDING":
            assert pending is None, "a live box is cancelled (REPLACED) before the new one is logged"
            assert ordn[i] > ordn[i - 1], "boxes are created on the first tick of a bar"
            pending = e
        elif kind == "CANCEL":
            assert pending is not None and (hi, lo, left) == pending[9:12]
            assert reason in ("REPLACED", "EXPIRED", "SKIPPED_BLOCKED:gap")
            if reason == "REPLACED":
                nxt = log.events[idx + 1]
                assert nxt[2] == "PENDING" and nxt[0] == i
            if reason == "EXPIRED":
                assert variant.expiry == nr.EXPIRY_BARS and ordn[i] - ordn[pending[0]] == variant.expiry
            pending = None
        elif kind in ("ENTRY", "SKIP"):
            assert pending is not None and (hi, lo, left) == pending[9:12], "a trigger consumes the live box"
            is_long = side == "L"
            assert side in pending[3], "only the side the frozen filter allows can trigger"
            assert (ask[i] >= hi) if is_long else (bid[i] <= lo), "the stop order was touched on this tick"
            p0 = pending[0]
            hits = ((ask[p0:i] >= hi) if "L" in pending[3] else np.zeros(i - p0, dtype=bool)) | (
                (bid[p0:i] <= lo) if "S" in pending[3] else np.zeros(i - p0, dtype=bool))
            assert not (hits & ~held[p0:i]).any(), "the FIRST tick that touches the box (while flat) must trigger"
            pending = None
            fill = int(ask[i] if is_long else bid[i])
            rng = max(hi - lo, spec.tick)
            tgt = hi + 2 * rng if is_long else lo - 2 * rng
            sl = (hi - 2 * rng if is_long else lo + 2 * rng) if variant.close_stop else (lo if is_long else hi)
            distance = fill - sl if is_long else sl - fill
            assert (price, stop, tp) == (fill, sl, tgt)
            size = 0
            if i < trade_from:
                want = "WARMUP_DATA"
            elif i == n - 1:
                want = "LAST_TICK"
            elif last_entry_bar is not None and left <= last_entry_bar + 50:
                want = "SKIPPED_OVERLAP"
            elif (bid[i] <= sl if is_long else ask[i] >= sl) or distance <= 0 or (fill >= tgt if is_long else fill <= tgt):
                want = "SKIPPED_BEYOND_LEVEL"  # SS-49 (the stop order is already in the market) and SS-34
            else:
                size = min(math.floor(spec.risk * balance / (distance * step_value) + 1e-9), round(spec.lot_max / spec.lot_step))
                margin = size * spec.lot_step * spec.contract_size * fill / 10**spec.digits / spec.leverage
                want = ("SKIPPED_SIZE" if size < round(spec.lot_min / spec.lot_step) else "SKIPPED_MARGIN" if margin > balance else "TRIGGER")
            assert reason == want, (e, want)
            assert (kind == "ENTRY") == (want == "TRIGGER")
            assert steps == size, "size = 1% of the realised balance over the stop distance, floored to the lot step"
            if kind == "ENTRY":
                trade, last_entry_bar = e, int(ordn[i])
        elif kind == "EXIT":
            assert trade is not None
            ei, _, _, tside, tprice, tstop, tsteps, _, ttp, thi, tlo, _ = trade
            assert (side, stop, steps, tp, hi, lo) == (tside, tstop, tsteps, ttp, thi, tlo)
            lng = side == "L"
            quote = bid if lng else ask  # a long closes at the bid, a short at the ask
            j = i
            if reason in ("SL", "SL_EMERGENCY"):
                assert reason == ("SL_EMERGENCY" if variant.close_stop else "SL")
                assert price == quote[j] and (price <= stop if lng else price >= stop), "stop fills at the tick price"
            elif reason == "TP":
                assert price == tp and (quote[j] >= tp if lng else quote[j] <= tp), "take-profit fills at its level"
            elif reason == "SL_CLOSE":
                assert variant.close_stop and price == quote[j] and ordn[j] > ordn[j - 1]
                assert (bid[j - 1] <= lo) if lng else (bid[j - 1] >= hi), "the bar that has just closed ended beyond the box edge"
            else:
                assert reason == "END_OF_TEST" and j == n - 1 and price == quote[j]
            seg = quote[ei + 1:j]
            assert ((seg > stop) & (seg < tp)).all() if lng else ((seg < stop) & (seg > tp)).all(), "protective levels fire on the first tick"
            at_j = (quote[j] <= stop or quote[j] >= tp) if lng else (quote[j] >= stop or quote[j] <= tp)
            if reason in ("SL_CLOSE", "END_OF_TEST"):
                assert not at_j, "a protective level at this tick would have been reported first"
            if variant.close_stop:  # no bar close beyond the edge may be missed while the position was open
                for k in range(ei + 1, j + 1):
                    if ordn[k] > ordn[k - 1] and ((bid[k - 1] <= lo) if lng else (bid[k - 1] >= hi)):
                        assert k == j and reason in ("SL_CLOSE", "SL_EMERGENCY", "TP"), (e, k)
            else:
                assert reason != "SL_CLOSE"
            balance += (1 if lng else -1) * (price - tprice) * tsteps * step_value
            trade = None
    assert trade is None
    return counts


@pytest.mark.parametrize("variant", [HARD, CLOSE, HARD20, CLOSE20], ids=["hard-inf", "close-inf", "hard-20", "close-20"])
@pytest.mark.parametrize("seed", [5, 21])
def test_random_walk_obeys_every_rule(variant: nr.Variant, seed: int) -> None:
    ts, bid, ask = walk(seed=seed)
    log = nr.run(ts, ts, bid, ask, H1, SPEC, variant)
    counts = audit(log, ts, bid, ask, variant)
    assert counts["ENTRY:TRIGGER"] >= 15, counts
    assert counts["PENDING"] > counts["ENTRY:TRIGGER"], "boxes that never trigger exist"
    assert counts["EXIT:END_OF_TEST"] <= 1
    assert counts["CANCEL:REPLACED"] > 0
    if variant.expiry:
        assert counts["CANCEL:EXPIRED"] > 0
    else:
        assert counts["CANCEL:EXPIRED"] == 0
    stop_reason = "EXIT:SL_EMERGENCY" if variant.close_stop else "EXIT:SL"
    assert counts[stop_reason] > 0 and counts["EXIT:TP"] > 0
    assert (counts["EXIT:SL_CLOSE"] > 0) == variant.close_stop


def test_walk_contains_same_tick_exit_and_entry_or_skip() -> None:
    ts, bid, ask = walk(seed=5)
    ev = nr.run(ts, ts, bid, ask, H1, SPEC, CLOSE).events
    same = [(a[2], b[2]) for a, b in itertools.pairwise(ev) if a[0] == b[0] and a[2] == "EXIT"]
    assert same, "this walk must contain at least one exit followed on the same tick by another decision"
    assert all(k in ("ENTRY", "SKIP") for _, k in same)


# --- scripted scenarios --------------------------------------------------------------------------------------------------

FILLER = [1000, 1100, 1000, 1050]  # a bar of range 100: no bar is narrower than another, so no setup
N1, N2 = [1052, 1060, 1052, 1056], [1056, 1060, 1052, 1058]  # the pair makes NR2: box Hi 1060, Lo 1052, close above EMA (~1050)
M1, M2 = [1040, 1048, 1040, 1044], [1044, 1048, 1040, 1042]  # box Hi 1048, Lo 1040, close below EMA: short side only
SCRIPT_WARM_UP = 45
WIDE = [1040, 1000, 1000, 1010]
BIG = [1050, 940, 940, 950]  # range >= 100 in every window: ends a running setup
N3, N4 = [1030, 1033, 1030, 1032], [1032, 1034, 1031, 1033]  # a second NR2 below the first box: Hi 1034, Lo 1030, short side


@dataclass
class Run:
    log: nr.Log
    ts: np.ndarray
    bid: np.ndarray
    ask: np.ndarray

    def kinds(self) -> list[tuple[str, str]]:
        return [(e[2], e[7]) for e in self.log.events]


def go(bars: list[list[int]], variant: nr.Variant = HARD, spec: nr.Spec = SPEC, spread: int = 2, audit_it: bool = True,
       in_gap: Callable[[int, int], bool] | None = None, trade_from: int = 0,
       blocked: dict[int, int] | np.ndarray | None = None) -> Run:
    """50 filler bars, then the scripted bars (one list of bid ticks per bar, one second apart); ask = bid + spread."""
    ts_l: list[int] = []
    bid_l: list[int] = []
    for k, seq in enumerate([FILLER] * 50 + bars):
        for j, p in enumerate(seq):
            ts_l.append(BASE + k * H1 + j * 1000)
            bid_l.append(p)
    ts, bid = np.array(ts_l, dtype=np.int64), np.array(bid_l, dtype=np.int64)
    ask = bid + spread
    if isinstance(blocked, dict):  # tick index -> policy code
        arr = np.zeros(len(ts), dtype=np.uint8)
        for idx, code in blocked.items():
            arr[idx] = code
        blocked = arr
    saved, nr.WARM_UP_BARS = nr.WARM_UP_BARS, SCRIPT_WARM_UP  # the 1000-bar warm-up is tested on the walk, not here
    try:
        log = nr.run(ts, ts, bid, ask, H1, spec, variant, trade_from=trade_from, in_gap=in_gap, blocked=blocked)
    finally:
        nr.WARM_UP_BARS = saved
    if audit_it:
        audit(log, ts, bid, ask, variant, spec, trade_from)
    return Run(log, ts, bid, ask)


def test_scripted_long_box_values_entry_size_and_take_profit_at_its_level() -> None:
    r = go([N1, N2, [1054, 1058, 1060, 1066, 1070, 1077, 1070]])
    row = r.log.bars[51]  # N2 closes on the first tick of the next bar
    assert row[0] == BASE + 51 * H1 and row[6] == 1 << 2 and row[7] == 2 and (row[9], row[10]) == (1060, 1052) and row[11] == "NEW+AL"
    assert r.log.bars[50][11] == "" and r.log.bars[50][6] == 0, "a single narrow bar next to a wide one is no NR2"
    pend, entry, exit_ = r.log.events
    assert pend[:2] == (208, BASE + 52 * H1) and pend[2:4] == ("PENDING", "L") and pend[7] == "NR2" and pend[9:] == (1060, 1052, 50)
    assert entry[2:] == ("ENTRY", "L", 1060, 1052, 1250, "TRIGGER", 1076, 1060, 1052, 50), "tgt = Hi + 2 * (Hi - Lo)"
    assert entry[0] == 209, "the first tick with ask >= Hi (bid 1058, ask 1060), filled at the ask"
    assert pend[0] == 208, "nothing happens on the setup bar itself, although its bid reached Hi (corrected t+1 variant)"
    assert exit_[2:8] == ("EXIT", "L", 1076, 1052, 1250, "TP") and exit_[0] == 213, "bid 1077 reached the target; the fill is at the LEVEL"


def test_scripted_short_box_is_the_mirror_image() -> None:
    r = go([M1, M2, [1046, 1042, 1040, 1030, 1020, 1024, 1030]])
    pend, entry, exit_ = r.log.events
    assert pend[3] == "S" and pend[9:] == (1048, 1040, 50)
    assert entry[0] == 210 and entry[2:8] == ("ENTRY", "S", 1040, 1048, 1250, "TRIGGER") and entry[8] == 1024, "bid <= Lo, filled at the bid"
    assert exit_[0] == 212 and exit_[3:8] == ("S", 1024, 1048, 1250, "TP"), "ask 1022 <= 1024: filled at the level 1024"


def test_scripted_box_that_exists_on_the_creation_tick_is_checked_on_that_tick() -> None:
    r = go([N1, N2, [1058, 1059]])
    assert [(e[0], e[2]) for e in r.log.events[:2]] == [(208, "PENDING"), (208, "ENTRY")]


def test_scripted_hard_stop_fires_on_a_dip_but_the_close_based_stop_waits_for_the_bar_close() -> None:
    dip = [1054, 1058, 1050, 1056, 1058]  # enters at 1060, dips to 1050 (< Lo 1052), closes at 1058 (> Lo)
    hard = go([N1, N2, dip], HARD)
    assert [(e[2], e[7], e[4]) for e in hard.log.events[1:]] == [("ENTRY", "TRIGGER", 1060), ("EXIT", "SL", 1050)], "tick price"
    close = go([N1, N2, dip], CLOSE)
    assert [(e[2], e[7]) for e in close.log.events[1:]] == [("ENTRY", "TRIGGER"), ("EXIT", "END_OF_TEST")]
    assert close.log.events[1][5] == 1044 and close.log.events[1][6] == 625, "size from the emergency stop Hi - 2 * rng"
    assert hard.log.events[1][6] == 1250


def test_scripted_close_based_stop_exits_on_the_first_tick_after_the_closing_bar() -> None:
    bars = [N1, N2, [1054, 1058, 1059, 1056, 1050], [1049, 1049, 1049]]  # the entry bar closes at 1050 <= Lo
    close = go(bars, CLOSE)
    exit_ = close.log.events[-1]
    assert (exit_[0], exit_[2], exit_[4], exit_[7]) == (213, "EXIT", 1049, "SL_CLOSE"), "first tick of the next bar, at its bid"
    assert close.log.bars[52][11].split("+")[-1] == "XL", "the bar that closed beyond Lo carries the exit flag"
    hard = go(bars, HARD)
    assert hard.log.events[-1][7] == "SL" and hard.log.events[-1][0] == 212 and hard.log.events[-1][4] == 1050, "hard mode left at the dip"
    short = go([M1, M2, [1046, 1042, 1040, 1041, 1049], [1050, 1050]], CLOSE)
    assert (short.log.events[-1][3], short.log.events[-1][4], short.log.events[-1][7]) == ("S", 1052, "SL_CLOSE"), "a short closes at the ASK"
    assert short.log.bars[52][11].split("+")[-1] == "XS"


def test_scripted_emergency_stop_beats_the_close_based_exit_on_the_same_tick() -> None:
    r = go([N1, N2, [1054, 1058, 1059, 1056, 1050], [1030, 1030]], CLOSE)
    exit_ = r.log.events[-1]
    assert (exit_[0], exit_[4], exit_[7]) == (213, 1030, "SL_EMERGENCY"), "bid 1030 <= 1044: protective level first, at the tick price"
    assert [e[7] for e in r.log.events].count("SL_CLOSE") == 0


def test_scripted_stop_loss_gap_fills_at_the_tick_price_and_take_profit_gap_at_the_level() -> None:
    sl = go([N1, N2, [1054, 1058, 1060, 1030, 1031]])
    assert sl.log.events[-1][4] == 1030 and sl.log.events[-1][7] == "SL"
    tp = go([N1, N2, [1054, 1058, 1060, 1090, 1091]])
    assert tp.log.events[-1][4] == 1076 and tp.log.events[-1][7] == "TP", "bid 1090 jumped over the target; no positive slippage"


def test_scripted_pending_expiry_counts_closed_bars_and_unlimited_never_expires() -> None:
    spike = [1010, 1058, 1059]
    on_20th = [N1, N2, *[WIDE] * 19, spike]  # the spike is in the 20th bar after the setup bar (ordinal 71)
    on_21st = [N1, N2, *[WIDE] * 20, spike]
    assert ("ENTRY", "TRIGGER") in go(on_20th, HARD20).kinds(), "bars t+1..t+20 may still trigger"
    short_lived = go(on_21st, HARD20)
    assert short_lived.kinds() == [("PENDING", "NR2"), ("CANCEL", "EXPIRED")], "cancelled at the close of bar t+20"
    assert short_lived.log.events[1][0] == 288 and short_lived.log.events[1][1] == BASE + 72 * H1, "on the first tick of bar t+21"
    unlimited = go(on_21st, HARD)
    assert ("ENTRY", "TRIGGER") in unlimited.kinds() and unlimited.log.events[1][0] == 289
    # the trend filter was frozen at the setup bar: the last closes are far below the EMA and the long still fires
    assert unlimited.log.bars[70][4] < unlimited.log.bars[70][5]


def test_scripted_disallowed_side_never_triggers_and_the_box_stays() -> None:
    r = go([N1, N2, [1050, 1030, 1020, 1058, 1059]])  # close 1058 > EMA: only the long side is allowed
    assert r.kinds() == [("PENDING", "NR2"), ("ENTRY", "TRIGGER"), ("EXIT", "END_OF_TEST")]
    assert r.log.events[1][3] == "L" and r.log.events[1][0] == 211, "the dive through Lo did not trigger a short and did not remove the box"
    s = go([M1, M2, [1046, 1060, 1070, 1042, 1040, 1039]])
    assert s.log.events[1][3] == "S" and s.log.events[1][0] == 212, "the spike through Hi did not trigger a long"


def test_scripted_new_setup_replaces_the_pending_box_but_a_running_setup_does_not() -> None:
    r = go([N1, N2, BIG, N3, N4, [1033, 1034]])
    assert [(e[0], e[2], e[7]) for e in r.log.events] == [(208, "PENDING", "NR2"), (220, "CANCEL", "REPLACED"), (220, "PENDING", "NR2")]
    assert r.log.events[1][9:] == (1060, 1052, 50) and r.log.events[2][3:4] == ("S",) and r.log.events[2][9:] == (1034, 1030, 53)
    running = go([N1, N2, [1050, 1054, 1050, 1052], [1052, 1056, 1052, 1054], [1054, 1056]])
    assert [b[11] for b in running.log.bars[51:54]] == ["NEW+AL", "SETUP", "SETUP"] and running.kinds() == [("PENDING", "NR2")]


def test_scripted_blocking_gap_cancels_the_box_and_leaves_a_position_alone() -> None:
    def gap_at(r: Run, idx: int) -> Callable[[int, int], bool]:
        stamp = int(r.ts[idx])
        return lambda _a, b: b == stamp

    base = go([N1, N2, WIDE, [1010, 1058, 1059]])
    after = go([N1, N2, WIDE, [1010, 1058, 1059]], in_gap=gap_at(base, 212), audit_it=False)
    assert after.kinds() == [("PENDING", "NR2"), ("CANCEL", "SKIPPED_BLOCKED:gap")], "no entry on the later spike"
    assert after.log.events[1][0] == 212
    on_creation = go([N1, N2, WIDE, [1010, 1058, 1059]], in_gap=gap_at(base, 208), audit_it=False)
    assert [(e[0], e[2], e[7]) for e in on_creation.log.events] == [(208, "PENDING", "NR2"), (208, "CANCEL", "SKIPPED_BLOCKED:gap")]
    seq = [N1, N2, BIG, N3, N4, [1033, 1034, 1020]]
    triple = go(seq, in_gap=gap_at(go(seq), 220), audit_it=False)
    assert [(e[0], e[2], e[7], e[9]) for e in triple.log.events] == [
        (208, "PENDING", "NR2", 1060), (220, "CANCEL", "SKIPPED_BLOCKED:gap", 1060),
        (220, "PENDING", "NR2", 1034), (220, "CANCEL", "SKIPPED_BLOCKED:gap", 1034)], "old box, then the new box created on the gap tick"
    held = go([N1, N2, [1054, 1058, 1060, 1030, 1031]], in_gap=gap_at(base, 211), audit_it=False)
    assert held.kinds()[-1] == ("EXIT", "SL") and held.log.events[-1][4] == 1030, "a gap does not stop the exit of an open position"


def test_scripted_overlap_blocks_a_box_whose_left_edge_is_within_fifty_bars_of_the_last_entry() -> None:
    def second_box(pad: int) -> Run:
        return go([N1, N2, [1054, 1058, 1060, 1077], *[WIDE] * pad, [1070, 1073, 1070, 1072], [1072, 1074, 1071, 1073], [1073, 1076]])

    blocked = second_box(49)  # entry bar 52; the second box's left edge is bar 102 = 52 + 50
    assert blocked.kinds()[-2:] == [("PENDING", "NR2"), ("SKIP", "SKIPPED_OVERLAP")]
    assert blocked.log.events[-1][11] == 102 and blocked.log.events[-1][6] == 0
    allowed = second_box(50)  # left edge 103
    assert allowed.kinds()[-3:] == [("PENDING", "NR2"), ("ENTRY", "TRIGGER"), ("EXIT", "END_OF_TEST")]
    assert allowed.log.events[-3][11] == 103
    assert allowed.log.events[-2][6] == 2040, "balance 10200 after the first trade, stop distance 5 points"


def test_scripted_bar_close_then_protective_exit_then_entry_on_one_tick() -> None:
    bars = [N1, N2, [1054, 1058, 1060, 1062], *[[1058, 1070, 1058, 1064]] * 50, [1070, 1074, 1070, 1072], [1072, 1074, 1070, 1073], [1076, 1076]]
    r = go(bars)
    last_tick = [e for e in r.log.events if e[0] == 420]
    assert [(e[2], e[7]) for e in last_tick] == [("PENDING", "NR2"), ("EXIT", "TP"), ("ENTRY", "TRIGGER")], "SS-11: bar close, protective, virtual stop"
    assert last_tick[1][4] == 1076 and last_tick[2][4] == 1078 and last_tick[2][6] == 1275, "level fill, then the ask, size from the new balance"


def test_scripted_skip_reasons() -> None:
    warm = go([N1, N2, [1054, 1058, 1060, 1077]], trade_from=300)
    assert warm.kinds() == [("PENDING", "NR2"), ("SKIP", "WARMUP_DATA")], "the box is consumed; no position"
    last = go([N1, N2, [1054, 1058]])
    assert last.kinds() == [("PENDING", "NR2"), ("SKIP", "LAST_TICK")]
    for variant in (HARD, CLOSE):
        beyond_tp = go([N1, N2, [1054, 1080, 1081]], variant)  # the ask jumps past the target 1076
        assert beyond_tp.kinds() == [("PENDING", "NR2"), ("SKIP", "SKIPPED_BEYOND_LEVEL")] and beyond_tp.log.events[1][4] == 1082
    flat = [1052, 1052, 1052, 1052]  # Hi == Lo == 1052: rng = 1 tick
    at_stop = go([flat, flat, [1050, 1050, 1054]], HARD)  # ask 1052 == Lo: risk distance 0
    assert at_stop.kinds() == [("PENDING", "NR2"), ("SKIP", "SKIPPED_BEYOND_LEVEL")]
    emergency = go([flat, flat, [1050, 1050, 1054]], CLOSE)  # fill 1052; the emergency stop 1050 is reached by the bid (SS-49)
    assert emergency.kinds() == [("PENDING", "NR2"), ("SKIP", "SKIPPED_BEYOND_LEVEL")]
    further = go([flat, flat, [1051, 1051, 1054]], CLOSE)  # bid 1051: the emergency stop 1050 is one point away, fill 1053
    assert further.kinds()[:2] == [("PENDING", "NR2"), ("ENTRY", "TRIGGER")] and further.log.events[1][6] == 3333
    poor = go([N1, N2, [1054, 1058, 1060]], spec=nr.Spec(digits=5, contract_size=100_000.0, start_balance=5.0))
    assert poor.kinds() == [("PENDING", "NR2"), ("SKIP", "SKIPPED_SIZE")] and poor.log.events[1][6] == 0
    tight = go([N1, N2, [1054, 1058, 1060]], spec=nr.Spec(digits=5, contract_size=100_000.0, leverage=0.001))
    assert tight.kinds() == [("PENDING", "NR2"), ("SKIP", "SKIPPED_MARGIN")] and tight.log.events[1][6] == 1250


def test_scripted_open_position_is_closed_on_the_last_tick() -> None:
    for variant in (HARD, CLOSE):
        r = go([N1, N2, [1054, 1058, 1060, 1062]], variant)
        assert (r.log.events[-1][2], r.log.events[-1][7]) == ("EXIT", "END_OF_TEST") and r.log.events[-1][0] == len(r.ts) - 1
        assert r.log.events[-1][4] == r.bid[-1], "a long is closed at the bid"
    s = go([M1, M2, [1046, 1042, 1040, 1038]])
    assert s.log.events[-1][7] == "END_OF_TEST" and s.log.events[-1][4] == s.ask[-1], "a short is closed at the ask"


# --- variant parameters, warm-up data, clocks -----------------------------------------------------------------------------


def test_variant_parameters_are_validated() -> None:
    assert len(nr.VARIANTS) == 4 and len(set(nr.VARIANTS)) == 4
    with pytest.raises(ValueError, match="expiry"):
        nr.Variant(7, False)


def test_variant_expiry_and_stop_mode_change_a_random_walk_run() -> None:
    ts, bid, ask = walk(seed=5)
    logs = {v: nr.run(ts, ts, bid, ask, H1, SPEC, v) for v in nr.VARIANTS}
    assert len({tuple(lg.events) for lg in logs.values()}) == 4, "each registered variant is a different decision log"
    assert len({tuple(lg.bars) for lg in (logs[HARD], logs[HARD20])}) == 1, "expiry does not touch the bars"


def test_warm_up_data_builds_the_same_bars_and_boxes_but_no_entries() -> None:
    ts, bid, ask = walk(seed=5)
    cut = len(ts) * 3 // 4
    free = nr.run(ts, ts, bid, ask, H1, SPEC, HARD)
    held = nr.run(ts, ts, bid, ask, H1, SPEC, HARD, trade_from=cut)
    assert free.bars == held.bars, "warm-up data builds exactly the same bars, indicators and setups"
    assert not [e for e in held.events if e[2] == "ENTRY" and e[0] < cut]
    assert any(e[7] == "WARMUP_DATA" for e in held.events)
    audit(held, ts, bid, ask, HARD, trade_from=cut)


def test_bar_clock_can_differ_from_the_log_clock() -> None:
    ts, bid, ask = walk()
    shifted = ts + 7 * H1  # the same grid moved by whole hours: the same bars, other stamps
    a, b = nr.run(ts, ts, bid, ask, H1, SPEC, CLOSE), nr.run(shifted, ts, bid, ask, H1, SPEC, CLOSE)
    assert [x[1:] for x in a.bars] == [x[1:] for x in b.bars]
    assert a.events == b.events, "events are logged on the UTC clock"


def test_round_half_up() -> None:
    assert [nr.round_half_up(x) for x in (0.49, 0.5, 1.5, 2.4999, 2.5)] == [0, 1, 2, 2, 3]


# --- costs in the private ledger (SS-50) -----------------------------------------------------------------------------------

GOLD = nr.Spec(digits=3, contract_size=100.0)
# case id -> (cost scenario, swap scenario, symbol); a scenario is a view of the SAME ticks, widened by its spread factor
COST_CASES = {"fx-ss06a": ("SS06A", "SWAPCUR", "EURUSD"), "fx-ss06b": ("SS06B", "SWAPCUR", "EURUSD"),
              "gold-ss06a": ("SS06A", "SWAP2X", "XAUUSD")}


def cost_case(case: str, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray, nr.Spec, cst.Costs]:
    """Walk ticks of a cost scenario: the spread stress is applied BEFORE the replay, the rollovers cover the walk's time range."""
    cost, swap, symbol = COST_CASES[case]
    ts, bid, ask = walk(seed=seed)
    spec = SPEC
    if symbol == "XAUUSD":  # three digits, prices around 1 500.000, a 160-point spread
        bid = 1_500_000 + (bid - 110_000) * 15
        ask, spec = bid + 160, GOLD
    scn = cst.scenario(cost, swap, symbol)
    sbid, sask = cst.stress_ticks(bid, ask, scn.spread_mult)
    times, weights = cst.rollovers(int(ts[0]), int(ts[-1]))
    return ts, sbid, sask, spec, cst.Costs(scn, times, weights)


def recompute_costs(log: nr.Log, bid: np.ndarray, ask: np.ndarray, spec: nr.Spec, costs: cst.Costs) -> list[int]:
    """Independent recomputation of the ledger from the logged raw prices, sides, steps, times and the tick spreads.

    Asserts every ``log.costs`` row and every entry size (sizing formula on the recomputed balance); returns the swap weights.
    Nothing here uses the cost functions of the module under test: slippage, rollover weights, swap and commission are
    written out again. The balance is only a means to check the sizes: it is never printed or asserted.
    """
    scn = costs.scenario
    sv = spec.contract_size * spec.lot_step / 10**spec.digits
    rolls = list(zip(costs.roll_ms, costs.roll_w, strict=True))
    balance = spec.start_balance
    open_ms = entry_booked = entry_slip = 0
    rows = iter(log.costs)
    weights: list[int] = []
    for e in log.events:
        i, ts_ms, kind, side, price, stop, steps = e[:7]
        if kind not in ("ENTRY", "EXIT"):
            continue
        slip = scn.slip_points + math.floor(scn.slip_spread_mult * (int(ask[i]) - int(bid[i])) + 0.5)
        sign = 1 if side == "L" else -1
        if kind == "ENTRY":
            want = min(math.floor(spec.risk * balance / (abs(price - stop) * sv) + 1e-9), round(spec.lot_max / spec.lot_step))
            assert steps == want, "the size comes from the balance with costs booked"
            open_ms, entry_slip, entry_booked = ts_ms, slip, price + sign * slip  # a long buys higher, a short sells lower
            continue
        booked = price - sign * slip  # a long sells lower, a short buys higher
        weight = sum(w for r, w in rolls if open_ms < r <= ts_ms)
        swap = (scn.swap_long if sign > 0 else scn.swap_short) * weight * steps * sv
        commission = scn.commission_per_lot * steps * spec.lot_step
        balance += sign * (booked - entry_booked) * steps * sv + swap - commission
        assert next(rows) == (i, entry_slip, slip, weight, swap, commission)
        weights.append(weight)
    assert next(rows, None) is None, "one cost row per closed position"
    return weights


@pytest.mark.parametrize("variant", [HARD, CLOSE20], ids=["hard-inf", "close-20"])
@pytest.mark.parametrize("seed", [5, 21])
def test_zero_costs_change_nothing_and_book_all_zero_rows(variant: nr.Variant, seed: int) -> None:
    ts, bid, ask = walk(seed=seed)
    plain = nr.run(ts, ts, bid, ask, H1, SPEC, variant)
    zero = nr.run(ts, ts, bid, ask, H1, SPEC, variant, costs=cst.ZERO)
    assert plain.events == zero.events and plain.bars == zero.bars and plain.costs == zero.costs
    exits = [e[0] for e in plain.events if e[2] == "EXIT"]
    assert exits and plain.costs == [(i, 0, 0, 0, 0.0, 0.0) for i in exits]
    # a zero-slippage scenario with real rollovers and rates also leaves the order flow alone
    times, weights = cst.rollovers(int(ts[0]), int(ts[-1]))
    swap_only = nr.run(ts, ts, bid, ask, H1, SPEC, variant, costs=cst.Costs(cst.scenario("BASE", "SWAPCUR", "EURUSD"), times, weights))
    assert swap_only.bars == plain.bars and [e[:6] for e in swap_only.events] == [e[:6] for e in plain.events], "prices unchanged"


@pytest.mark.parametrize("variant", [HARD, CLOSE20], ids=["hard-inf", "close-20"])
@pytest.mark.parametrize("seed", [5, 21])
@pytest.mark.parametrize("case", list(COST_CASES))
def test_ledger_costs_match_an_independent_recomputation(case: str, seed: int, variant: nr.Variant) -> None:
    ts, bid, ask, spec, costs = cost_case(case, seed)
    log = nr.run(ts, ts, bid, ask, H1, spec, variant, costs=costs)
    exits = [e for e in log.events if e[2] == "EXIT"]
    assert len(exits) >= 10, "the walk must trade for this test to mean anything"
    weights = recompute_costs(log, bid, ask, spec, costs)
    assert len(weights) == len(exits)
    assert any(r[1] != 0 and r[2] != 0 for r in log.costs), "slippage is booked on both executions"


@pytest.mark.parametrize("variant", [HARD, CLOSE20], ids=["hard-inf", "close-20"])
@pytest.mark.parametrize("case", list(COST_CASES))
def test_a_wednesday_rollover_weight_of_three_occurs(case: str, variant: nr.Variant) -> None:
    # The walk (seed 21) runs 100 days from Fri 2017-07-14 and so spans 14 Wednesday rollovers (weight 3 each). A weight of 3
    # needs a position that opens after Tuesday's rollover and closes after Wednesday's but before Thursday's; rather than
    # hope for it, this test demands such a closed LONG position (a long pays the swap in all three scenarios) in the log,
    # alongside positions with weight 0 and 1; the independent recomputation validates every row.
    ts, bid, ask, spec, costs = cost_case(case, 21)
    assert costs.roll_w.count(3) >= 10
    log = nr.run(ts, ts, bid, ask, H1, spec, variant, costs=costs)
    weights = recompute_costs(log, bid, ask, spec, costs)
    assert {0, 1, 3} <= set(weights), (case, sorted(set(weights)))
    assert any(r[3] == 3 and r[4] < 0.0 for r in log.costs), "a Wednesday weight with a swap charged"


def test_costs_reach_the_position_size_through_the_balance() -> None:
    ts, bid, ask, spec, costs = cost_case("fx-ss06b", 5)
    with_costs = nr.run(ts, ts, bid, ask, H1, spec, HARD, costs=costs)
    without = nr.run(ts, ts, bid, ask, H1, spec, HARD)
    assert [e[6] for e in with_costs.events if e[2] == "ENTRY"] != [e[6] for e in without.events if e[2] == "ENTRY"], \
        "commission and slippage change the balance, so some later size differs"


# --- SS-49: the stop order of the entry is already in the market on the entry tick ---------------------------------------------

FLAT = [1052, 1052, 1052, 1052]
# id -> (variant, bars when the stop is reached, bars with the exit side one point further from the stop, spread,
#        side, fill, stop level, target level)
SS49_CASES = {
    "hard-long": (HARD, [N1, N2, [1052, 1052]], [N1, N2, [1053, 1053]], 8, "L", 1060, 1052, 1076),
    "hard-short": (HARD, [M1, M2, [1040, 1040]], [M1, M2, [1039, 1039]], 8, "S", 1040, 1048, 1024),
    "close-long": (CLOSE, [N1, N2, [1044, 1044]], [N1, N2, [1045, 1045]], 16, "L", 1060, 1044, 1076),
    "close-short": (CLOSE, [M1, M2, [1040, 1040]], [M1, M2, [1039, 1039]], 16, "S", 1040, 1056, 1024),
    "close-flat-box": (CLOSE, [FLAT, FLAT, [1050, 1050]], [FLAT, FLAT, [1051, 1051]], 2, "L", 1052, 1050, 1054),
}


@pytest.mark.parametrize("case", list(SS49_CASES))
def test_a_stop_already_reached_on_the_entry_tick_is_a_skip_and_one_point_further_enters(case: str) -> None:
    variant, reached, further, spread, side, fill, stop, tgt = SS49_CASES[case]
    skipped = go(reached, variant, spread=spread)  # go() runs the audit, which knows SS-49
    box = skipped.log.events[0][9:]
    assert [(e[2], e[7]) for e in skipped.log.events] == [("PENDING", "NR2"), ("SKIP", "SKIPPED_BEYOND_LEVEL")]
    row = skipped.log.events[1]
    assert (row[0], row[2:9], row[9:]) == (208, ("SKIP", side, fill, stop, 0, "SKIPPED_BEYOND_LEVEL", tgt), box)
    assert not skipped.log.costs, "no position was opened"
    entered = go(further, variant, spread=spread)
    assert [(e[2], e[7]) for e in entered.log.events[1:]] == [("ENTRY", "TRIGGER"), ("EXIT", "END_OF_TEST")]
    assert entered.log.events[1][3] == side and entered.log.events[1][5] == stop, "the same stop level, now not reached"


def test_the_hard_stop_is_not_the_stop_order_of_the_close_based_mode() -> None:
    # N1/N2 box: Lo 1052 (hard stop), emergency stop 1044. Bid 1050 <= Lo but > 1044: the hard-mode order is in the market
    # (skip), the close-based mode places only the emergency order, which is not (it enters).
    bars = [N1, N2, [1050, 1054]]
    assert go(bars, HARD, spread=10).kinds() == [("PENDING", "NR2"), ("SKIP", "SKIPPED_BEYOND_LEVEL")]
    assert go(bars, CLOSE, spread=10).kinds()[:2] == [("PENDING", "NR2"), ("ENTRY", "TRIGGER")]


# --- data policy (SS-39): a refused trigger leaves the box pending ----------------------------------------------------------

POL_BARS = [N1, N2, [1054, 1058, 1060, 1066, 1070, 1077, 1070]]  # box ticks: 208 creation, trigger 209, entry fill, TP at 213


def same_log(a: nr.Log, b: nr.Log) -> bool:
    return a.events == b.events and a.bars == b.bars and a.costs == b.costs


def tick_ids(r: Run) -> list[tuple[int, str, str]]:
    return [(e[0], e[2], e[7]) for e in r.log.events]


@pytest.mark.parametrize("variant", [HARD, CLOSE20], ids=["hard-inf", "close-20"])
def test_policy_none_and_all_zero_reproduce_the_run_without_the_parameter(variant: nr.Variant) -> None:
    ts, bid, ask = walk(seed=5)
    base = nr.run(ts, ts, bid, ask, H1, SPEC, variant)
    assert same_log(base, nr.run(ts, ts, bid, ask, H1, SPEC, variant, blocked=None))
    assert same_log(base, nr.run(ts, ts, bid, ask, H1, SPEC, variant, blocked=np.zeros(len(ts), dtype=np.uint8)))
    plain = go(POL_BARS)
    assert same_log(plain.log, go(POL_BARS, blocked=np.zeros(len(plain.ts), dtype=np.uint8)).log)


def test_policy_refused_trigger_logs_a_skip_with_the_code_and_the_box_stays_for_the_next_tick() -> None:
    open_ = go(POL_BARS, audit_it=False)
    assert tick_ids(open_) == [(208, "PENDING", "NR2"), (209, "ENTRY", "TRIGGER"), (213, "EXIT", "TP")]
    r = go(POL_BARS, blocked={209: 1}, audit_it=False)
    assert tick_ids(r)[:3] == [(208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P1"), (210, "ENTRY", "TRIGGER")]
    skip = r.log.events[1]
    assert skip[3:7] == ("L", 1060, 1052, 0) and skip[8:] == (1076, 1060, 1052, 50), "same fields as the other skips: fill, stop, 0 steps, tp, box"
    assert r.log.events[2][4] == 1062, "the later tick fills at its own ask"


def test_policy_codes_1_2_3_give_p1_p2_p3_one_skip_per_code() -> None:
    r = go(POL_BARS, blocked={209: 1, 210: 2, 211: 3}, audit_it=False)
    assert tick_ids(r)[:5] == [(208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P1"), (210, "SKIP", "SKIPPED_BLOCKED:P2"),
                               (211, "SKIP", "SKIPPED_BLOCKED:P3"), (212, "ENTRY", "TRIGGER")]


def test_policy_several_refused_ticks_with_one_code_log_exactly_one_skip_a_second_code_logs_again() -> None:
    same = go(POL_BARS, blocked={209: 1, 210: 1, 211: 1}, audit_it=False)
    assert tick_ids(same)[:3] == [(208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P1"), (212, "ENTRY", "TRIGGER")], "ticks 210, 211 are silent"
    mixed = go(POL_BARS, blocked={209: 1, 210: 2, 211: 2, 212: 1}, audit_it=False)
    assert tick_ids(mixed)[:4] == [(208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P1"), (210, "SKIP", "SKIPPED_BLOCKED:P2"),
                                   (213, "SKIP", "SKIPPED_BEYOND_LEVEL")], "P2 again on 211 and P1 again on 212 are silent; the box stays until 213"


def test_policy_a_replaced_box_starts_with_a_clean_record() -> None:
    bars = [N1, N2, [1054, 1058, 1040], BIG, N3, N4, [1033, 1029, 1028, 1027]]
    flags = np.zeros(len(go(bars).ts), dtype=np.uint8)
    flags[209:] = 2
    r = go(bars, blocked=flags, audit_it=False)
    assert [e[7] for e in r.log.events] == ["NR2", "SKIPPED_BLOCKED:P2", "REPLACED", "NR2", "SKIPPED_BLOCKED:P2", "LAST_TICK"]
    assert r.log.events[1][9:] == (1060, 1052, 50) and r.log.events[4][9:] == (1034, 1030, 54), "once for the old box, once for the new one"


def test_policy_does_not_extend_the_box_lifetime() -> None:
    spike = [1010, 1058, 1059]  # ticks 284..286 in the 20th bar after the setup bar; the trigger is tick 285
    bars = [N1, N2, *[WIDE] * 19, spike, WIDE]
    assert ("ENTRY", "TRIGGER") in go(bars, HARD20).kinds()
    r = go(bars, HARD20, blocked={285: 1, 286: 1}, audit_it=False)
    assert tick_ids(r) == [(208, "PENDING", "NR2"), (285, "SKIP", "SKIPPED_BLOCKED:P1"),
                           (287, "CANCEL", "EXPIRED")], "expired at the close of bar t+20 although the box was refused twice"
    assert "EXPIRED" not in [e[7] for e in go(bars, HARD, blocked={285: 1, 286: 1}, audit_it=False).log.events], "unlimited never expires"


def test_policy_refusal_on_the_creation_tick_keeps_the_new_box() -> None:
    r = go([N1, N2, [1058, 1059, 1059]], blocked={208: 3}, audit_it=False)
    assert tick_ids(r)[:3] == [(208, "PENDING", "NR2"), (208, "SKIP", "SKIPPED_BLOCKED:P3"), (209, "ENTRY", "TRIGGER")]


def test_policy_a_newer_setup_replaces_a_box_that_waits_after_a_refusal() -> None:
    r = go([N1, N2, [1054, 1058, 1040], BIG, N3, N4, [1033, 1034]], blocked={209: 2}, audit_it=False)
    rep = r.log.events[2][0]
    assert tick_ids(r)[:4] == [(208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P2"), (rep, "CANCEL", "REPLACED"), (rep, "PENDING", "NR2")]
    assert r.log.events[2][9:] == (1060, 1052, 50), "the refused box is the one that is replaced"


def test_policy_a_blocking_gap_still_cancels_a_box_that_waited() -> None:
    bars = [N1, N2, [1054, 1058, 1040, 1041, 1058, 1059]]  # trigger tick 209 refused; a gap before tick 211; tick 212 would trigger again
    stamp = int(go(bars).ts[211])
    r = go(bars, blocked={209: 1, 212: 1}, in_gap=lambda _a, b: b == stamp, audit_it=False)
    assert tick_ids(r) == [(208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P1"), (211, "CANCEL", "SKIPPED_BLOCKED:gap")]


def test_policy_reason_order_gap_warm_up_and_last_tick_beat_policy_and_policy_beats_the_rest() -> None:
    bars = [N1, N2, WIDE, [1010, 1058, 1059]]  # trigger tick 213
    stamp = int(go(bars).ts[213])
    gap = go(bars, blocked={213: 1}, in_gap=lambda _a, b: b == stamp, audit_it=False)
    assert tick_ids(gap) == [(208, "PENDING", "NR2"), (213, "CANCEL", "SKIPPED_BLOCKED:gap")], "gap first: no policy reason is logged"
    warm = go([N1, N2, [1054, 1058, 1060, 1077]], trade_from=300, blocked={209: 1, 210: 1, 211: 1}, audit_it=False)
    assert warm.kinds() == [("PENDING", "NR2"), ("SKIP", "WARMUP_DATA")], "WARMUP_DATA beats policy and consumes the box"
    last = go([N1, N2, [1054, 1058]], blocked={209: 1}, audit_it=False)
    assert last.kinds() == [("PENDING", "NR2"), ("SKIP", "LAST_TICK")], "LAST_TICK beats policy"
    beyond = go([N1, N2, [1054, 1080, 1081, 1081]], blocked={209: 2}, audit_it=False)  # unflagged tick 210 is beyond the target
    assert tick_ids(beyond)[1:] == [(209, "SKIP", "SKIPPED_BLOCKED:P2"), (210, "SKIP", "SKIPPED_BEYOND_LEVEL")], "policy first, level reason later"
    extra = [N1, N2, [1054, 1058, 1060, 1077], *[WIDE] * 49, [1070, 1073, 1070, 1072], [1072, 1074, 1071, 1073], [1073, 1076, 1076]]
    overlap = go(extra, blocked={len(go(extra).ts) - 3: 1}, audit_it=False)  # the first tick of the last bar creates the box and would trigger
    assert [(e[2], e[7]) for e in overlap.log.events[-3:]] == [("PENDING", "NR2"), ("SKIP", "SKIPPED_BLOCKED:P1"), ("SKIP", "SKIPPED_OVERLAP")]


@pytest.mark.parametrize("variant", [HARD, CLOSE], ids=["hard", "close"])
def test_policy_never_blocks_exits(variant: nr.Variant) -> None:
    cases = {
        "sl": ([N1, N2, [1054, 1058, 1060, 1030, 1031]], 209),
        "tp": (POL_BARS, 209),
        "end": ([N1, N2, [1054, 1058, 1060, 1062]], 209),
        "close": ([N1, N2, [1054, 1058, 1059, 1056, 1050], [1049, 1049, 1049]], 209),
        "short": ([M1, M2, [1046, 1042, 1040, 1030, 1020, 1024, 1030]], 210),
    }
    for name, (bars, entry_tick) in cases.items():
        plain = go(bars, variant)
        flags = np.full(len(plain.ts), 3, dtype=np.uint8)
        flags[entry_tick] = 0
        flagged = go(bars, variant, blocked=flags, audit_it=False)
        assert same_log(plain.log, flagged.log), name
        assert any(e[2] == "EXIT" for e in flagged.log.events), name


def test_policy_exit_and_refused_entry_on_one_tick() -> None:
    bars = [N1, N2, [1054, 1058, 1060, 1062], *[[1058, 1070, 1058, 1064]] * 50, [1070, 1074, 1070, 1072], [1072, 1074, 1070, 1073], [1076, 1076]]
    r = go(bars, blocked={420: 1}, audit_it=False)
    tick = [(e[2], e[7]) for e in r.log.events if e[0] == 420]
    assert tick == [("PENDING", "NR2"), ("EXIT", "TP"), ("SKIP", "SKIPPED_BLOCKED:P1")], "the TP exit is executed, only the entry is refused"


def test_policy_random_walk_refusals_keep_the_box_and_never_touch_exits() -> None:
    ts, bid, ask = walk(seed=5)
    rng = np.random.default_rng(3)
    flags = np.where(rng.random(len(ts)) < 0.45, rng.integers(1, 4, len(ts)), 0).astype(np.uint8)
    plain = nr.run(ts, ts, bid, ask, H1, SPEC, CLOSE)
    log = nr.run(ts, ts, bid, ask, H1, SPEC, CLOSE, blocked=flags)
    assert len(log.bars) == len(plain.bars)
    refused = [(n, e) for n, e in enumerate(log.events) if e[7].startswith("SKIPPED_BLOCKED:P")]
    entries = [e for e in log.events if e[2] == "ENTRY"]
    assert len({e[9:] for _, e in refused}) >= 3 and len(entries) >= 3, (len(refused), len(entries))
    assert len({(e[9:], e[7]) for _, e in refused}) == len(refused), "at most one row per box and code"
    for n, e in refused:
        assert e[7] == f"SKIPPED_BLOCKED:P{flags[e[0]]}" and e[2] == "SKIP" and e[6] == 0
        nxt = next((x for x in log.events[n + 1:] if not x[7].startswith("SKIPPED_BLOCKED:P")), None)
        assert nxt is None or (nxt[2] in ("CANCEL", "ENTRY", "SKIP") and nxt[9:] == e[9:]), "the refused box stays until it is triggered or cancelled"
    assert all(flags[e[0]] == 0 for e in entries), "no entry on a refused tick"
