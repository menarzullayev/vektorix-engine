"""HistoricalDataFetcher and SyntheticBarBuilder (BT-1).

Two data sources:
  * ``SyntheticBarBuilder`` — fully deterministic offline bars (CI / unit tests).
    No MT5 dependency; uses a fixed pseudo-random walk so tests are reproducible.
  * ``Mt5HistoricalFetcher`` — wraps MT5 ``copy_rates_from`` (MT5 module injected,
    not imported at top — same pattern as Mt5Adapter so the wheel absence on Linux
    does not break imports/type-checking).

The MT5 fetcher is only instantiated at runtime under Wine; tests use the
synthetic builder.

BT-1 target: 6-month XAUUSD H1 replay.  H1 ≈ 4 320 bars / 6 months.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from vektorix.core.shared_kernel import Instrument, Price, Timestamp
from vektorix.ports.market_data import Bar, Timeframe

# ── Synthetic (offline / CI) ─────────────────────────────────────────────────

def _lcg(seed: int) -> LCG:
    return LCG(seed)


class LCG:
    """Tiny deterministic pseudo-random generator (no stdlib random needed)."""

    _A = 1664525
    _C = 1013904223
    _M = 2**32

    def __init__(self, seed: int) -> None:
        self._state = seed & (self._M - 1)

    def next_float(self) -> float:
        self._state = (self._A * self._state + self._C) % self._M
        return self._state / self._M


def build_synthetic_bars(
    instrument: Instrument,
    timeframe: Timeframe,
    start: Timestamp,
    count: int,
    *,
    base_price: Decimal = Decimal("1900"),
    volatility: Decimal = Decimal("3"),
    seed: int = 42,
) -> list[Bar]:
    """Return ``count`` deterministic OHLCV bars starting at ``start``.

    Uses a seeded LCG walk — no stdlib random, no Date.now() — so identical
    inputs always produce identical bars (replay determinism, BT-1 Functional AC-3).
    """
    _TF_MINUTES = {
        Timeframe.M1: 1,
        Timeframe.M5: 5,
        Timeframe.M15: 15,
        Timeframe.M30: 30,
        Timeframe.H1: 60,
        Timeframe.H4: 240,
        Timeframe.D1: 1440,
        Timeframe.W1: 10080,
    }
    step = timedelta(minutes=_TF_MINUTES[timeframe])
    rng = _lcg(seed)
    bars: list[Bar] = []
    close = base_price

    for i in range(count):
        ts = Timestamp(start.value + step * i)
        # random walk: ±volatility * U[-1, 1]
        change = volatility * Decimal(str(rng.next_float() * 2 - 1))
        open_ = close
        close = max(Decimal("0.01"), open_ + change)

        noise_hi = abs(volatility) * Decimal(str(rng.next_float() * 0.5))
        noise_lo = abs(volatility) * Decimal(str(rng.next_float() * 0.5))
        high = max(open_, close) + noise_hi
        low = min(open_, close) - noise_lo

        vol = Decimal(str(int(rng.next_float() * 500 + 50)))

        bars.append(
            Bar(
                instrument=instrument,
                timeframe=timeframe,
                timestamp=ts,
                open=Price(open_),
                high=Price(high),
                low=Price(low),
                close=Price(close),
                volume=vol,
            )
        )
    return bars


# ── MT5 fetcher (Wine runtime only) ──────────────────────────────────────────

@dataclass(frozen=True, slots=True)
class Mt5HistoricalFetcher:
    """Wraps MT5 ``copy_rates_from`` — MT5 module is injected, not imported here.

    Usage (Wine runtime only):
        import MetaTrader5 as mt5
        mt5.initialize()
        fetcher = Mt5HistoricalFetcher(mt5)
        bars = fetcher.fetch(Instrument("XAUUSD"), Timeframe.H1, start_ts, end_ts)
    """

    _mt5: Any  # MetaTrader5 module, injected

    _TF_MAP: dict[Timeframe, int] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        tf_map = {
            Timeframe.M1: 1,    # TIMEFRAME_M1
            Timeframe.M5: 5,
            Timeframe.M15: 15,
            Timeframe.M30: 30,
            Timeframe.H1: 16385,  # mt5.TIMEFRAME_H1
            Timeframe.H4: 16388,
            Timeframe.D1: 16408,
            Timeframe.W1: 32769,
        }
        object.__setattr__(self, "_TF_MAP", tf_map)

    def fetch(
        self,
        instrument: Instrument,
        timeframe: Timeframe,
        start: Timestamp,
        end: Timestamp,
    ) -> list[Bar]:
        mt5 = self._mt5
        tf_const = self._TF_MAP.get(timeframe)
        if tf_const is None:
            raise ValueError(f"unsupported timeframe: {timeframe}")

        rates = mt5.copy_rates_range(instrument.symbol, tf_const, start.value, end.value)
        if rates is None or len(rates) == 0:
            return []

        bars: list[Bar] = []
        for r in rates:
            ts = Timestamp(datetime.fromtimestamp(float(r["time"]), tz=UTC))
            open_ = Decimal(str(r["open"]))
            high = Decimal(str(r["high"]))
            low = Decimal(str(r["low"]))
            close = Decimal(str(r["close"]))
            vol = Decimal(str(r["tick_volume"]))

            try:
                bar = Bar(
                    instrument=instrument,
                    timeframe=timeframe,
                    timestamp=ts,
                    open=Price(open_),
                    high=Price(high),
                    low=Price(low),
                    close=Price(close),
                    volume=vol,
                )
                bars.append(bar)
            except Exception:
                # malformed bar — skip rather than poison the replay
                continue

        return bars


def fetch_multi_tf(
    fetcher: Mt5HistoricalFetcher,
    instrument: Instrument,
    start: Timestamp,
    end: Timestamp,
    *,
    timeframes: list[Timeframe] | None = None,
) -> dict[Timeframe, list[Bar]]:
    """Fetch all ICT timeframes for one instrument over [start, end].

    Skips timeframes that return 0 bars (e.g. W1 over a short window).
    Default timeframes: M1/M5/M15/H1/H4/D1/W1 (all ICT-supported TFs).
    """
    if timeframes is None:
        timeframes = [
            Timeframe.M1, Timeframe.M5, Timeframe.M15,
            Timeframe.H1, Timeframe.H4, Timeframe.D1, Timeframe.W1,
        ]
    result: dict[Timeframe, list[Bar]] = {}
    for tf in timeframes:
        bars = fetcher.fetch(instrument, tf, start, end)
        if bars:
            result[tf] = bars
    return result
