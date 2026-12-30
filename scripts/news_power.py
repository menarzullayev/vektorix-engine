"""How often does the gate pass with 100 agent trades? Simulation behind section 8 of docs/research/news-agent/SPEC.md. No market data.

Assumptions: the agent trades 66 stories (40 with one trade, 18 with two, 8 with three); correlation 0.6 between the trades of a
story; 4 h move with standard deviation 0.8 R; stop at 1 R; F10 cost 0.19 / 0.16 / 0.06 R. The rule trades 70 % of the agent's
stories plus other stories, so that it makes about 100 or about 200 trades. ``edge`` is gross, in R per trade.

* AI better: the rule has edge 0 (on the common stories half of its trades go the other way), the agent has ``edge``.
* AI adds nothing: the rule has the same edge and the same direction on common stories. Every pass is a false one.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

SIMS, STEPS, FLIPS = 4000, 48, 999
SIZES = np.array([1] * 40 + [2] * 18 + [3] * 8)
RULE_ONLY = {100: np.array([1] * 12 + [2] * 6 + [3] * 2), 200: np.array([1] * 52 + [2] * 24 + [3] * 10)}  # 30 or 130 trades
COST = {1: (0.137,), 2: (0.19, 0.16), 3: (0.19, 0.16, 0.06)}
LEVELS = (0.05, 0.10, 0.20)
F = NDArray[np.float64]


def outcomes(rng: np.random.Generator, sizes: NDArray[np.int64], edge: float) -> tuple[F, F]:
    """Net R (sims x trades) of trades in the direction of the edge, and of the opposite trades on the same prices."""
    story = np.repeat(np.arange(len(sizes)), sizes)
    cost = np.concatenate([COST[int(n)] for n in sizes])
    s = 0.8 / np.sqrt(STEPS)
    x = np.zeros((SIMS, len(story)))
    up, down = np.full_like(x, np.nan), np.full_like(x, np.nan)
    for _ in range(STEPS):
        common = rng.standard_normal((SIMS, len(sizes)))[:, story]
        x += edge / STEPS + s * (np.sqrt(0.6) * common + np.sqrt(0.4) * rng.standard_normal(x.shape))
        up[np.isnan(up) & (x <= -1)] = -1.0
        down[np.isnan(down) & (x >= 1)] = -1.0
    return np.where(np.isnan(up), x, up) - cost, np.where(np.isnan(down), -x, down) - cost


def simulate(edge: float, equal: bool, rule_trades: int) -> dict[str, float]:
    rng = np.random.default_rng(7)
    story = np.repeat(np.arange(len(SIZES)), SIZES)
    agent, opposite = outcomes(rng, SIZES, edge)
    kind = rng.random((SIMS, len(SIZES)))[:, story]
    same, traded = kind < (0.70 if equal else 0.35), kind < 0.70
    rule = np.where(same, agent, np.where(traded, opposite, 0.0))
    only = RULE_ONLY[rule_trades]
    other, _ = outcomes(rng, only, edge if equal else 0.0)
    n_agent, n_rule = agent.shape[1], traded.sum(axis=1, keepdims=True) + other.shape[1]
    net, rule_net = agent.sum(axis=1, keepdims=True), rule.sum(axis=1, keepdims=True) + other.sum(axis=1, keepdims=True)
    pooled = (net + rule_net) / (n_agent + n_rule)  # the same statistic as vektorix/backtest/news_compare.py
    first, first_only = np.r_[0, np.cumsum(SIZES)[:-1]], np.r_[0, np.cumsum(only)[:-1]]
    d = np.hstack([
        np.add.reduceat((agent - pooled) / n_agent - (rule - pooled * traded) / n_rule, first, axis=1),
        -np.add.reduceat((other - pooled) / n_rule, first_only, axis=1),
    ])
    signs = rng.integers(0, 2, size=(d.shape[1], FLIPS)) * 2.0 - 1.0
    p = (1 + (d @ signs >= d.sum(axis=1, keepdims=True) - 1e-12).sum(axis=1)) / (FLIPS + 1)
    better = ((net > rule_net) & (net / n_agent > rule_net / n_rule))[:, 0]
    factor = np.where(agent > 0, agent, 0).sum(axis=1) / -np.where(agent < 0, agent, 0).sum(axis=1)
    curve = np.cumsum(agent, axis=1)
    drawdown = (np.maximum(np.maximum.accumulate(curve, axis=1), 0) - curve).max(axis=1)
    gate = (factor >= 1.1) & (drawdown <= 20)
    mean_better = (net / n_agent > rule_net / n_rule)[:, 0]
    out = {"PF+DD": gate.mean(), "gate now": (gate & better).mean(), "gate mean only": (gate & mean_better).mean()}
    for a in LEVELS:
        out[f"test {a:.2f}"] = (p <= a).mean()
        out[f"gate+test {a:.2f}"] = (gate & (p <= a)).mean()
        out[f"gate+net+test {a:.2f}"] = (gate & better & (p <= a)).mean()
    return out


if __name__ == "__main__":
    for rule_trades in (100, 200):
        for equal in (False, True):
            print(f"agent 100 trades, rule {rule_trades}: " + ("AI adds nothing (same edge)" if equal else "AI better (rule has no edge)"))
            for e in (0.0, 0.1, 0.2, 0.3):
                print(f"  edge {e:.1f}  " + "  ".join(f"{k} {v:.2f}" for k, v in simulate(e, equal, rule_trades).items()), flush=True)
