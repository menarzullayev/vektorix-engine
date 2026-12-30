from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd

from scalp.core.events import Bar, Timeframe
from scalp.monitoring.logger import get_logger

_log = get_logger("data")


class ParquetCache:
    def __init__(self, base_dir: Path) -> None:
        self._base = base_dir
        self._base.mkdir(parents=True, exist_ok=True)

    def _path(self, symbol: str, tf: Timeframe, year_month: str) -> Path:
        d = self._base / symbol / tf.value
        d.mkdir(parents=True, exist_ok=True)
        return d / f"{year_month}.parquet"

    @staticmethod
    def _bars_to_df(bars: list[Bar]) -> pd.DataFrame:
        if not bars:
            return pd.DataFrame(
                columns=["time", "open", "high", "low", "close", "tick_volume", "real_volume", "spread"]
            )
        return pd.DataFrame(
            {
                "time": [b.time for b in bars],
                "open": [b.open for b in bars],
                "high": [b.high for b in bars],
                "low": [b.low for b in bars],
                "close": [b.close for b in bars],
                "tick_volume": [b.tick_volume for b in bars],
                "real_volume": [b.real_volume for b in bars],
                "spread": [b.spread for b in bars],
            }
        )

    @staticmethod
    def _df_to_bars(df: pd.DataFrame) -> list[Bar]:
        return [
            Bar(
                time=row.time.to_pydatetime() if hasattr(row.time, "to_pydatetime") else row.time,
                open=float(row.open),
                high=float(row.high),
                low=float(row.low),
                close=float(row.close),
                tick_volume=int(row.tick_volume),
                real_volume=int(row.real_volume),
                spread=int(row.spread),
            )
            for row in df.itertuples(index=False)
        ]

    def write_month(self, symbol: str, tf: Timeframe, year_month: str, bars: list[Bar]) -> None:
        if not bars:
            return
        path = self._path(symbol, tf, year_month)
        df = self._bars_to_df(bars)
        df.to_parquet(path, index=False)
        _log.debug("Wrote {} bars to {}", len(bars), path)

    def read_month(self, symbol: str, tf: Timeframe, year_month: str) -> list[Bar]:
        path = self._path(symbol, tf, year_month)
        if not path.exists():
            return []
        df = pd.read_parquet(path)
        return self._df_to_bars(df)

    def read_range(
        self,
        symbol: str,
        tf: Timeframe,
        start: datetime,
        end: datetime,
    ) -> list[Bar]:
        bars: list[Bar] = []
        current = datetime(start.year, start.month, 1, tzinfo=start.tzinfo)
        while current <= end:
            ym = f"{current.year:04d}-{current.month:02d}"
            bars.extend(self.read_month(symbol, tf, ym))
            current = self._next_month(current)
        return [b for b in bars if start <= b.time <= end]

    @staticmethod
    def _next_month(dt: datetime) -> datetime:
        if dt.month == 12:
            return datetime(dt.year + 1, 1, 1, tzinfo=dt.tzinfo)
        return datetime(dt.year, dt.month + 1, 1, tzinfo=dt.tzinfo)
