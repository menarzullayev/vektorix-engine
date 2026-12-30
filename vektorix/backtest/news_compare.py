"""Is the news agent better per trade than the rule without AI, or was it luck? Randomisation test on the same news items.

Compared is the mean net R per trade, not the sum: with a sum the side that trades less wins whenever trading loses money.
Each story contributes (its R - pooled mean x its number of trades) / all trades of that side, agent minus rule. These
contributions add up to the difference of the two means. If both sides are equally good, each one is as likely with the
opposite sign. The p-value is the share of random sign patterns whose total is at least as large as the real difference. All
instruments of a story flip together, because one dollar story moves all three.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
from numpy.typing import NDArray

FLIPS, SEED = 10_000, 20261230


def story_contributions(agent: Mapping[str, Sequence[float]], rule: Mapping[str, Sequence[float]]) -> NDArray[np.float64]:
    """Story id -> net R of each trade, for each side. A side that did not trade a story may leave it out."""
    n_agent, n_rule = (sum(len(v) for v in side.values()) for side in (agent, rule))
    if not n_agent or not n_rule:
        raise ValueError("both sides need at least one trade")
    pooled = sum(sum(v) for side in (agent, rule) for v in side.values()) / (n_agent + n_rule)

    def part(trades: Sequence[float], n: int) -> float:
        return (sum(trades) - pooled * len(trades)) / n

    return np.array([part(agent.get(k, ()), n_agent) - part(rule.get(k, ()), n_rule) for k in sorted(agent.keys() | rule.keys())])


def luck_p_value(contributions: NDArray[np.float64], flips: int = FLIPS, seed: int = SEED) -> float:
    """One-sided. The real pattern counts as one of the random ones, so the result is never 0."""
    signs = np.random.default_rng(seed).integers(0, 2, size=(flips, len(contributions)), dtype=np.int8) * 2 - 1
    return float((1 + np.count_nonzero(signs @ contributions >= contributions.sum() - 1e-12)) / (flips + 1))
