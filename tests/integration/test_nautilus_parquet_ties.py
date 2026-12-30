"""Golden tests: curated Parquet -> Nautilus keeps source order for same-timestamp ticks.

Covers the loading paths ChatGPT's audit asked for: single Parquet, several monthly files,
chunked loading, and the failure mode (chunks added out of order). Skipped without the `nautilus` extra.
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("nautilus_trader")

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.identifiers import Venue
from nautilus_trader.model.objects import Money
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

from vektorix.adapters.market_data import exness_ingest as ex
from vektorix.adapters.market_data import nautilus_quotes as nq

HEADER = '"Exness","Symbol","Timestamp","Bid","Ask"'


def _month_zip(path: Path, day: str, groups: list[list[int]]) -> Path:
    """Second-resolution month file: each group shares ONE timestamp; bids (points of 1e-5) are the payload.

    Prices are written as minimal text (repr of the rounded float), like the real source.
    """
    rows: list[str] = []
    for sec, group in enumerate(groups):
        ts = f"{day} 08:{sec // 60:02d}:{sec % 60:02d}.000Z"
        rows.extend(f'"exness","EURUSD","{ts}",{round(b / 1e5, 5)!r},{round((b + 10) / 1e5, 5)!r}' for b in group)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(path.name.replace(".zip", ".csv"), "\n".join([HEADER, *rows]) + "\n")
    return path


class _Recorder(Strategy):  # type: ignore[misc]
    def __init__(self, instrument_id: Any) -> None:
        super().__init__(StrategyConfig(strategy_id="REC-001"))
        self.instrument_id = instrument_id
        self.seen: list[int] = []

    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.instrument_id)

    def on_quote_tick(self, tick: Any) -> None:
        self.seen.append(round(float(tick.bid_price) * 1e5))


def _run(chunks: list[list[Any]], inst: Any, venue: Venue) -> list[int]:
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=venue, oms_type=OmsType.NETTING, account_type=AccountType.MARGIN, base_currency=USD, starting_balances=[Money(1_000_000, USD)])
    engine.add_instrument(inst)
    rec = _Recorder(inst.id)
    engine.add_strategy(rec)
    for ticks in chunks:
        engine.add_data(ticks)
    engine.run()
    out: list[int] = rec.seen
    engine.dispose()
    return out


@pytest.fixture
def env() -> tuple[Any, Venue]:
    venue = Venue("SIM")
    return TestInstrumentProvider.default_fx_ccy("EUR/USD", venue), venue


GROUPS_A = [[110_005, 110_004, 110_003, 110_002, 110_001], [110_100], [110_050, 110_049, 110_051, 110_048], [110_200, 110_199]]
GROUPS_B = [[111_005, 111_004, 111_006], [111_100, 111_099]]


def _curated(tmp_path: Path, name: str, day: str, groups: list[list[int]]) -> Path:
    meta, _ = ex.ingest_zip(_month_zip(tmp_path / name, day, groups), tmp_path / "out")
    assert meta["status"] != "FAIL" and meta["roundtrip_mismatch"] == {"ts": 0, "bid": 0, "ask": 0}, meta["reasons"]
    assert meta["max_rows_per_ts"] == max(len(g) for g in groups)  # the ties really are in the data
    return tmp_path / "out" / "EURUSD" / f"{name[-11:-4].replace('_', '-')}.parquet"


def test_single_parquet_preserves_descending_tie_order(tmp_path: Path, env: tuple[Any, Venue]) -> None:
    inst, venue = env
    p = _curated(tmp_path, "Exness_EURUSD_2016_01.zip", "2016-01-05", GROUPS_A)
    ts, bid, ask = nq.read_columns(p)
    got = _run([nq.to_quote_ticks(inst.id, ts, bid, ask, 5)], inst, venue)
    assert got == [b for g in GROUPS_A for b in g]


def test_two_monthly_files_loaded_in_order(tmp_path: Path, env: tuple[Any, Venue]) -> None:
    inst, venue = env
    p1 = _curated(tmp_path, "Exness_EURUSD_2016_01.zip", "2016-01-05", GROUPS_A)
    p2 = _curated(tmp_path, "Exness_EURUSD_2016_02.zip", "2016-02-02", GROUPS_B)
    chunks = [nq.to_quote_ticks(inst.id, *nq.read_columns(p), 5) for p in (p1, p2)]
    assert _run(chunks, inst, venue) == [b for g in GROUPS_A + GROUPS_B for b in g]


@pytest.mark.parametrize("max_rows", [1, 2, 3, 4, 100])
def test_chunked_loading_with_tie_safe_bounds(tmp_path: Path, env: tuple[Any, Venue], max_rows: int) -> None:
    inst, venue = env
    ts, bid, ask = nq.read_columns(_curated(tmp_path, "Exness_EURUSD_2016_01.zip", "2016-01-05", GROUPS_A))
    chunks = [nq.to_quote_ticks(inst.id, ts, bid, ask, 5, rows) for rows in nq.chunk_bounds(ts, max_rows)]
    assert _run(chunks, inst, venue) == [b for g in GROUPS_A for b in g]


def test_chunk_bounds_never_cut_a_tie_group(tmp_path: Path) -> None:
    ts, _, _ = nq.read_columns(_curated(tmp_path, "Exness_EURUSD_2016_01.zip", "2016-01-05", GROUPS_A))
    for _start, stop in nq.chunk_bounds(ts, 2):
        assert stop == len(ts) or ts[stop] != ts[stop - 1]
    assert [r for b in nq.chunk_bounds(ts, 2) for r in range(*b)] == list(range(len(ts)))  # full, disjoint cover


def test_negative_control_chunks_added_out_of_order_reorder_ties(tmp_path: Path, env: tuple[Any, Venue]) -> None:
    """Nautilus delivers equal timestamps in add_data CALL order, so loaders must add chunks in source order."""
    inst, venue = env
    ts, bid, ask = nq.read_columns(_curated(tmp_path, "Exness_EURUSD_2016_01.zip", "2016-01-05", [[110_005, 110_004, 110_003, 110_002, 110_001]]))
    first = nq.to_quote_ticks(inst.id, ts, bid, ask, 5, (0, 3))
    rest = nq.to_quote_ticks(inst.id, ts, bid, ask, 5, (3, 5))
    assert _run([first, rest], inst, venue) == [110_005, 110_004, 110_003, 110_002, 110_001]
    assert _run([rest, first], inst, venue) != [110_005, 110_004, 110_003, 110_002, 110_001]


def test_converter_rejects_parquet_with_lost_source_order(tmp_path: Path) -> None:
    import pyarrow as pa
    import pyarrow.parquet as pq

    p = _curated(tmp_path, "Exness_EURUSD_2016_01.zip", "2016-01-05", GROUPS_B)
    table = pq.read_table(p)
    broken = table.set_column(table.schema.get_field_index("seq"), "seq", pa.array(list(reversed(range(table.num_rows))), pa.uint32()))
    pq.write_table(broken, p)
    with pytest.raises(ValueError, match="source order lost"):
        nq.read_columns(p)
