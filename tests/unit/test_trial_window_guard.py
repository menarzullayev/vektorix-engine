"""The trial runner refuses months outside the data window it names (registry rule: OOS and hold-out are opened deliberately)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import trial_run

W = {"tier": "A (2017-04..2026-10)", "is": "2017-04..2021-12", "oos": "2022-01..2024-12", "holdout": "2025-01..2026-10",
     "tier_b_stress": "2016-01..2017-03 (separate table, never used for acceptance)"}


def test_tier_b_months_pass_by_default() -> None:
    trial_run.check_window(W, "tier_b_stress", None, "2016-01", "2017-03", None)
    trial_run.check_window(W, "tier_b_stress", None, "2016-01", "2016-01", None)


@pytest.mark.parametrize(("first", "last"), [("2022-01", "2026-09"), ("2016-01", "2017-04"), ("2017-04", "2021-12"), ("2015-12", "2016-02")])
def test_months_outside_the_default_window_are_refused(first: str, last: str) -> None:
    with pytest.raises(SystemExit, match="REFUSED"):
        trial_run.check_window(W, "tier_b_stress", None, first, last, None)


@pytest.mark.parametrize("window", ["is", "oos", "holdout"])
def test_other_windows_need_the_confirmation_and_exact_bounds(window: str) -> None:
    lo, hi = W[window].split("..")
    with pytest.raises(SystemExit, match="needs --confirm-window"):
        trial_run.check_window(W, window, None, lo, hi, None)
    with pytest.raises(SystemExit, match="needs --confirm-window"):
        trial_run.check_window(W, window, "tier_b_stress", lo, hi, None)
    trial_run.check_window(W, window, window, lo, hi, None)


def test_a_run_may_not_span_two_windows_even_when_confirmed() -> None:
    with pytest.raises(SystemExit, match="not inside window oos"):
        trial_run.check_window(W, "oos", "oos", "2022-01", "2026-09", None)
    with pytest.raises(SystemExit, match="not inside window is"):
        trial_run.check_window(W, "is", "is", "2017-04", "2022-01", None)


def test_warm_up_months_may_precede_the_window_but_trading_may_not() -> None:
    trial_run.check_window(W, "is", "is", "2016-06", "2021-12", "2017-04")
    with pytest.raises(SystemExit, match="REFUSED"):
        trial_run.check_window(W, "is", "is", "2016-06", "2021-12", "2017-03")
    with pytest.raises(SystemExit, match="REFUSED"):
        trial_run.check_window(W, "oos", "oos", "2022-06", "2024-12", "2022-01")  # trade-from before the first loaded month


def test_unknown_window_and_the_whole_tier_are_not_windows() -> None:
    for name in ("tier", "everything"):
        with pytest.raises(SystemExit, match="not a data window"):
            trial_run.check_window(W, name, name, "2017-04", "2021-12", None)
