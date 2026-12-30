"""Keep NON_CAUSAL filter policies out of headline results (specification SS-40, VALIDATION_PLAN section 10).

P3 looks one hour AHEAD of a data gap, so a run under P3 uses future information. The rules this module enforces:

* headline figures (anything reported as the result of a trial, or fed to SPA, DSR, PBO, the permutation
  diagnostic or an acceptance criterion) may only come from a causal policy - asking for them under P3 raises;
* the stability condition is judged between the causal policies P0 and P2;
* P3 is a veto only: it can mark a strategy ``DATA_SENSITIVE``, it can never make a failing strategy pass.

The module computes no performance figure itself; it only checks where figures computed elsewhere may be used.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import TypeVar

from vektorix.backtest.data_policy import NON_CAUSAL_POLICIES, POLICIES

T = TypeVar("T")

PF_TOLERANCE = 0.15  # VALIDATION_PLAN section 10: profit-factor difference allowed between two policies
HEADLINE_BASE, HEADLINE_STRICT, VETO_ONLY = "P0", "P2", "P3"


class NonCausalPolicyError(ValueError):
    """A NON_CAUSAL policy was used where only causal results are allowed."""


@dataclass(frozen=True)
class PolicyMetrics:
    """The two numbers the stability condition needs, computed elsewhere for one policy."""

    expectancy: float
    profit_factor: float


@dataclass(frozen=True)
class Sensitivity:
    stable_p0_p2: bool
    p3_veto: bool  # True = P3 disagrees with P0 and vetoes; False = no veto (or P3 was not run)
    data_sensitive: bool
    reasons: tuple[str, ...]


def is_causal(policy: str) -> bool:
    if policy not in POLICIES:
        raise ValueError(f"unknown policy {policy!r}; expected one of {POLICIES}")
    return policy not in NON_CAUSAL_POLICIES


def require_causal(policy: str, purpose: str) -> str:
    """Return ``policy`` if it may be used for ``purpose`` (a headline use); raise otherwise."""
    if not is_causal(policy):
        raise NonCausalPolicyError(f"policy {policy} is NON_CAUSAL and cannot be used for: {purpose}")
    return policy


def split_by_causality(results: Mapping[str, T]) -> tuple[dict[str, T], dict[str, T]]:
    """(headline-eligible results, sensitivity-only results). Unknown policy names raise."""
    headline = {p: r for p, r in results.items() if is_causal(p)}
    return headline, {p: r for p, r in results.items() if p not in headline}


def _disagree(a: PolicyMetrics, b: PolicyMetrics) -> str | None:
    if (a.expectancy > 0) != (b.expectancy > 0):
        return "expectancy sign differs"
    if abs(a.profit_factor - b.profit_factor) > PF_TOLERANCE:
        return f"profit factor differs by more than {PF_TOLERANCE}"
    return None


def data_sensitivity(metrics: Mapping[str, PolicyMetrics]) -> Sensitivity:
    """Stability between P0 and P2 (required), and the P3 veto (can only add a rejection)."""
    for needed in (HEADLINE_BASE, HEADLINE_STRICT):
        if needed not in metrics:
            raise ValueError(f"the stability condition needs policy {needed}")
    for name in metrics:
        is_causal(name)  # rejects unknown names
    reasons: list[str] = []
    why = _disagree(metrics[HEADLINE_BASE], metrics[HEADLINE_STRICT])
    stable = why is None
    if why:
        reasons.append(f"{HEADLINE_BASE} vs {HEADLINE_STRICT}: {why}")
    veto = False
    if VETO_ONLY in metrics:
        why = _disagree(metrics[HEADLINE_BASE], metrics[VETO_ONLY])
        veto = why is not None
        if why:
            reasons.append(f"{HEADLINE_BASE} vs {VETO_ONLY} (veto): {why}")
    return Sensitivity(stable, veto, (not stable) or veto, tuple(reasons))
