"""Data-layer entry gating: ``in_gap`` and ``policy_allows`` (STRATEGY_SPECIFICATIONS 7.6, D-059).

Both functions decide only whether a NEW ENTRY order is allowed on a tick. Exits (SL, TP,
strategy exits) are never blocked by anything in this module.

Gap record semantics (verified, not assumed)
--------------------------------------------
``scripts/exness_gaps.py`` (``file_gaps``) builds each record from ``np.diff(ts) > 5 min`` as
``Gap(symbol, ts[i], ts[i + 1])``: ``start_ms`` is the LAST tick BEFORE the gap and ``end_ms``
is the FIRST tick AFTER it, so a catalogued gap is exactly the interval between two
consecutive ticks. Therefore the gap is treated as the half-open interval ``(start_ms, end_ms]``,
the same shape as the tick interval ``(ts_prev, ts_k]``. Two such intervals intersect iff
``start_ms < ts_k and ts_prev < end_ms``. Consequences: a gap that ends exactly at ``ts_prev`` or
starts exactly at ``ts_k`` does NOT block tick k; the tick right after a catalogued gap does.
Known limit: the catalogue is built per monthly file, so a gap straddling a file boundary is not
catalogued and cannot be detected here.

Policies
--------
P0 never blocks. P1 blocks on ``jump_outlier`` or ``holiday_window``. P2 = P1 or
``spread_outlier``. P3 = P2 or the tick time lies inside ``[start_ms - 1h, end_ms + 1h]`` of a
SOURCE_GAP / INSTRUMENT_GAP record lasting >= 1 hour.

P3 is NON_CAUSAL: its pre-gap buffer looks one hour AHEAD of a gap, i.e. it uses future data and
cannot be applied in live trading. It is a data-quality sensitivity view only (SS-40) and must
never feed headline metrics. See ``NON_CAUSAL_POLICIES``.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections.abc import Iterable, Mapping
from itertools import accumulate
from typing import Any

import numpy as np

from vektorix.adapters.market_data.exness_ingest import (
    F_HOLIDAY_WINDOW,
    F_JUMP_OUTLIER,
    F_SPREAD_OUTLIER,
)

MS_HOUR = 3_600_000

KIND_SOURCE_GAP = "SOURCE_GAP"
KIND_INSTRUMENT_GAP = "INSTRUMENT_GAP"
KIND_HOLIDAY_CANDIDATE = "HOLIDAY_CANDIDATE"
KIND_SOURCE_TRUNCATION = "SOURCE_TRUNCATION"  # catalogue v3 (D-104, ``gap_truncation``): handled exactly like SOURCE_GAP

#: Kinds for which ``in_gap`` is TRUE. WEEKEND, DAILY_BREAK, HOLIDAY_CLOSURE, MICRO_GAP are not.
BLOCKING_GAP_KINDS = frozenset({KIND_SOURCE_GAP, KIND_INSTRUMENT_GAP, KIND_HOLIDAY_CANDIDATE, KIND_SOURCE_TRUNCATION})
#: Kinds that open a P3 buffer (when also lasting >= P3_MIN_GAP_MS).
P3_GAP_KINDS = frozenset({KIND_SOURCE_GAP, KIND_INSTRUMENT_GAP, KIND_SOURCE_TRUNCATION})

P3_BUFFER_MS = MS_HOUR
P3_MIN_GAP_MS = MS_HOUR

POLICIES = ("P0", "P1", "P2", "P3")
#: Policies whose result depends on future data and so cannot run live.
NON_CAUSAL_POLICIES = frozenset({"P3"})

REASON_GAP = "gap"
_P1_MASK = F_JUMP_OUTLIER | F_HOLIDAY_WINDOW
_POLICY_RANK = {name: rank for rank, name in enumerate(POLICIES)}


def _check_policy(policy: str) -> int:
    try:
        return _POLICY_RANK[policy]
    except KeyError:
        raise ValueError(f"unknown policy {policy!r}; expected one of {POLICIES}") from None


class _IntervalIndex:
    """Sorted intervals with a running maximum of ``end`` for O(log n) overlap queries."""

    def __init__(self, intervals: Iterable[tuple[int, int]]) -> None:
        ordered = sorted(intervals)
        self._starts = [s for s, _ in ordered]
        self._max_end = list(accumulate((e for _, e in ordered), max))

    def any_start_before_and_end_after(self, start_lt: int, end_gt: int) -> bool:
        """True if some interval has ``start < start_lt`` and ``end > end_gt``."""
        n = bisect_left(self._starts, start_lt)
        return n > 0 and self._max_end[n - 1] > end_gt

    def any_start_at_or_before_and_end_at_or_after(self, start_le: int, end_ge: int) -> bool:
        """True if some interval has ``start <= start_le`` and ``end >= end_ge``."""
        n = bisect_right(self._starts, start_le)
        return n > 0 and self._max_end[n - 1] >= end_ge


class GapIndex:
    """Gap lookup for ONE symbol, built once from catalogue records."""

    def __init__(self, records: Iterable[Mapping[str, Any]], symbol: str) -> None:
        self.symbol = symbol
        blocking: list[tuple[int, int]] = []
        buffers: list[tuple[int, int]] = []
        for rec in records:
            if rec["symbol"] != symbol:
                continue
            start, end, kind = int(rec["start_ms"]), int(rec["end_ms"]), rec["kind"]
            if kind in BLOCKING_GAP_KINDS:
                blocking.append((start, end))
            if kind in P3_GAP_KINDS and end - start >= P3_MIN_GAP_MS:
                buffers.append((start - P3_BUFFER_MS, end + P3_BUFFER_MS))
        self._blocking = _IntervalIndex(blocking)
        self._buffers = _IntervalIndex(buffers)
        self._buffer_list = sorted(buffers)

    @classmethod
    def from_catalog(cls, catalog: Mapping[str, Any], symbol: str) -> GapIndex:
        """Build from a parsed ``gaps_catalog.json`` (uses its ``gaps`` list)."""
        return cls(catalog["gaps"], symbol)

    def in_gap(self, ts_prev_ms: int, ts_ms: int) -> bool:
        """TRUE if ``(ts_prev_ms, ts_ms]`` intersects a blocking gap ``(start_ms, end_ms]``."""
        if ts_ms <= ts_prev_ms:
            return False
        return self._blocking.any_start_before_and_end_after(ts_ms, ts_prev_ms)

    def p3_buffer_mask(self, ts_ms: np.ndarray) -> np.ndarray:
        """``in_p3_buffer`` for a sorted or unsorted array of tick times (boolean array)."""
        out = np.zeros(len(ts_ms), dtype=bool)
        for start, end in self._buffer_list:
            out |= (ts_ms >= start) & (ts_ms <= end)
        return out

    def in_p3_buffer(self, ts_ms: int) -> bool:
        """TRUE if ``ts_ms`` is inside ``[start-1h, end+1h]`` of a SOURCE/INSTRUMENT gap >= 1h."""
        return self._buffers.any_start_at_or_before_and_end_at_or_after(ts_ms, ts_ms)


def policy_allows(policy: str, flags: int, ts_ms: int, gap_index: GapIndex) -> bool:
    """Whether policy ``policy`` allows a new entry on a tick (gap check excluded).

    ``flags`` is the tick's flag bitmask (``exness_ingest.F_*``). ``duplicate`` and the other
    flags are not part of any policy. P3 is NON_CAUSAL (see module docstring).
    """
    return policy_block_reason(policy, flags, ts_ms, gap_index) is None


def policy_block_reason(policy: str, flags: int, ts_ms: int, gap_index: GapIndex) -> str | None:
    """First failing policy level (``"P1"``, ``"P2"``, ``"P3"``) or ``None``; no gap check."""
    rank = _check_policy(policy)
    flags = int(flags)
    if rank >= 1 and flags & _P1_MASK:
        return "P1"
    if rank >= 2 and flags & F_SPREAD_OUTLIER:
        return "P2"
    if rank >= 3 and gap_index.in_p3_buffer(ts_ms):
        return "P3"
    return None


def entry_block_reason(
    policy: str, flags: int, ts_prev_ms: int, ts_ms: int, gap_index: GapIndex
) -> str | None:
    """Reason a new entry is blocked, or ``None`` if allowed.

    Order: ``"gap"`` (any policy), then ``"P1"``, ``"P2"``, ``"P3"``; the first applicable one
    wins so blocked entries are counted once (``SKIPPED_BLOCKED:<reason>``).
    """
    _check_policy(policy)
    if gap_index.in_gap(ts_prev_ms, ts_ms):
        return REASON_GAP
    return policy_block_reason(policy, flags, ts_ms, gap_index)


#: ``block_codes`` values: 0 = entry allowed, otherwise the first failing policy level.
BLOCK_REASON = {1: "P1", 2: "P2", 3: "P3", 4: "GAP_OPEN"}  # 4: the shifted opening tick of a G-stress closure (wave 2; never produced by block_codes)


def block_codes(policy: str, flags: np.ndarray, ts_ms: np.ndarray, gap_index: GapIndex) -> np.ndarray | None:
    """Per-tick ``policy_block_reason`` as a uint8 array (0 allowed, 1 = P1, 2 = P2, 3 = P3); ``None`` for P0.

    This is what the strategies receive as ``blocked``: a new entry on tick ``k`` is refused with
    ``SKIPPED_BLOCKED:<BLOCK_REASON[blocked[k]]>`` when ``blocked[k] != 0`` (SS-35, SS-39). The gap test is not
    part of it (``in_gap`` runs under every policy, before this). Element for element equal to the scalar function.
    """
    rank = _check_policy(policy)
    if rank == 0:
        return None
    flags = np.asarray(flags)
    codes = np.zeros(len(flags), dtype=np.uint8)
    if rank >= 3:
        codes[gap_index.p3_buffer_mask(np.asarray(ts_ms))] = 3
    if rank >= 2:
        codes[(flags & F_SPREAD_OUTLIER) != 0] = 2
    codes[(flags & _P1_MASK) != 0] = 1
    return codes

