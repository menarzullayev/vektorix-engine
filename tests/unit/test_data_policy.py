"""Tests for entry gating: in_gap, policy_allows, block reason (spec 7.6). Synthetic gap records."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from vektorix.adapters.market_data.exness_ingest import (
    F_CROSSED,
    F_DUPLICATE,
    F_HOLIDAY_WINDOW,
    F_JUMP_OUTLIER,
    F_SPREAD_OUTLIER,
)
from vektorix.backtest import data_policy
from vektorix.backtest.data_policy import (
    NON_CAUSAL_POLICIES,
    GapIndex,
    entry_block_reason,
    policy_allows,
)

H = 3_600_000
SYM = "EURUSD"
ALL_KINDS = [
    "SOURCE_GAP",
    "INSTRUMENT_GAP",
    "HOLIDAY_CANDIDATE",
    "WEEKEND",
    "DAILY_BREAK",
    "HOLIDAY_CLOSURE",
    "MICRO_GAP",
]
BLOCKING = {"SOURCE_GAP", "INSTRUMENT_GAP", "HOLIDAY_CANDIDATE"}


def rec(kind: str, start: int, end: int, symbol: str = SYM) -> dict[str, Any]:
    return {"symbol": symbol, "kind": kind, "start_ms": start, "end_ms": end}


def idx(*records: dict[str, Any], symbol: str = SYM) -> GapIndex:
    return GapIndex(records, symbol)


EMPTY = idx()


# --- in_gap: kinds ------------------------------------------------------------------------


@pytest.mark.parametrize("kind", ALL_KINDS)
def test_in_gap_by_kind(kind: str) -> None:
    g = idx(rec(kind, 1_000, 5_000))
    # consecutive ticks exactly spanning the gap, as the catalogue is built
    assert g.in_gap(1_000, 5_000) is (kind in BLOCKING)


def test_three_blocking_four_not() -> None:
    assert len(BLOCKING) == 3
    assert len(set(ALL_KINDS) - BLOCKING) == 4


# --- in_gap: boundaries (gap is (start, end], tick interval is (ts_prev, ts_k]) --------------


def test_gap_ending_exactly_at_prev_does_not_block() -> None:
    g = idx(rec("SOURCE_GAP", 1_000, 5_000))
    assert g.in_gap(5_000, 6_000) is False


def test_gap_starting_exactly_at_tick_does_not_block() -> None:
    g = idx(rec("SOURCE_GAP", 5_000, 9_000))
    assert g.in_gap(4_000, 5_000) is False


def test_gap_strictly_inside_interval_blocks() -> None:
    g = idx(rec("SOURCE_GAP", 2_000, 3_000))
    assert g.in_gap(1_000, 4_000) is True


def test_gap_strictly_outside_interval_does_not_block() -> None:
    g = idx(rec("SOURCE_GAP", 10_000, 20_000))
    assert g.in_gap(1_000, 4_000) is False
    assert g.in_gap(30_000, 40_000) is False


def test_tick_right_after_gap_blocks_and_next_tick_does_not() -> None:
    g = idx(rec("INSTRUMENT_GAP", 1_000, 5_000))
    assert g.in_gap(1_000, 5_000) is True
    assert g.in_gap(5_000, 5_100) is False


def test_one_ms_overlap_blocks() -> None:
    g = idx(rec("SOURCE_GAP", 1_000, 5_000))
    assert g.in_gap(4_999, 6_000) is True
    assert g.in_gap(5_000, 6_000) is False
    assert g.in_gap(0, 1_001) is True
    assert g.in_gap(0, 1_000) is False


def test_empty_or_reversed_interval_never_blocks() -> None:
    g = idx(rec("SOURCE_GAP", 1_000, 5_000))
    assert g.in_gap(3_000, 3_000) is False
    assert g.in_gap(4_000, 2_000) is False


def test_overlapping_records_and_long_record_before_short_one() -> None:
    # a long gap that starts early must still be found after a short later record
    g = idx(rec("SOURCE_GAP", 0, 100_000), rec("MICRO_GAP", 10_000, 10_500))
    assert g.in_gap(50_000, 60_000) is True


def test_non_blocking_kind_does_not_mask_blocking_kind() -> None:
    g = idx(rec("WEEKEND", 0, 100_000), rec("SOURCE_GAP", 40_000, 50_000))
    assert g.in_gap(45_000, 46_000) is True
    assert g.in_gap(60_000, 70_000) is False


def test_other_symbol_gap_never_blocks() -> None:
    g = idx(rec("SOURCE_GAP", 1_000, 5_000, symbol="GBPUSD"))
    assert g.in_gap(1_000, 5_000) is False
    assert g.in_p3_buffer(3_000) is False
    other = idx(rec("SOURCE_GAP", 1_000, 5_000, symbol="GBPUSD"), symbol="GBPUSD")
    assert other.in_gap(1_000, 5_000) is True


# --- policy_allows: truth table -----------------------------------------------------------

JUMP, HOL, SPR = F_JUMP_OUTLIER, F_HOLIDAY_WINDOW, F_SPREAD_OUTLIER


def row(p1: bool, p2: bool, p3: bool) -> dict[str, bool]:
    return {"P0": True, "P1": p1, "P2": p2, "P3": p3}


# (flags, {policy: allowed})
TRUTH = [
    (0, row(True, True, True)),
    (JUMP, row(False, False, False)),
    (HOL, row(False, False, False)),
    (SPR, row(True, False, False)),
    (JUMP | HOL, row(False, False, False)),
    (JUMP | SPR, row(False, False, False)),
    (HOL | SPR, row(False, False, False)),
    (JUMP | HOL | SPR, row(False, False, False)),
]


@pytest.mark.parametrize(("flags", "expected"), TRUTH)
def test_policy_truth_table(flags: int, expected: dict[str, bool]) -> None:
    for policy, allowed in expected.items():
        assert policy_allows(policy, flags, 0, EMPTY) is allowed, (policy, flags)


def test_p2_does_not_block_on_duplicate_only() -> None:
    for policy in ("P0", "P1", "P2", "P3"):
        assert policy_allows(policy, F_DUPLICATE, 0, EMPTY) is True
        assert policy_allows(policy, F_CROSSED, 0, EMPTY) is True


def test_policy_ignores_unrelated_bits_next_to_blocking_bit() -> None:
    assert policy_allows("P1", F_DUPLICATE | F_JUMP_OUTLIER, 0, EMPTY) is False


def test_policy_allows_does_not_check_gaps() -> None:
    g = idx(rec("SOURCE_GAP", 0, 10 * H))
    assert policy_allows("P0", 0, 10 * H, g) is True
    assert policy_allows("P2", 0, 10 * H, g) is True


def test_unknown_policy_raises() -> None:
    for bad in ("P4", "p0", "", "P"):
        with pytest.raises(ValueError, match="unknown policy"):
            policy_allows(bad, 0, 0, EMPTY)
        with pytest.raises(ValueError, match="unknown policy"):
            entry_block_reason(bad, 0, 0, 1, EMPTY)


def test_p3_is_declared_non_causal() -> None:
    assert frozenset({"P3"}) == NON_CAUSAL_POLICIES
    assert "NON_CAUSAL" in (data_policy.__doc__ or "")


# --- P3 buffer ----------------------------------------------------------------------------

START, END = 100 * H, 103 * H  # 3 h gap


@pytest.mark.parametrize("kind", ["SOURCE_GAP", "INSTRUMENT_GAP"])
def test_p3_buffer_edges(kind: str) -> None:
    g = idx(rec(kind, START, END))
    lo, hi = START - H, END + H
    assert policy_allows("P3", 0, lo, g) is False  # exactly -1 h: inside (closed)
    assert policy_allows("P3", 0, lo - 1, g) is True  # one ms outside
    assert policy_allows("P3", 0, hi, g) is False  # exactly +1 h: inside (closed)
    assert policy_allows("P3", 0, hi + 1, g) is True  # one ms outside
    assert policy_allows("P3", 0, (START + END) // 2, g) is False  # inside the gap itself


def test_p3_buffer_is_ignored_by_lower_policies() -> None:
    g = idx(rec("SOURCE_GAP", START, END))
    for policy in ("P0", "P1", "P2"):
        assert policy_allows(policy, 0, START - H, g) is True


def test_p3_ignores_gap_shorter_than_one_hour() -> None:
    g = idx(rec("SOURCE_GAP", START, START + H - 1))
    assert policy_allows("P3", 0, START - 10, g) is True
    assert policy_allows("P3", 0, START + H, g) is True


def test_p3_one_hour_gap_exactly_counts() -> None:
    g = idx(rec("SOURCE_GAP", START, START + H))
    assert policy_allows("P3", 0, START - H, g) is False


@pytest.mark.parametrize("kind", ["WEEKEND", "DAILY_BREAK", "HOLIDAY_CLOSURE", "MICRO_GAP", "HOLIDAY_CANDIDATE"])
def test_p3_ignores_other_kinds(kind: str) -> None:
    g = idx(rec(kind, START, END))
    assert policy_allows("P3", 0, START - 1, g) is True
    assert policy_allows("P3", 0, END + 1, g) is True


def test_p3_other_symbol_ignored() -> None:
    g = idx(rec("SOURCE_GAP", START, END, symbol="XAUUSD"))
    assert policy_allows("P3", 0, START - 1, g) is True


def test_p3_long_gap_before_short_gap_still_found() -> None:
    g = idx(rec("SOURCE_GAP", 0, 50 * H), rec("INSTRUMENT_GAP", 10 * H, 12 * H))
    assert policy_allows("P3", 0, 40 * H, g) is False


# --- reason ordering ----------------------------------------------------------------------


def test_reason_none_when_allowed() -> None:
    for policy in ("P0", "P1", "P2", "P3"):
        assert entry_block_reason(policy, 0, 0, 1, EMPTY) is None


def test_reason_gap_applies_to_every_policy_and_wins() -> None:
    g = idx(rec("SOURCE_GAP", START, END))
    flags = JUMP | SPR
    for policy in ("P0", "P1", "P2", "P3"):
        assert entry_block_reason(policy, flags, START, END, g) == "gap"


def test_reason_first_applicable_policy_level() -> None:
    assert entry_block_reason("P0", JUMP | SPR, 0, 1, EMPTY) is None
    assert entry_block_reason("P1", JUMP, 0, 1, EMPTY) == "P1"
    assert entry_block_reason("P1", SPR, 0, 1, EMPTY) is None
    assert entry_block_reason("P2", JUMP | SPR, 0, 1, EMPTY) == "P1"
    assert entry_block_reason("P2", HOL, 0, 1, EMPTY) == "P1"
    assert entry_block_reason("P2", SPR, 0, 1, EMPTY) == "P2"
    assert entry_block_reason("P3", SPR, 0, 1, EMPTY) == "P2"


def test_reason_p3_only_from_buffer_and_after_p1_p2() -> None:
    g = idx(rec("SOURCE_GAP", START, END))
    t = START - H
    assert entry_block_reason("P3", 0, t - 10, t, g) == "P3"
    assert entry_block_reason("P3", JUMP, t - 10, t, g) == "P1"
    assert entry_block_reason("P3", SPR, t - 10, t, g) == "P2"
    assert entry_block_reason("P2", 0, t - 10, t, g) is None


def test_reason_consistent_with_policy_allows() -> None:
    g = idx(rec("SOURCE_GAP", START, END))
    for policy in ("P0", "P1", "P2", "P3"):
        for flags, _ in TRUTH:
            for t in (START - H - 1, START - H, START, END + H, END + H + 1):
                reason = entry_block_reason(policy, flags, t - 1, t, g)
                assert (reason is None) == policy_allows(policy, flags, t, g)


# --- integration: real catalogue (structural facts only) ----------------------------------

CATALOG = Path(__file__).resolve().parents[4] / "data" / "reports" / "gaps_catalog.json"


@pytest.mark.skipif(not CATALOG.is_file(), reason="real gaps_catalog.json not available")
def test_real_catalogue_structure_and_known_source_gap_blocks() -> None:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    gaps = catalog["gaps"]
    counts: dict[str, int] = {}
    for g in gaps:
        counts[g["kind"]] = counts.get(g["kind"], 0) + 1
    assert set(counts) == set(ALL_KINDS)
    assert all(n > 0 for n in counts.values())

    source = next(g for g in gaps if g["kind"] == "SOURCE_GAP")
    index = GapIndex.from_catalog(catalog, source["symbol"])
    # the first tick after the gap (end_ms) follows the last tick before it (start_ms)
    assert index.in_gap(source["start_ms"], source["end_ms"]) is True
    assert entry_block_reason("P0", 0, source["start_ms"], source["end_ms"], index) == "gap"
    # the following tick is not "in gap" because of this record
    assert index.in_gap(source["end_ms"], source["end_ms"] + 1) is False
