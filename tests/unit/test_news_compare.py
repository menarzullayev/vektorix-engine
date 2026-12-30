from __future__ import annotations

import numpy as np
import pytest

from vektorix.backtest.news_compare import luck_p_value, story_contributions

pytestmark = pytest.mark.unit


def test_contributions_add_up_to_the_difference_of_the_means() -> None:
    agent = {"a": [1.0, 0.4], "b": [-1.0]}
    rule = {"b": [-1.0], "c": [0.5, -0.2, 0.1]}
    c = story_contributions(agent, rule)
    assert len(c) == 3
    assert c.sum() == pytest.approx(0.4 / 3 - (-0.6 / 4))


def test_identical_trades_give_no_evidence_and_an_empty_side_is_refused() -> None:
    same = {str(n): [0.1 * n] for n in range(9)}
    assert luck_p_value(story_contributions(same, same)) == 1.0
    with pytest.raises(ValueError):
        story_contributions({}, same)


def test_known_p_value() -> None:
    assert luck_p_value(np.ones(5)) == pytest.approx(1 / 32, abs=0.005)
    assert luck_p_value(-np.ones(5)) == 1.0


@pytest.mark.parametrize(("n_agent", "n_rule"), [(100, 100), (100, 200), (200, 100), (100, 300)])
def test_trading_less_is_no_advantage(n_agent: int, n_rule: int) -> None:
    """Both sides lose 0.14 R per trade. With the sum of R the side that trades half as often passed 56 % of the time."""
    rng = np.random.default_rng(5)
    p = []
    for n in range(500):
        r = np.maximum(rng.normal(0, 0.8, n_agent + n_rule), -1) - 0.14
        agent = {f"a{i}": [x] for i, x in enumerate(r[:n_agent])}
        rule = {f"r{i}": [x] for i, x in enumerate(r[n_agent:])}
        p.append(luck_p_value(story_contributions(agent, rule), flips=300, seed=n))
    assert np.mean(np.array(p) <= 0.20) == pytest.approx(0.20, abs=0.05)
    assert np.mean(np.array(p) <= 0.10) == pytest.approx(0.10, abs=0.04)
