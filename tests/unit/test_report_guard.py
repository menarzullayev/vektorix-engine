"""P3 is NON_CAUSAL: it may veto, it may never supply a headline figure or rescue a strategy."""

import pytest

from vektorix.backtest import report_guard as rg

GOOD = rg.PolicyMetrics(expectancy=1.0, profit_factor=1.30)


def test_causal_policies_pass_and_p3_is_refused_for_headline_use() -> None:
    for policy in ("P0", "P1", "P2"):
        assert rg.require_causal(policy, "trial result") == policy
    with pytest.raises(rg.NonCausalPolicyError, match="P3"):
        rg.require_causal("P3", "trial result")
    with pytest.raises(ValueError, match="unknown policy"):
        rg.require_causal("P4", "trial result")


def test_results_are_split_into_headline_and_sensitivity_only() -> None:
    headline, sensitivity = rg.split_by_causality({"P0": 1, "P1": 2, "P2": 3, "P3": 4})
    assert headline == {"P0": 1, "P1": 2, "P2": 3} and sensitivity == {"P3": 4}
    with pytest.raises(ValueError):
        rg.split_by_causality({"P0": 1, "PX": 2})


def test_stable_strategy_without_p3_is_not_data_sensitive() -> None:
    s = rg.data_sensitivity({"P0": GOOD, "P2": rg.PolicyMetrics(0.8, 1.20)})
    assert s == rg.Sensitivity(True, False, False, ())


@pytest.mark.parametrize("p2, fragment", [(rg.PolicyMetrics(-0.1, 1.25), "expectancy sign"), (rg.PolicyMetrics(0.9, 1.10), "profit factor")])
def test_instability_between_p0_and_p2_marks_data_sensitive(p2: rg.PolicyMetrics, fragment: str) -> None:
    s = rg.data_sensitivity({"P0": GOOD, "P2": p2})
    assert not s.stable_p0_p2 and s.data_sensitive and fragment in s.reasons[0]


def test_p3_can_veto_a_strategy_that_is_stable_under_causal_policies() -> None:
    s = rg.data_sensitivity({"P0": GOOD, "P2": GOOD, "P3": rg.PolicyMetrics(-0.5, 0.90)})
    assert s.stable_p0_p2 and s.p3_veto and s.data_sensitive
    assert "veto" in s.reasons[0]


def test_p3_can_never_rescue_a_strategy_that_fails_under_causal_policies() -> None:
    bad_p2 = rg.PolicyMetrics(-0.2, 0.95)
    without = rg.data_sensitivity({"P0": GOOD, "P2": bad_p2})
    with_good_p3 = rg.data_sensitivity({"P0": GOOD, "P2": bad_p2, "P3": rg.PolicyMetrics(5.0, 1.30)})
    assert without.data_sensitive and with_good_p3.data_sensitive
    assert not with_good_p3.stable_p0_p2 and not with_good_p3.p3_veto


def test_the_profit_factor_tolerance_is_inclusive_at_the_limit() -> None:
    s = rg.data_sensitivity({"P0": rg.PolicyMetrics(1.0, 1.25), "P2": rg.PolicyMetrics(1.0, 1.125)})
    assert s.stable_p0_p2, "a difference of 0.125 is within 0.15"
    s = rg.data_sensitivity({"P0": rg.PolicyMetrics(1.0, 1.50), "P2": rg.PolicyMetrics(1.0, 1.25)})
    assert not s.stable_p0_p2, "a difference of 0.25 is outside 0.15"


def test_the_stability_condition_needs_both_causal_policies() -> None:
    with pytest.raises(ValueError, match="P2"):
        rg.data_sensitivity({"P0": GOOD, "P3": GOOD})
    with pytest.raises(ValueError, match="unknown policy"):
        rg.data_sensitivity({"P0": GOOD, "P2": GOOD, "P9": GOOD})
