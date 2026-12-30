from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

_s = importlib.util.spec_from_file_location("f10_summary", Path(__file__).resolve().parents[2] / "scripts/f10_summary.py")
assert _s and _s.loader
summ = importlib.util.module_from_spec(_s)
_s.loader.exec_module(summ)


@pytest.mark.parametrize("side", [1, -1])
def test_before_cost_is_mid_to_mid(side: int) -> None:
    # mids 1000 -> 1000 + side * 300, spreads 40 (entry) and 60 (exit), slippage 1.5 x spread
    out = 1000 + side * 300 - side * 30
    t = {"side": side, "entry_px": 1000 + side * 20, "spread_entry": 40, "exit_px": out, "exit_booked": out - side * 90, "dist": 100}
    assert summ.before_cost(t) == pytest.approx(3.0)


def test_interval_holds_the_mean_and_an_empty_side_is_allowed() -> None:
    mean, lo, hi = summ.interval([1.0, -1.0, 2.0, 0.5] * 20)
    assert lo < mean < hi and mean == 0.625
    assert summ.summary([])["after_cost_R"] is None


def test_held_gold() -> None:
    h = summ.held(np.array([100.0, 150.0, 120.0, 200.0]), -10.0)
    assert (h["return_pct"], h["return_pct_after_swap"], h["max_dd_pct_daily_closes"]) == (100.0, 90.0, 20.0)
