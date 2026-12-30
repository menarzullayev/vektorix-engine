"""D-114: a signal on a shifted opening tick is refused as ``SKIPPED_BLOCKED:GAP_OPEN`` by the reference and by NautilusTrader alike
(no engine changed: both already refuse an entry on a ``blocked`` tick), and the G90P charge view keeps the two engines identical."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pytest

from tests.unit import _family_synth as fs
from vektorix.backtest import f1_nautilus, f2_nautilus, f3_nautilus, f4_nautilus
from vektorix.backtest import family_trials as ft
from vektorix.backtest import gap_stress as gs
from vektorix.backtest import w1_swap as w1

NAUTILUS = {"F1": f1_nautilus, "F2": f2_nautilus, "F3": f3_nautilus, "F4": f4_nautilus}
HOUR = 3_600_000


def same(ref: object, nt: object) -> None:
    assert nt.days == ref.days  # type: ignore[attr-defined]
    assert nt.events == ref.events  # type: ignore[attr-defined]
    assert len(nt.costs) == len(ref.costs)  # type: ignore[attr-defined]
    for x, y in zip(nt.costs, ref.costs, strict=True):  # type: ignore[attr-defined]
        assert x[:4] == y[:4] and x[4:] == pytest.approx(y[4:])


@pytest.mark.parametrize(("family", "value"), [("F1", "1"), ("F2", "1.0"), ("F3", "1.0"), ("F4", "10")])
def test_gap_open_skip_is_identical_in_reference_and_nautilus(family: str, value: str) -> None:
    sc = fs.scenario(family, date(2016, 7, 4), seed=5)
    symbol = "EURUSD"
    spec, variant = ft.make_spec(family, symbol, 5), ft.make_variant(family, value)
    base = ft.execute(family, symbol, value, sc.ts.copy(), sc.bid.copy(), sc.ask.copy(), 5, sc.windows, None, "SS06A", "SWAPCUR")
    first = next(e for e in base.log.events if e[2] == "ENTRY")
    mask = gs.entry_block_mask(len(sc.ts), [gs.GapShift(int(first[0]), 0, 1, 1)], None)
    runs = []
    for engine in (ft.reference_module(family), NAUTILUS[family]):
        view = ft.prepare_view(family, symbol, sc.ts, sc.bid.copy(), sc.ask.copy(), "SS06A", "SWAPCUR", "GH", (), None, mask)
        extra = {"signal_ask": view.raw_ask} if family == "F1" else {}
        runs.append(engine.run(sc.ts, view.bid, view.ask, sc.windows, spec, variant, costs=view.costs, blocked=view.blocked, signal_bid=view.raw_bid, **extra))
    ref, nt = runs
    assert any(e[2] == "SKIP" and e[0] == first[0] and e[7] == "SKIPPED_BLOCKED:GAP_OPEN" for e in ref.events)
    same(ref, nt)


@pytest.mark.parametrize("gap", ["G90", "G90P"])
def test_the_f4_position_across_a_closure_gives_the_same_log_in_both_engines(tmp_path: Path, gap: str) -> None:
    sc = fs.scenario("F4", date(2017, 3, 1))
    ts, bid, ask = fs.holey(sc, (2017, 4, 11, 3), (2017, 4, 12, 9))
    closures = [(int(ts[i]), int(ts[i + 1])) for i in np.flatnonzero(np.diff(ts) >= 24 * HOUR)]
    cfg = w1.W1Config(w1.PolicyRates.from_csv(fs.write_rates(tmp_path / "r.csv")), {"GBPUSD": 0.012})
    spec, variant = ft.make_spec("F4", "GBPUSD", 5), ft.make_variant("F4", "10")
    runs = []
    for engine in (ft.reference_module("F4"), f4_nautilus):
        view = ft.prepare_view("F4", "GBPUSD", ts, bid.copy(), ask.copy(), "SS06A", "W1", gap, closures, cfg)
        runs.append((engine.run(ts, view.bid, view.ask, sc.windows, spec, variant, costs=view.costs, blocked=view.blocked, signal_bid=view.raw_bid), view))
    (ref, rview), (nt, _nview) = runs
    assert any(c[3] > 0 for c in ref.costs) and rview.shifts  # a W1 swap and a shifted tick in the run
    same(ref, nt)
