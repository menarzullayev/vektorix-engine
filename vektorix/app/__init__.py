"""Composition root: adapter wiring for backtest/paper/live (A-006).

The TradingSystem assembles persistence + broker + clock adapters with the Core
services and hosts the risk-gated entry flow. The same graph runs backtest, paper
and live — only the broker adapter changes (SimBroker vs MT5).
"""

from __future__ import annotations

from .composition import TradingSystem

__all__ = ["TradingSystem"]
