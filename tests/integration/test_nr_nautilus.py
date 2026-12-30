"""NR2/NR20 execution parity: the NautilusTrader strategy must write the reference's decision log, row for row.

Not a profitability test: nothing here computes or prints a performance figure, only whether two logs are equal.
"""

from __future__ import annotations

import itertools
import json
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("nautilus_trader")

from tests.unit.test_nr_reference import (
    BASE,
    BIG,
    CLOSE,
    CLOSE20,
    COST_CASES,
    FILLER,
    H1,
    HARD,
    HARD20,
    M1,
    M2,
    N1,
    N2,
    N3,
    N4,
    SCRIPT_WARM_UP,
    SPEC,
    SS49_CASES,
    WIDE,
    cost_case,
    walk,
)
from vektorix.backtest import costs as cst
from vektorix.backtest import nr_nautilus as nn
from vektorix.backtest import nr_reference as nr

GOLD = nr.Spec(digits=3, contract_size=100.0)
M15 = 900_000
DATA = Path(r"<PROJECT_ROOT>\data")
ALL_VARIANTS = [
    pytest.param(HARD, id="hard-inf"), pytest.param(CLOSE, id="close-inf"),
    pytest.param(HARD20, id="hard-20"), pytest.param(CLOSE20, id="close-20"),
]


def first_difference(got: nr.Log, want: nr.Log) -> str:
    """Empty when the logs are equal, else ONE differing row (never an aggregate)."""
    pairs: tuple[tuple[str, list[Any], list[Any]], ...] = (("event", got.events, want.events), ("bar", got.bars, want.bars))
    for name, a, b in pairs:
        for i, (x, y) in enumerate(zip(a, b, strict=False)):
            if name == "bar":
                same = (x[:5] == y[:5] and x[6:] == y[6:]
                        and (x[5] == y[5] or (np.isnan(x[5]) and np.isnan(y[5])) or abs(x[5] - y[5]) <= 1e-6))
            else:
                same = x == y
            if not same:
                return f"{name} #{i}: nautilus={x} reference={y}"
        if len(a) != len(b):
            return f"{name} count: nautilus={len(a)} reference={len(b)}"
    return ""


def assert_parity(ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame: int, spec: nr.Spec, variant: nr.Variant, **kw: Any) -> nr.Log:
    want = nr.run(ts, ts, bid, ask, frame, spec, variant, **kw)
    got = nn.run(ts, ts, bid, ask, frame, spec, variant, **kw)
    assert got.events == want.events, first_difference(got, want)  # exact, tuple by tuple
    assert not first_difference(got, want)
    return want


def reasons(log: nr.Log) -> Counter[str]:
    return Counter(e[2] + ":" + e[7] for e in log.events if e[2] != "PENDING")


# --- synthetic random walks (every registered variant) --------------------------------------------------------------

WALKS = [
    pytest.param({"seed": 5}, id="seed5"),
    pytest.param({"seed": 21}, id="seed21"),
    pytest.param({"seed": 3, "bars": 1130}, id="seed3-open-position-at-the-last-tick"),
    pytest.param({"seed": 9}, id="seed9-exit-and-entry-on-one-tick"),
    pytest.param({"seed": 8}, id="seed8-take-profit-and-entry-on-one-tick"),
    pytest.param({"seed": 4}, id="seed4-exit-then-beyond-level"),
    pytest.param({"seed": 1, "step": 4}, id="seed1-small-steps-margin"),
]


