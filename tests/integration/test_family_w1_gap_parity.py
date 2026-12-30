"""Reference vs NautilusTrader under the pre-registered view S2 + W1 + G90 (the MT5 EAs are not changed: W1 parity is reference <-> Nautilus)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pytest

from tests.unit import _family_synth as fs
from vektorix.backtest import f1_nautilus, f2_nautilus, f3_nautilus, f4_nautilus
from vektorix.backtest import family_trials as ft
from vektorix.backtest import w1_swap as w1

HOUR = 3_600_000
NAUTILUS = {"F1": f1_nautilus, "F2": f2_nautilus, "F3": f3_nautilus, "F4": f4_nautilus}


def same(ref: object, nt: object) -> None:
    assert nt.days == ref.days  # type: ignore[attr-defined]
    assert nt.events == ref.events  # type: ignore[attr-defined]
    assert len(nt.costs) == len(ref.costs)  # type: ignore[attr-defined]
    for x, y in zip(nt.costs, ref.costs, strict=True):  # type: ignore[attr-defined]
        assert x[:4] == y[:4] and x[4:] == pytest.approx(y[4:])


@pytest.mark.parametrize(("family", "value"), [("F1", "1"), ("F1", "none"), ("F2", "1.0"), ("F3", "1.0"), ("F4", "10")])
@pytest.mark.parametrize(("swap", "gap"), [("W1", "G90"), ("W1", "GMAX"), ("SWAPCUR", "G90")])
def test_w1_and_the_gap_view_keep_the_two_engines_identical(tmp_path: Path, family: str, value: str, swap: str, gap: str) -> None:
    sc = fs.scenario(family, date(2016, 7, 4), seed=5)
    closures = [(int(sc.ts[i]), int(sc.ts[i + 1])) for i in np.flatnonzero(np.diff(sc.ts) >= 24 * HOUR)]
    cfg = w1.W1Config(w1.PolicyRates.from_csv(fs.write_rates(tmp_path / "r.csv")), {"EURUSD": 0.01})
    spec = ft.make_spec(family, "EURUSD", 5)
    variant = ft.make_variant(family, value)
    runs = []
    for engine in (ft.reference_module(family), NAUTILUS[family]):
        view = ft.prepare_view(family, "EURUSD", sc.ts, sc.bid.copy(), sc.ask.copy(), "SS06A", swap, gap, closures, cfg if swap == "W1" else None)
        extra = {"signal_ask": view.raw_ask} if family == "F1" else {}
        runs.append(engine.run(sc.ts, view.bid, view.ask, sc.windows, spec, variant, costs=view.costs, signal_bid=view.raw_bid, **extra))
    ref, nt = runs
    assert len(ref.costs) > 0
    same(ref, nt)
    if swap == "W1" and family == "F4":
        assert any(c[4] != 0.0 for c in ref.costs)  # the swap really is the W1 swap
