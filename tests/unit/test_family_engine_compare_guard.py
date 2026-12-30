"""scripts/family_engine_compare.py: the tier-B guard refuses a month outside 2016-01 .. 2017-03 BEFORE any file is opened (audit L-12)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "family_engine_compare.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("family_engine_compare_script", SCRIPT)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["family_engine_compare_script"] = mod
    spec.loader.exec_module(mod)
    return mod


fec = _load()


def _argv(tmp_path: Path, months: str, family: str = "f1", symbol: str = "EURUSD") -> list[str]:
    missing = tmp_path / "does-not-exist"
    return ["--curated", str(missing), "--catalog", str(missing / "catalog.json"), "--out", str(tmp_path / "out.json"), "--variant", "1",
            "--cost", "BASE", "--swap", "SWAP0", "--family", family, "--symbol", symbol, "--months", months]


@pytest.mark.parametrize("months", ["2017-04:2017-04", "2016-12:2017-04", "2015-12:2016-01", "2018-01:2018-02", "2017-03:2017-05"])
@pytest.mark.parametrize("family", ["f1", "f3", "f4"])
def test_months_outside_tier_b_are_refused_before_any_file_is_opened(tmp_path: Path, months: str, family: str) -> None:
    with pytest.raises(PermissionError, match="tier B"):
        fec.main(_argv(tmp_path, months, family))
    assert not (tmp_path / "out.json").exists()


@pytest.mark.parametrize("months", ["2016-01:2016-01", "2017-03:2017-03", "2016-12:2017-03"])
def test_tier_b_months_pass_the_guard(tmp_path: Path, months: str) -> None:
    with pytest.raises(FileNotFoundError):  # the guard let it through: the catalogue is the first thing that is missing
        fec.main(_argv(tmp_path, months))


def test_the_g9_gate_is_the_exact_two_percent_rule() -> None:
    from fractions import Fraction

    from vektorix.backtest.f2_reference import G9_MAX_SHARE

    assert Fraction(2, 100) == G9_MAX_SHARE
    assert fec.DATA_DEFECT == ("DATA_DEFECT", "SL_DATA_DEFECT", "TP_DATA_DEFECT")
