"""Strategy lifecycle states + run mode (E2 canonical 12-state model)."""

from __future__ import annotations

import enum


class StrategyState(enum.Enum):
    """The 12 canonical lifecycle states of a Strategy Instance (E2)."""

    IDEA = "IDEA"
    BACKTESTING = "BACKTESTING"
    BACKTEST_COMPLETE = "BACKTEST_COMPLETE"
    PAPER_TRADING = "PAPER_TRADING"
    PAPER_COMPLETE = "PAPER_COMPLETE"
    LIVE = "LIVE"
    HALTED = "HALTED"
    RETIRING = "RETIRING"
    RETIRING_BLOCKED = "RETIRING_BLOCKED"
    RETIRED = "RETIRED"
    FAILED = "FAILED"
    ARCHIVED = "ARCHIVED"


class RunMode(enum.Enum):
    """The mode a RunResult was produced in (backtest vs paper)."""

    BACKTEST = "BACKTEST"
    PAPER = "PAPER"
