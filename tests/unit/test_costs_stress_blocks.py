"""``costs.stress_ticks`` works block by block and can work in place; the values must equal the one-shot formula."""

from __future__ import annotations

import numpy as np
import pytest

from vektorix.backtest import costs as c


def _one_shot(bid: np.ndarray, ask: np.ndarray, mult: float) -> tuple[np.ndarray, np.ndarray]:
    spread = (ask - bid).astype(np.int64)
    extra = np.floor(mult * spread + 0.5).astype(np.int64) - spread
    down = extra // 2
    return bid - down, ask + (extra - down)


def _ticks(n: int) -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(3)
    bid = (110_000 + np.cumsum(rng.integers(-5, 6, n))).astype(np.int64)
    return bid, bid + rng.integers(0, 40, n)


@pytest.mark.parametrize("mult", [1.5, 2.0, 0.5])
def test_blocked_equals_one_shot_and_leaves_the_inputs_alone(monkeypatch: pytest.MonkeyPatch, mult: float) -> None:
    monkeypatch.setattr(c, "STRESS_BLOCK", 97)  # many blocks and a short last one
    bid, ask = _ticks(1_000)
    bid0, ask0 = bid.copy(), ask.copy()
    got_b, got_a = c.stress_ticks(bid, ask, mult)
    want_b, want_a = _one_shot(bid, ask, mult)
    assert got_b.dtype == want_b.dtype and np.array_equal(got_b, want_b) and np.array_equal(got_a, want_a)
    assert np.array_equal(bid, bid0) and np.array_equal(ask, ask0) and got_b is not bid


def test_inplace_overwrites_and_returns_the_same_arrays(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(c, "STRESS_BLOCK", 64)
    bid, ask = _ticks(1_000)
    want_b, want_a = _one_shot(bid, ask, 1.5)
    out_b, out_a = c.stress_ticks(bid, ask, 1.5, inplace=True)
    assert out_b is bid and out_a is ask and np.array_equal(bid, want_b) and np.array_equal(ask, want_a)


def test_inplace_needs_int64_and_factor_one_is_still_the_identity() -> None:
    bid, ask = _ticks(10)
    with pytest.raises(ValueError, match="int64"):
        c.stress_ticks(bid.astype(np.int32), ask, 1.5, inplace=True)
    same_b, same_a = c.stress_ticks(bid, ask, 1.0, inplace=True)
    assert same_b is bid and same_a is ask
