"""Golden test: NautilusTrader must deliver quote ticks sharing one timestamp in source (seq) order.

2016 Exness files carry up to ~57 ticks per truncated second; the backtest must not reorder them.
Skipped when the optional `nautilus` extra is not installed. Never invents millisecond timestamps.
"""

from __future__ import annotations

import random
from typing import Any

import pytest

pytest.importorskip("nautilus_trader")

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.data import QuoteTick
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

T0 = 1_700_000_000_000_000_000
SECOND = 1_000_000_000


class _Recorder(Strategy):  # type: ignore[misc]
    def __init__(self, instrument_id: Any) -> None:
        super().__init__(StrategyConfig(strategy_id="REC-001"))
        self.instrument_id = instrument_id
        self.seen: list[tuple[int, int]] = []

    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.instrument_id)

    def on_quote_tick(self, tick: Any) -> None:
        self.seen.append((int(tick.ts_event), round(float(tick.bid_price) * 1e5)))


def _run(groups: list[list[int]]) -> list[tuple[int, int]]:
    """groups: one list of bid points (1e-5) per timestamp second; ties = ticks in the same group."""
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    venue = Venue("SIM")
    engine.add_venue(
        venue=venue, oms_type=OmsType.NETTING, account_type=AccountType.MARGIN, base_currency=USD,
        starting_balances=[Money(1_000_000, USD)],
    )
    inst = TestInstrumentProvider.default_fx_ccy("EUR/USD", venue)
    engine.add_instrument(inst)
    ticks = []
    for second, group in enumerate(groups):
        ts = T0 + second * SECOND
        for bid in group:
            ticks.append(QuoteTick(inst.id, Price(bid / 1e5, 5), Price((bid + 10) / 1e5, 5),
                                   Quantity.from_int(1), Quantity.from_int(1), ts, ts))
    engine.add_data(ticks)
    rec = _Recorder(inst.id)
    engine.add_strategy(rec)
    engine.run()
    out = rec.seen
    engine.dispose()
    return out


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_ties_are_delivered_in_source_order(seed: int) -> None:
    rng = random.Random(seed)
    groups = [[110_000 + rng.randrange(0, 900) for _ in range(rng.choice([1, 2, 5, 50]))] for _ in range(20)]
    expected = [(T0 + s * SECOND, bid) for s, g in enumerate(groups) for bid in g]
    assert _run(groups) == expected


def test_reversed_tie_order_is_reversed_in_output() -> None:
    """Negative control: a different source order must give a different delivery order (not a sorted one)."""
    up = [[110_001, 110_002, 110_003]]
    down = [[110_003, 110_002, 110_001]]
    assert [b for _, b in _run(up)] == [110_001, 110_002, 110_003]
    assert [b for _, b in _run(down)] == [110_003, 110_002, 110_001]
