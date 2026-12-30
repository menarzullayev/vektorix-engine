"""BT-1 Historical Replay Harness.

Validates VektoriX architecture and accounting logic under historical bar replay.
Components: MockClock · SyntheticBarBuilder · Mt5HistoricalFetcher ·
BarReplayEngine · SimpleMAStrategy · BacktestRunner · BacktestResult.
"""

from .clock import MockClock
from .data import Mt5HistoricalFetcher, build_synthetic_bars, fetch_multi_tf
from .engine import BarReplayEngine
from .runner import BacktestResult, BacktestRunner, TradeRecord
from .strategy import SimpleMAStrategy, StrategyProtocol

__all__ = [
    "BacktestResult",
    "BacktestRunner",
    "BarReplayEngine",
    "MockClock",
    "Mt5HistoricalFetcher",
    "SimpleMAStrategy",
    "StrategyProtocol",
    "TradeRecord",
    "build_synthetic_bars",
    "fetch_multi_tf",
]
