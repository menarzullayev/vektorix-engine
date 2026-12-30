"""The vectorised ``block_codes`` equals the scalar ``policy_block_reason`` tick for tick."""

from __future__ import annotations

import numpy as np
import pytest

from vektorix.adapters.market_data.exness_ingest import (
    F_DUPLICATE,
    F_HOLIDAY_WINDOW,
    F_JUMP_OUTLIER,
    F_SPREAD_OUTLIER,
)
from vektorix.backtest.data_policy import (
    BLOCK_REASON,
    POLICIES,
    GapIndex,
    block_codes,
    policy_block_reason,
)

H = 3_600_000
GAPS = [{"symbol": "X", "kind": "SOURCE_GAP", "start_ms": 100 * H, "end_ms": 103 * H},
        {"symbol": "X", "kind": "INSTRUMENT_GAP", "start_ms": 200 * H, "end_ms": 200 * H + H // 2},  # shorter than 1 h: no buffer
        {"symbol": "X", "kind": "WEEKEND", "start_ms": 300 * H, "end_ms": 348 * H},
        {"symbol": "Y", "kind": "SOURCE_GAP", "start_ms": 10 * H, "end_ms": 20 * H}]


def sample() -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(7)
    ts = np.sort(rng.integers(0, 400 * H, 20_000)).astype(np.int64)
    edges = np.array([99 * H - 1, 99 * H, 99 * H + 1, 104 * H - 1, 104 * H, 104 * H + 1, 199 * H, 201 * H, 9 * H, 21 * H], dtype=np.int64)
    ts = np.sort(np.concatenate([ts, edges]))
    choices = np.array([0, 0, 0, F_DUPLICATE, F_SPREAD_OUTLIER, F_JUMP_OUTLIER, F_HOLIDAY_WINDOW, F_SPREAD_OUTLIER | F_JUMP_OUTLIER,
                        F_DUPLICATE | F_SPREAD_OUTLIER], dtype=np.uint16)
    return ts, rng.choice(choices, len(ts))


@pytest.mark.parametrize("policy", POLICIES)
def test_codes_equal_the_scalar_function(policy: str) -> None:
    ts, flags = sample()
    index = GapIndex(GAPS, "X")
    codes = block_codes(policy, flags, ts, index)
    scalar = [policy_block_reason(policy, int(f), int(t), index) for f, t in zip(flags, ts, strict=True)]
    if policy == "P0":
        assert codes is None and all(r is None for r in scalar)
        return
    assert codes is not None and codes.dtype == np.uint8
    assert [BLOCK_REASON.get(int(c)) for c in codes] == scalar
    assert {r for r in scalar if r} == set(POLICIES[1 : POLICIES.index(policy) + 1])  # every level occurs in the sample


def test_p3_buffer_edges_and_short_gaps() -> None:
    index = GapIndex(GAPS, "X")
    ts = np.array([99 * H - 1, 99 * H, 104 * H, 104 * H + 1, 199 * H + H // 2, 200 * H, 9 * H], dtype=np.int64)
    codes = block_codes("P3", np.zeros(len(ts), dtype=np.uint16), ts, index)
    assert codes is not None and codes.tolist() == [0, 3, 3, 0, 0, 0, 0]  # closed interval; < 1 h gap and other symbol: none


def test_duplicate_flag_alone_never_blocks_and_unknown_policy_is_refused() -> None:
    index = GapIndex([], "X")
    flags = np.full(5, F_DUPLICATE, dtype=np.uint16)
    for policy in ("P1", "P2", "P3"):
        codes = block_codes(policy, flags, np.arange(5, dtype=np.int64), index)
        assert codes is not None and not codes.any()
    with pytest.raises(ValueError, match="unknown policy"):
        block_codes("P9", flags, np.arange(5, dtype=np.int64), index)
