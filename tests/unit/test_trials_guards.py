"""Library-level guards of the trial runner: data window (D-078) and broker specification equality (SS-05)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from vektorix.backtest import trials

SPEC = SimpleNamespace(contract_size=100_000.0, lot_min=0.01, lot_max=200.0, lot_step=0.01)
INST = {"contract_size": 100000, "volume_min": 0.01, "volume_max_day": 200, "volume_max_night": 200, "volume_step": None, "digits_dataset": 5}


def spec_file(tmp_path: Path, **changes: object) -> Path:
    path = tmp_path / "EXNESS_BROKER_SPEC.json"
    path.write_text(json.dumps({"instruments": {"EURUSD": {**INST, **changes}}}), encoding="utf-8")
    return path


def test_equal_values_pass_and_unknown_fields_are_reported_not_assumed(tmp_path: Path) -> None:
    out = trials.broker_spec_check(spec_file(tmp_path), "EURUSD", SPEC, 5)
    assert out["unverified"] == ["lot_step"] and "lot_step" not in out["equal"]
    assert set(out["equal"]) == {"contract_size", "lot_min", "lot_max", "lot_max_night", "digits"}


@pytest.mark.parametrize(("field", "value", "name"), [("contract_size", 1000, "contract_size"), ("volume_min", 0.1, "lot_min"),
                                                      ("volume_max_night", 20, "lot_max_night"), ("volume_step", 0.1, "lot_step"),
                                                      ("digits_dataset", 4, "digits")])
def test_any_difference_is_refused(tmp_path: Path, field: str, value: float, name: str) -> None:
    with pytest.raises(ValueError, match=name):
        trials.broker_spec_check(spec_file(tmp_path, **{field: value}), "EURUSD", SPEC, 5)


def test_window_guard_of_the_library() -> None:
    tier_b = ("2016-01", "2017-03")
    trials.check_window(tier_b, ["2016-01", "2016-02"], None)
    trials.check_window(("2017-04", "2021-12"), trials.month_range("2016-06", "2021-12"), "2017-04")  # warm-up before the window
    for months, trade_from in ((trials.month_range("2022-01", "2026-09"), None), (trials.month_range("2016-01", "2017-04"), None),
                               (trials.month_range("2015-12", "2016-02"), None), (trials.month_range("2016-03", "2016-06"), "2016-01")):
        with pytest.raises(PermissionError, match="REFUSED"):
            trials.check_window(tier_b, months, trade_from)


def test_run_trial_refuses_before_reading_any_data(tmp_path: Path) -> None:
    res = trials.Resolved("T-X", "turtle", "EURUSD", "H4", ())
    missing = tmp_path / "no_such_directory"
    with pytest.raises(PermissionError, match="REFUSED"):  # not FileNotFoundError: the guard runs first
        trials.run_trial(res, missing, missing / "c.json", trials.month_range("2022-01", "2022-02"), "BASE", "SWAP0", "reference",
                         window=("2016-01", "2017-03"))
    with pytest.raises(TypeError):  # the window is mandatory
        trials.run_trial(res, missing, missing / "c.json", ["2016-01"], "BASE", "SWAP0", "reference")  # type: ignore[call-arg]