@pytest.mark.parametrize("kw", WALKS)
@pytest.mark.parametrize("variant", ALL_VARIANTS)
def test_log_equals_reference_on_synthetic_walks(variant: nr.Variant, kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    log = assert_parity(ts, bid, ask, H1, SPEC, variant)
    assert any(e[2] == "ENTRY" for e in log.events), "the walk must trade for the comparison to mean anything"


def test_the_walks_really_contain_every_event_they_are_chosen_for() -> None:
    seen: dict[nr.Variant, Counter[str]] = {v: Counter() for v in (HARD, CLOSE, HARD20, CLOSE20)}
    same_tick: dict[nr.Variant, set[tuple[str, str]]] = {v: set() for v in seen}
    for p in WALKS:
        kw: dict[str, Any] = p.values[0]  # type: ignore[assignment]
        ts, bid, ask = walk(**kw)
        for v in seen:
            log = nr.run(ts, ts, bid, ask, H1, SPEC, v)
            seen[v].update(reasons(log))
            seen[v]["PENDING"] += sum(1 for e in log.events if e[2] == "PENDING")
            same_tick[v] |= {(a[7], b[2] + ":" + b[7]) for a, b in itertools.pairwise(log.events) if a[0] == b[0] and a[2] == "EXIT"}
    for v, c in seen.items():
        stop = "EXIT:SL_EMERGENCY" if v.close_stop else "EXIT:SL"
        for need in ("PENDING", "ENTRY:TRIGGER", "EXIT:TP", stop, "CANCEL:REPLACED", "EXIT:END_OF_TEST", "SKIP:SKIPPED_OVERLAP",
                     "SKIP:SKIPPED_BEYOND_LEVEL"):
            assert c[need] > 0, (v, need)
        assert (c["EXIT:SL_CLOSE"] > 0) == v.close_stop
        assert (c["CANCEL:EXPIRED"] > 0) == (v.expiry is not None)
        assert ("TP", "ENTRY:TRIGGER") in same_tick[v]
        assert ("SL_CLOSE" if v.close_stop else "SL", "ENTRY:TRIGGER") in same_tick[v]
    assert sum(c["SKIP:SKIPPED_MARGIN"] for c in seen.values()) > 0


@pytest.mark.parametrize("variant", ALL_VARIANTS)
@pytest.mark.parametrize("kw", [{"seed": 5}, {"seed": 9}, {"seed": 21}])
def test_warm_up_data_blocks_entries_only(variant: nr.Variant, kw: dict[str, Any]) -> None:
    ts, bid, ask = walk(**kw)
    log = assert_parity(ts, bid, ask, H1, SPEC, variant, trade_from=len(ts) // 2)
    assert any(e[7] == "WARMUP_DATA" for e in log.events)
    assert any(e[2] == "ENTRY" for e in log.events)


@pytest.mark.parametrize("variant", ALL_VARIANTS)
@pytest.mark.parametrize("seed", [5, 9, 21])
def test_gaps_block_a_fixed_subset_of_ticks(variant: nr.Variant, seed: int) -> None:
    ts, bid, ask = walk(seed=seed)
    blocked: Callable[[int, int], bool] = lambda a, b: (b // 3_600_000) % 11 == 0  # noqa: E731
    log = assert_parity(ts, bid, ask, H1, SPEC, variant, in_gap=blocked)
    assert any(e[7] == "SKIPPED_BLOCKED:gap" for e in log.events)
    assert any(e[2] == "ENTRY" for e in log.events)


@pytest.mark.parametrize("variant", ALL_VARIANTS)
@pytest.mark.parametrize("seed", [5, 9, 21])
def test_three_digit_gold_like_instrument(variant: nr.Variant, seed: int) -> None:
    ts, bid5, _ = walk(seed=seed)
    bid = 1_500_000 + (bid5 - 110_000) * 15  # 3 digits: 0.001 per point, prices around 1 500.000
    ask = bid + 160
    log = assert_parity(ts, bid, ask, H1, GOLD, variant)
    assert len([e for e in log.events if e[2] == "ENTRY"]) >= 10


def test_a_lot_step_that_is_not_a_whole_number_of_units_is_refused() -> None:
    with pytest.raises(ValueError, match="whole number of units"):
        nn.make_instrument(nr.Spec(digits=5, contract_size=100.0, lot_step=0.001 / 3))


# --- scripted scenarios, one per rule and per reason string ------------------------------------------------------------


def scripted(bars: list[list[int]], spread: int = 2) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """50 filler bars, then the scripted bars (one list of bid ticks per bar, one second apart); ask = bid + spread."""
    ts_l: list[int] = []
    bid_l: list[int] = []
    for k, seq in enumerate([FILLER] * 50 + bars):
        for j, p in enumerate(seq):
            ts_l.append(BASE + k * H1 + j * 1000)
            bid_l.append(p)
    ts, bid = np.array(ts_l, dtype=np.int64), np.array(bid_l, dtype=np.int64)
    return ts, bid, bid + spread


def scripted_parity(bars: list[list[int]], variant: nr.Variant, spread: int = 2, spec: nr.Spec = SPEC, **kw: Any) -> nr.Log:
    ts, bid, ask = scripted(bars, spread)
    saved, nr.WARM_UP_BARS = nr.WARM_UP_BARS, SCRIPT_WARM_UP  # the strategy reads the module attribute at run time
    try:
        return assert_parity(ts, bid, ask, H1, spec, variant, **kw)
    finally:
        nr.WARM_UP_BARS = saved


def gap_at_tick(bars: list[list[int]], idx: int) -> Callable[[int, int], bool]:
    stamp = int(scripted(bars)[0][idx])
    return lambda _a, b: b == stamp


def kinds(log: nr.Log) -> list[tuple[str, str]]:
    return [(e[2], e[7]) for e in log.events]


STOP = {"hard": HARD, "close": CLOSE}
DIP = [1054, 1058, 1050, 1056, 1058]  # enters at 1060, dips to 1050 (< Lo 1052), closes at 1058 (> Lo)
CLOSE_BAR = [N1, N2, [1054, 1058, 1059, 1056, 1050], [1049, 1049, 1049]]  # the entry bar closes at 1050 <= Lo


@pytest.mark.parametrize("variant", ALL_VARIANTS)
def test_scripted_take_profit_fills_at_its_level_also_when_the_price_jumps_over_it(variant: nr.Variant) -> None:
    normal = scripted_parity([N1, N2, [1054, 1058, 1060, 1066, 1070, 1077, 1070]], variant)
    assert normal.events[-1][4] == 1076 and normal.events[-1][7] == "TP"
    jump = scripted_parity([N1, N2, [1054, 1058, 1060, 1090, 1091]], variant)
    assert jump.events[-1][4] == 1076 and jump.events[-1][7] == "TP", "bid 1090 jumped over the target: the fill is at the LEVEL"
    short = scripted_parity([M1, M2, [1046, 1042, 1040, 1030, 1020, 1024, 1030]], variant)
    assert short.events[-1][3:5] == ("S", 1024) and short.events[-1][7] == "TP"
    short_jump = scripted_parity([M1, M2, [1046, 1042, 1040, 1010, 1011]], variant)
    assert short_jump.events[-1][4] == 1024 and short_jump.events[-1][7] == "TP", "ask jumped under the target: fill at the level"


@pytest.mark.parametrize("variant", ALL_VARIANTS)
def test_scripted_stop_loss_gap_fills_at_the_tick_price(variant: nr.Variant) -> None:
    log = scripted_parity([N1, N2, [1054, 1058, 1060, 1030, 1031]], variant)
    assert log.events[-1][4] == 1030 and log.events[-1][7] == ("SL_EMERGENCY" if variant.close_stop else "SL")
    short = scripted_parity([M1, M2, [1046, 1042, 1040, 1070, 1071]], variant)
    assert short.events[-1][3:5] == ("S", 1072) and short.events[-1][7] == ("SL_EMERGENCY" if variant.close_stop else "SL")


def test_scripted_hard_stop_fires_on_a_dip_but_the_close_based_stop_waits_for_the_bar_close() -> None:
    hard = scripted_parity([N1, N2, DIP], HARD)
    assert [(e[2], e[7], e[4]) for e in hard.events[1:]] == [("ENTRY", "TRIGGER", 1060), ("EXIT", "SL", 1050)]
    close = scripted_parity([N1, N2, DIP], CLOSE)
    assert [(e[2], e[7]) for e in close.events[1:]] == [("ENTRY", "TRIGGER"), ("EXIT", "END_OF_TEST")]


@pytest.mark.parametrize("expiry", [None, 20])
def test_scripted_close_based_exit_on_the_first_tick_after_the_closing_bar(expiry: int | None) -> None:
    variant = nr.Variant(expiry, True)
    log = scripted_parity(CLOSE_BAR, variant)
    exit_ = log.events[-1]
    assert (exit_[0], exit_[4], exit_[7]) == (213, 1049, "SL_CLOSE")
    assert log.bars[52][11].split("+")[-1] == "XL"
    hard = scripted_parity(CLOSE_BAR, nr.Variant(expiry, False))
    assert hard.events[-1][7] == "SL" and hard.events[-1][0] == 212
    short = scripted_parity([M1, M2, [1046, 1042, 1040, 1041, 1049], [1050, 1050]], variant)
    assert (short.events[-1][3], short.events[-1][4], short.events[-1][7]) == ("S", 1052, "SL_CLOSE"), "a short closes at the ASK"
    assert short.bars[52][11].split("+")[-1] == "XS"


def test_scripted_emergency_stop_beats_the_close_based_exit_on_the_same_tick() -> None:
    log = scripted_parity([N1, N2, [1054, 1058, 1059, 1056, 1050], [1030, 1030]], CLOSE)
    assert (log.events[-1][0], log.events[-1][4], log.events[-1][7]) == (213, 1030, "SL_EMERGENCY")


def test_scripted_box_created_and_triggered_on_one_tick_and_disallowed_side() -> None:
    assert [(e[0], e[2]) for e in scripted_parity([N1, N2, [1058, 1059]], HARD).events[:2]] == [(208, "PENDING"), (208, "ENTRY")]
    assert kinds(scripted_parity([N1, N2, [1050, 1030, 1020, 1058, 1059]], HARD)) == [
        ("PENDING", "NR2"), ("ENTRY", "TRIGGER"), ("EXIT", "END_OF_TEST")]
    assert scripted_parity([M1, M2, [1046, 1060, 1070, 1042, 1040, 1039]], HARD).events[1][3] == "S"


@pytest.mark.parametrize("variant", [HARD20, HARD])
def test_scripted_pending_expiry_counts_closed_bars_and_unlimited_never_expires(variant: nr.Variant) -> None:
    spike = [1010, 1058, 1059]
    on_20th = scripted_parity([N1, N2, *[WIDE] * 19, spike], variant)
    assert ("ENTRY", "TRIGGER") in kinds(on_20th), "bars t+1..t+20 may still trigger"
    on_21st = scripted_parity([N1, N2, *[WIDE] * 20, spike], variant)
    if variant.expiry:
        assert kinds(on_21st) == [("PENDING", "NR2"), ("CANCEL", "EXPIRED")]
    else:
        assert ("ENTRY", "TRIGGER") in kinds(on_21st)


def test_scripted_new_setup_replaces_the_pending_box_but_a_running_setup_does_not() -> None:
    log = scripted_parity([N1, N2, BIG, N3, N4, [1033, 1034]], HARD)
    assert [(e[0], e[2], e[7]) for e in log.events] == [(208, "PENDING", "NR2"), (220, "CANCEL", "REPLACED"), (220, "PENDING", "NR2")]
    running = scripted_parity([N1, N2, [1050, 1054, 1050, 1052], [1052, 1056, 1052, 1054], [1054, 1056]], HARD)
    assert [b[11] for b in running.bars[51:54]] == ["NEW+AL", "SETUP", "SETUP"]


@pytest.mark.parametrize("variant", ALL_VARIANTS)
def test_scripted_blocking_gaps(variant: nr.Variant) -> None:
    seq = [N1, N2, WIDE, [1010, 1058, 1059]]
    after = scripted_parity(seq, variant, in_gap=gap_at_tick(seq, 212))
    assert kinds(after) == [("PENDING", "NR2"), ("CANCEL", "SKIPPED_BLOCKED:gap")]
    on_creation = scripted_parity(seq, variant, in_gap=gap_at_tick(seq, 208))
    assert [(e[0], e[2], e[7]) for e in on_creation.events] == [(208, "PENDING", "NR2"), (208, "CANCEL", "SKIPPED_BLOCKED:gap")]
    triple_seq = [N1, N2, BIG, N3, N4, [1033, 1034, 1020]]
    triple = scripted_parity(triple_seq, variant, in_gap=gap_at_tick(triple_seq, 220))
    assert [e[7] for e in triple.events] == ["NR2", "SKIPPED_BLOCKED:gap", "NR2", "SKIPPED_BLOCKED:gap"]
    held_seq = [N1, N2, [1054, 1058, 1060, 1030, 1031]]
    held = scripted_parity(held_seq, variant, in_gap=gap_at_tick(held_seq, 211))
    assert held.events[-1][2] == "EXIT", "a gap does not stop the exit of an open position"


def test_scripted_overlap_blocks_a_box_whose_left_edge_is_within_fifty_bars_of_the_last_entry() -> None:
    def second_box(pad: int) -> nr.Log:
        return scripted_parity([N1, N2, [1054, 1058, 1060, 1077], *[WIDE] * pad, [1070, 1073, 1070, 1072], [1072, 1074, 1071, 1073], [1073, 1076]], HARD)

    assert kinds(second_box(49))[-2:] == [("PENDING", "NR2"), ("SKIP", "SKIPPED_OVERLAP")]
    assert kinds(second_box(50))[-3:] == [("PENDING", "NR2"), ("ENTRY", "TRIGGER"), ("EXIT", "END_OF_TEST")]


@pytest.mark.parametrize("variant", [HARD, CLOSE])
def test_scripted_bar_close_then_protective_exit_then_entry_on_one_tick(variant: nr.Variant) -> None:
    bars = [N1, N2, [1054, 1058, 1060, 1062], *[[1058, 1070, 1058, 1064]] * 50, [1070, 1074, 1070, 1072], [1072, 1074, 1070, 1073], [1076, 1076]]
    log = scripted_parity(bars, variant)
    last_tick = [e for e in log.events if e[0] == 420]
    assert [(e[2], e[7]) for e in last_tick] == [("PENDING", "NR2"), ("EXIT", "TP"), ("ENTRY", "TRIGGER")]


@pytest.mark.parametrize("variant", [HARD, CLOSE])
def test_scripted_skip_reasons(variant: nr.Variant) -> None:
    warm = scripted_parity([N1, N2, [1054, 1058, 1060, 1077]], variant, trade_from=300)
    assert kinds(warm) == [("PENDING", "NR2"), ("SKIP", "WARMUP_DATA")]
    assert kinds(scripted_parity([N1, N2, [1054, 1058]], variant)) == [("PENDING", "NR2"), ("SKIP", "LAST_TICK")]
    beyond_tp = scripted_parity([N1, N2, [1054, 1080, 1081]], variant)
    assert kinds(beyond_tp) == [("PENDING", "NR2"), ("SKIP", "SKIPPED_BEYOND_LEVEL")]
    flat = [1052, 1052, 1052, 1052]
    box = scripted_parity([flat, flat, [1050, 1050, 1054]] if not variant.close_stop else [flat, flat, [1051, 1051, 1054]], variant)
    assert kinds(box)[:2] == ([("PENDING", "NR2"), ("ENTRY", "TRIGGER")] if variant.close_stop else [("PENDING", "NR2"), ("SKIP", "SKIPPED_BEYOND_LEVEL")])
    poor = scripted_parity([N1, N2, [1054, 1058, 1060]], variant, spec=nr.Spec(digits=5, contract_size=100_000.0, start_balance=5.0))
    assert kinds(poor) == [("PENDING", "NR2"), ("SKIP", "SKIPPED_SIZE")]
    tight = scripted_parity([N1, N2, [1054, 1058, 1060]], variant, spec=nr.Spec(digits=5, contract_size=100_000.0, leverage=0.001))
    assert kinds(tight) == [("PENDING", "NR2"), ("SKIP", "SKIPPED_MARGIN")]


@pytest.mark.parametrize("variant", [HARD, CLOSE])
def test_scripted_open_position_is_closed_on_the_last_tick(variant: nr.Variant) -> None:
    log = scripted_parity([N1, N2, [1054, 1058, 1060, 1062]], variant)
    assert (log.events[-1][2], log.events[-1][7]) == ("EXIT", "END_OF_TEST") and log.events[-1][4] == 1062
    short = scripted_parity([M1, M2, [1046, 1042, 1040, 1038]], variant)
    assert short.events[-1][7] == "END_OF_TEST" and short.events[-1][4] == 1040, "a short is closed at the ask"


# --- real data ----------------------------------------------------------------------------------------------------


def _month(month: str) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    path = DATA / "curated" / "exness" / "EURUSD" / f"{month}.parquet"
    if not path.exists():
        pytest.skip(f"missing {path}")
    t = pq.read_table(path, columns=["ts", "bid_i", "ask_i"])
    return (t.column("ts").cast(pa.int64()).to_numpy().astype(np.int64), t.column("bid_i").to_numpy().astype(np.int64),
            t.column("ask_i").to_numpy().astype(np.int64))


@pytest.mark.parametrize("variant", [pytest.param(HARD20, id="hard-20"), pytest.param(CLOSE20, id="close-20")])
def test_real_eurusd_m15_september_warm_up_and_october_test_month(variant: nr.Variant) -> None:
    gaps = DATA / "reports" / "gaps_catalog.json"
    if not gaps.exists():
        pytest.skip(f"missing {gaps}")
    from vektorix.backtest.data_policy import GapIndex

    in_gap = GapIndex.from_catalog(json.loads(gaps.read_text(encoding="utf-8")), "EURUSD").in_gap
    t9, b9, a9 = _month("2017-09")
    t10, b10, a10 = _month("2017-10")
    ts, bid, ask = np.concatenate([t9, t10]), np.concatenate([b9, b10]), np.concatenate([a9, a10])
    spec = nr.Spec(digits=5, contract_size=100_000.0)
    want = nr.run(ts, ts, bid, ask, M15, spec, variant, trade_from=len(t9), in_gap=in_gap)
    assert any(e[2] == "ENTRY" for e in want.events), "the month must trade for the comparison to mean anything"
    started = time.perf_counter()
    got = nn.run(ts, ts, bid, ask, M15, spec, variant, trade_from=len(t9), in_gap=in_gap)
    print(f"nautilus replay of {len(ts)} ticks took {time.perf_counter() - started:.0f} s")  # timing only
    assert got.events == want.events, first_difference(got, want)
    assert not first_difference(got, want)


# --- costs (SS-50) and the stop that is already in the market (SS-49) ---------------------------------------------------------


def cost_parity(case: str, seed: int, variant: nr.Variant) -> nr.Log:
    ts, bid, ask, spec, costs = cost_case(case, seed)
    want = nr.run(ts, ts, bid, ask, H1, spec, variant, costs=costs)
    got = nn.run(ts, ts, bid, ask, H1, spec, variant, costs=costs)
    assert got.events == want.events, first_difference(got, want)
    assert not first_difference(got, want)
    assert len(got.costs) == len(want.costs) and want.costs
    for g, w in zip(got.costs, want.costs, strict=True):
        assert g[:4] == w[:4] and abs(g[4] - w[4]) <= 1e-9 and abs(g[5] - w[5]) <= 1e-9, (g, w)
    return want


@pytest.mark.parametrize("variant", [HARD, CLOSE20], ids=["hard-inf", "close-20"])
@pytest.mark.parametrize("seed", [5, 21])
@pytest.mark.parametrize("case", list(COST_CASES))
def test_costs_log_equals_reference(case: str, seed: int, variant: nr.Variant) -> None:
    log = cost_parity(case, seed, variant)
    assert any(r[1] != 0 for r in log.costs) and any(e[2] == "ENTRY" for e in log.events)


@pytest.mark.parametrize("variant", [HARD, CLOSE])
def test_zero_costs_equal_no_costs_in_nautilus(variant: nr.Variant) -> None:
    ts, bid, ask = walk(seed=5)
    plain = nn.run(ts, ts, bid, ask, H1, SPEC, variant)
    zero = nn.run(ts, ts, bid, ask, H1, SPEC, variant, costs=cst.ZERO)
    want = nr.run(ts, ts, bid, ask, H1, SPEC, variant)
    assert plain.events == zero.events == want.events and plain.bars == zero.bars
    assert plain.costs == zero.costs == want.costs and plain.costs and all(r[1:] == (0, 0, 0, 0.0, 0.0) for r in plain.costs)


@pytest.mark.parametrize("case", list(SS49_CASES))
def test_a_stop_already_reached_on_the_entry_tick_is_a_skip_in_both_engines(case: str) -> None:
    variant, reached, further, spread, side, fill, stop, tgt = SS49_CASES[case]
    skipped = scripted_parity(reached, variant, spread=spread)  # asserts nautilus == reference, row for row
    assert [(e[2], e[7]) for e in skipped.events] == [("PENDING", "NR2"), ("SKIP", "SKIPPED_BEYOND_LEVEL")]
    assert (skipped.events[1][0], skipped.events[1][2:9]) == (208, ("SKIP", side, fill, stop, 0, "SKIPPED_BEYOND_LEVEL", tgt))
    assert not skipped.costs
    entered = scripted_parity(further, variant, spread=spread)  # the engine accepts the stop order now
    assert [(e[2], e[7]) for e in entered.events[1:]] == [("ENTRY", "TRIGGER"), ("EXIT", "END_OF_TEST")]
    assert entered.events[1][3] == side and entered.events[1][5] == stop


# --- data policy (SS-39): a refused trigger leaves the box pending; Nautilus must write the reference's log ---------------


def flags_at(bars: list[list[int]], codes: dict[int, int]) -> np.ndarray:
    arr = np.zeros(len(scripted(bars)[0]), dtype=np.uint8)
    for idx, code in codes.items():
        arr[idx] = code
    return arr


POL_BARS = [N1, N2, [1054, 1058, 1060, 1066, 1070, 1077, 1070]]  # creation tick 208, trigger 209, TP at 213


@pytest.mark.parametrize("variant", ALL_VARIANTS)
def test_policy_none_and_all_zero_equal_the_run_without_the_parameter(variant: nr.Variant) -> None:
    ts, bid, ask = walk(seed=5)
    base = nn.run(ts, ts, bid, ask, H1, SPEC, variant)
    assert base.events == nn.run(ts, ts, bid, ask, H1, SPEC, variant, blocked=None).events
    zero = nn.run(ts, ts, bid, ask, H1, SPEC, variant, blocked=np.zeros(len(ts), dtype=np.uint8))
    assert (zero.events, zero.bars, zero.costs) == (base.events, base.bars, base.costs)
    assert_parity(ts, bid, ask, H1, SPEC, variant, blocked=np.zeros(len(ts), dtype=np.uint8))


@pytest.mark.parametrize("variant", ALL_VARIANTS)
def test_policy_scripted_refusal_keeps_the_box_and_codes_map_to_texts(variant: nr.Variant) -> None:
    log = scripted_parity(POL_BARS, variant, blocked=flags_at(POL_BARS, {209: 1, 210: 2, 211: 3}))
    assert [(e[0], e[2], e[7]) for e in log.events[:5]] == [
        (208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P1"), (210, "SKIP", "SKIPPED_BLOCKED:P2"),
        (211, "SKIP", "SKIPPED_BLOCKED:P3"), (212, "ENTRY", "TRIGGER")]
    assert log.events[1][3:7] == ("L", 1060, log.events[1][5], 0)
    creation = [N1, N2, [1058, 1059, 1059]]
    on_creation = scripted_parity(creation, variant, blocked=flags_at(creation, {208: 3}))
    assert [(e[0], e[2], e[7]) for e in on_creation.events[:3]] == [(208, "PENDING", "NR2"), (208, "SKIP", "SKIPPED_BLOCKED:P3"), (209, "ENTRY", "TRIGGER")]


@pytest.mark.parametrize("variant", ALL_VARIANTS)
def test_policy_one_skip_per_box_and_code_and_a_replaced_box_logs_again(variant: nr.Variant) -> None:
    same = scripted_parity(POL_BARS, variant, blocked=flags_at(POL_BARS, {209: 1, 210: 1, 211: 1}))
    assert [(e[0], e[2], e[7]) for e in same.events[:3]] == [(208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P1"), (212, "ENTRY", "TRIGGER")]
    mixed = scripted_parity(POL_BARS, variant, blocked=flags_at(POL_BARS, {209: 1, 210: 2, 211: 2, 212: 1}))
    assert [(e[0], e[2], e[7]) for e in mixed.events[:4]] == [
        (208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P1"), (210, "SKIP", "SKIPPED_BLOCKED:P2"), (213, "SKIP", "SKIPPED_BEYOND_LEVEL")]
    bars = [N1, N2, [1054, 1058, 1040], BIG, N3, N4, [1033, 1029, 1028, 1027]]
    flags = np.zeros(len(scripted(bars)[0]), dtype=np.uint8)
    flags[209:] = 2
    again = scripted_parity(bars, HARD, blocked=flags)
    assert [e[7] for e in again.events] == ["NR2", "SKIPPED_BLOCKED:P2", "REPLACED", "NR2", "SKIPPED_BLOCKED:P2", "LAST_TICK"]


def test_policy_scripted_lifetime_replacement_and_gap() -> None:
    spike = [N1, N2, *[WIDE] * 19, [1010, 1058, 1059], WIDE]
    expired = scripted_parity(spike, HARD20, blocked=flags_at(spike, {285: 1, 286: 1}))
    assert [(e[0], e[2], e[7]) for e in expired.events] == [
        (208, "PENDING", "NR2"), (285, "SKIP", "SKIPPED_BLOCKED:P1"), (287, "CANCEL", "EXPIRED")]
    replaced_bars = [N1, N2, [1054, 1058, 1040], BIG, N3, N4, [1033, 1034]]
    replaced = scripted_parity(replaced_bars, HARD, blocked=flags_at(replaced_bars, {209: 2}))
    assert [e[7] for e in replaced.events[:4]] == ["NR2", "SKIPPED_BLOCKED:P2", "REPLACED", "NR2"]
    gap_bars = [N1, N2, [1054, 1058, 1040, 1041, 1058, 1059]]
    gapped = scripted_parity(gap_bars, HARD, blocked=flags_at(gap_bars, {209: 1, 212: 1}), in_gap=gap_at_tick(gap_bars, 211))
    assert [(e[0], e[2], e[7]) for e in gapped.events] == [(208, "PENDING", "NR2"), (209, "SKIP", "SKIPPED_BLOCKED:P1"),
                                                           (211, "CANCEL", "SKIPPED_BLOCKED:gap")]
    order_bars = [N1, N2, WIDE, [1010, 1058, 1059]]
    gap_first = scripted_parity(order_bars, HARD, blocked=flags_at(order_bars, {213: 1}), in_gap=gap_at_tick(order_bars, 213))
    assert [(e[0], e[2], e[7]) for e in gap_first.events] == [(208, "PENDING", "NR2"), (213, "CANCEL", "SKIPPED_BLOCKED:gap")]
    warm = [N1, N2, [1054, 1058, 1060, 1077]]
    assert kinds(scripted_parity(warm, HARD, trade_from=300, blocked=flags_at(warm, {209: 1, 210: 1, 211: 1}))) == [
        ("PENDING", "NR2"), ("SKIP", "WARMUP_DATA")]
    last = [N1, N2, [1054, 1058]]
    assert kinds(scripted_parity(last, HARD, blocked=flags_at(last, {209: 1}))) == [("PENDING", "NR2"), ("SKIP", "LAST_TICK")]
    beyond = [N1, N2, [1054, 1080, 1081, 1081]]
    assert [e[7] for e in scripted_parity(beyond, HARD, blocked=flags_at(beyond, {209: 2})).events] == [
        "NR2", "SKIPPED_BLOCKED:P2", "SKIPPED_BEYOND_LEVEL"]


@pytest.mark.parametrize("variant", [HARD, CLOSE], ids=["hard", "close"])
def test_policy_scripted_exits_are_never_blocked(variant: nr.Variant) -> None:
    cases = {
        "sl": ([N1, N2, [1054, 1058, 1060, 1030, 1031]], 209),
        "tp": (POL_BARS, 209),
        "end": ([N1, N2, [1054, 1058, 1060, 1062]], 209),
        "close": ([N1, N2, [1054, 1058, 1059, 1056, 1050], [1049, 1049, 1049]], 209),
        "short": ([M1, M2, [1046, 1042, 1040, 1030, 1020, 1024, 1030]], 210),
    }
    for name, (bars, entry_tick) in cases.items():
        plain = scripted_parity(bars, variant)
        flags = np.full(len(scripted(bars)[0]), 3, dtype=np.uint8)
        flags[entry_tick] = 0
        flagged = scripted_parity(bars, variant, blocked=flags)
        assert (flagged.events, flagged.bars, flagged.costs) == (plain.events, plain.bars, plain.costs), name
        assert any(e[2] == "EXIT" for e in flagged.events), name


@pytest.mark.parametrize("variant", ALL_VARIANTS)
@pytest.mark.parametrize("seed", [5, 9, 21])
def test_policy_random_blocked_array_log_equals_reference(variant: nr.Variant, seed: int) -> None:
    ts, bid, ask = walk(seed=seed)
    rng = np.random.default_rng(seed + 100)
    flags = np.where(rng.random(len(ts)) < 0.45, rng.integers(1, 4, len(ts)), 0).astype(np.uint8)
    log = assert_parity(ts, bid, ask, H1, SPEC, variant, blocked=flags)
    refused = [e for e in log.events if e[7].startswith("SKIPPED_BLOCKED:P")]
    entries = [e for e in log.events if e[2] == "ENTRY"]
    assert len({e[9:] for e in refused}) >= 3 and len(entries) >= 3, (len(refused), len(entries))
    assert len({(e[9:], e[7]) for e in refused}) == len(refused), "at most one row per box and code"
    assert all(e[7] == f"SKIPPED_BLOCKED:P{flags[e[0]]}" for e in refused) and all(flags[e[0]] == 0 for e in entries)


# --- chunked feeding (``nautilus_feed.run_chunked``): the log must not depend on the chunk size --------------------------


def log_key(log: nr.Log) -> tuple[str, str, str]:
    """Exact comparison including NaN and float bits (``repr`` of every row)."""
    return repr(log.events), repr(log.bars), repr(log.costs)


@pytest.mark.parametrize("variant", [HARD, CLOSE20], ids=["hard-inf", "close-20"])
@pytest.mark.parametrize("seed", [5, 21])
def test_chunk_size_does_not_change_the_log_also_with_costs_and_a_blocked_array(variant: nr.Variant, seed: int) -> None:
    ts, bid, ask, spec, costs = cost_case("fx-ss06a", seed)
    rng = np.random.default_rng(seed + 100)
    flags = np.where(rng.random(len(ts)) < 0.45, rng.integers(1, 4, len(ts)), 0).astype(np.uint8)
    cases: dict[str, dict[str, Any]] = {"plain": {}, "costs": {"costs": costs}, "blocked": {"blocked": flags}, "both": {"costs": costs, "blocked": flags}}
    for label, kw in cases.items():
        base = nn.run(ts, ts, bid, ask, H1, spec, variant, **kw)  # default chunk: every tick of the walk in one chunk
        assert any(e[2] == "ENTRY" for e in base.events), label
        if "costs" in kw:
            assert any(r[1] != 0 for r in base.costs), label
        if "blocked" in kw:
            assert any(e[7].startswith("SKIPPED_BLOCKED:P") for e in base.events), label
        for chunk in (997, 10_000):
            assert log_key(nn.run(ts, ts, bid, ask, H1, spec, variant, chunk_ticks=chunk, **kw)) == log_key(base), (label, chunk)
        want = nr.run(ts, ts, bid, ask, H1, spec, variant, **kw)
        assert base.events == want.events, (label, first_difference(base, want))  # and the chunked log is still the reference's


def test_chunk_ticks_must_be_positive() -> None:
    ts, bid, ask = walk(bars=60)
    with pytest.raises(ValueError, match="chunk_ticks"):
        nn.run(ts, ts, bid, ask, H1, SPEC, HARD, chunk_ticks=0)
