"""stops_probe_report: the analysis recovers a planted stop-distance rule and never claims a rule the rows contradict."""

from __future__ import annotations

import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import stops_probe_report as rep

PLANTED = {
    "nat >= 4 points": ("nat: distance >= c", "c=4"),
    "opp >= 21 points": ("opp: distance >= c", "c=21"),
    "nat >= spread": ("nat: distance >= tick-spread", ""),
    "nat >= max(stops_level, spread)": ("nat: distance >= max(stops_level, tick-spread)", ""),
}


def fits_for(name: str, method: str = "ATTACHED") -> list[rep.Fit]:
    level = 10 if "stops_level" in name else 0
    rows = rep.parse_rows(rep.synth_csv(rep.RULES[name], stops_level=level).splitlines())
    return rep.fit_candidates(rep.items_of([r for r in rows if r.method == method]))


@pytest.mark.parametrize("name", list(PLANTED))
def test_planted_rule_has_zero_misclassified_rows(name: str) -> None:
    wanted, param = PLANTED[name]
    hit = [f for f in fits_for(name) if f.name == wanted]
    assert len(hit) == 1
    assert hit[0].misclassified == 0
    assert hit[0].param == param


@pytest.mark.parametrize("name", list(PLANTED))
def test_wrong_candidates_are_rejected(name: str) -> None:
    """Every zero-misclassification candidate must be the planted rule or an algebraic restatement of it."""
    fits = fits_for(name)
    assert any(rep._is_truth(name, f) for f in fits if f.misclassified == 0)
    for f in fits:
        if f.misclassified == 0:
            assert rep._is_truth(name, f), f"{f.name} {f.param} fits rows planted with '{name}'"
    # the constant-distance rules must not fit a spread-dependent plant and vice versa
    by_name = {f.name: f for f in fits}
    if name == "nat >= spread":
        assert by_name["nat: distance >= c"].misclassified > 0
        assert by_name["nat: distance > tick-spread"].misclassified > 0
    if name == "nat >= 4 points":
        assert by_name["nat: distance >= tick-spread"].misclassified > 0
        assert by_name["opp: distance >= c"].misclassified > 0
    if name == "nat >= max(stops_level, spread)":
        assert by_name["nat: distance >= tick-spread"].misclassified > 0


def test_no_rule_is_claimed_when_none_fits() -> None:
    rows = rep.parse_rows(rep.synth_csv(rep.RULES["nat >= 4 points"]).splitlines())
    rng = random.Random(3)
    att = [r for r in rows if r.method == "ATTACHED"]
    noisy = [r.__class__(**{**r.__dict__, "retcode": 10016 if rng.random() < 0.5 else 10009}) for r in att]
    text = "\n".join(rep.verdict("noise", noisy))
    assert "NO candidate fits all rows" in text
    assert "RULES FITTING" not in text


def test_all_accepted_group_is_not_identifiable() -> None:
    rows = rep.parse_rows(rep.synth_csv(rep.RULES["nat >= spread"]).splitlines())
    text = "\n".join(rep.verdict("MODIFY", [r for r in rows if r.method == "MODIFY"]))
    assert "cannot identify" in text
    assert "RULES FITTING" not in text


def test_pooled_methods_that_disagree_are_not_fitted() -> None:
    rows = rep.parse_rows(rep.synth_csv(rep.RULES["nat >= spread"]).splitlines())
    text = "\n".join(rep.verdict("ALL", [r for r in rows if r.method in rep.METHODS]))
    assert "NO candidate fits all rows" in text


def test_other_retcodes_and_failed_opens_are_excluded() -> None:
    base = rep.synth_csv(rep.RULES["nat >= spread"]).splitlines()
    rows = rep.parse_rows(base)
    first = next(r for r in rows if r.method == "ATTACHED")
    other = rep.Row(**{**first.__dict__, "retcode": 10018})
    failed_open = rep.Row(**{**first.__dict__, "method": "MODIFY", "retcode": 10018, "aux": "OPEN_FAILED sent=1"})
    assert rep.outcome(other) is None
    assert rep.outcome(failed_open) is None
    assert rep.outcome(first) in (True, False)


def test_note_rows_and_close_rows_are_ignored() -> None:
    text = rep.synth_csv(rep.RULES["nat >= spread"], spreads=[10]).splitlines()
    text.insert(1, "NOTE,exact quote never seen")
    close = text[2].replace(",CHECK,", ",CLOSE,")
    text.append(close)
    rows = rep.parse_rows(text)
    assert all(r.stage != "NOTE" for r in rows)
    assert rep.outcome(next(r for r in rows if r.method == "CLOSE")) is None


def test_distances_of_the_reported_failure() -> None:
    """The failing order: sell, bid 1.13176, ask 1.13193, SL 1.13197, TP 1.13137 -> SL-ask 4, SL-bid 21, bid-TP 39."""
    row = rep.Row("EXACT", 1, 1549860877622, 113176, 113193, 17, 17, 113176, 113193, 0, "SELL", "BOTH", 4, 4.7, 113197, 113137,
                  "ATTACHED", 10016, "Invalid stops", "")
    sl, tp = rep.stop_distances(row)
    assert (sl.nat, sl.opp) == (4, 21)
    assert (tp.nat, tp.opp) == (39, 56)
    assert (sl.close, sl.open) == (4, 21)
    assert (tp.close, tp.open) == (56, 39)


def test_selftest_entry_point_passes() -> None:
    assert rep.selftest() == 0
