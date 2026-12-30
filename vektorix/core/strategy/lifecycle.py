"""Strategy lifecycle transition table (E2 matrix T1..T25).

Encodes the allowed from→to set. Everything not listed is forbidden — most
importantly BACKTEST_COMPLETE→LIVE is absent (L-3: there is NO path from backtest
straight to live; paper is mandatory, DL-008).
"""

from __future__ import annotations

from .states import StrategyState

_S = StrategyState

_ALLOWED: dict[StrategyState, frozenset[StrategyState]] = {
    _S.IDEA: frozenset({_S.BACKTESTING, _S.ARCHIVED}),
    _S.BACKTESTING: frozenset({_S.BACKTEST_COMPLETE, _S.FAILED}),
    _S.BACKTEST_COMPLETE: frozenset({_S.PAPER_TRADING, _S.BACKTESTING, _S.ARCHIVED}),
    _S.PAPER_TRADING: frozenset({_S.PAPER_COMPLETE, _S.HALTED, _S.RETIRING, _S.FAILED}),
    _S.PAPER_COMPLETE: frozenset({_S.LIVE, _S.PAPER_TRADING, _S.ARCHIVED}),
    _S.LIVE: frozenset({_S.HALTED, _S.RETIRING, _S.FAILED}),
    _S.HALTED: frozenset({_S.PAPER_TRADING, _S.LIVE, _S.RETIRING, _S.FAILED}),
    _S.RETIRING: frozenset({_S.RETIRED, _S.RETIRING_BLOCKED}),
    _S.RETIRING_BLOCKED: frozenset({_S.RETIRING, _S.RETIRED}),
    _S.RETIRED: frozenset({_S.ARCHIVED}),
    _S.FAILED: frozenset({_S.RETIRING, _S.ARCHIVED}),
    _S.ARCHIVED: frozenset(),
}


def can_transition(frm: StrategyState, to: StrategyState) -> bool:
    return to in _ALLOWED.get(frm, frozenset())
