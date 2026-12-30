"""``trials.load_ticks`` (preallocated, month by month) and ``trials.ny_close_clock`` (block by block) must return exactly
what the straightforward concatenation / whole-array call returns."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest import trials

_MONTH_MS = {"2016-01": 1_451_606_400_000, "2016-02": 1_454_284_800_000, "2016-03": 1_456_790_400_000}


def _write_month(root: Path, symbol: str, month: str, n: int, digits: int, seed: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    ts = _MONTH_MS[month] + np.cumsum(rng.integers(1, 5_000, n)).astype(np.int64)
    bid = (110_000 + np.cumsum(rng.integers(-5, 6, n))).astype(np.int64)
    ask = bid + rng.integers(0, 30, n)
    schema = pa.schema([("ts", pa.timestamp("ms", tz="UTC")), ("bid_i", pa.int64()), ("ask_i", pa.int64())],
                       metadata={b"vektorix.price_decimals": str(digits).encode()})
    table = pa.table({"ts": pa.array(ts, type=pa.timestamp("ms", tz="UTC")), "bid_i": bid, "ask_i": ask}, schema=schema)
    (root / symbol).mkdir(parents=True, exist_ok=True)
    pq.write_table(table, root / symbol / f"{month}.parquet")
    return ts, bid, ask


def test_load_ticks_equals_the_straightforward_concatenation(tmp_path: Path) -> None:
    sizes = {"2016-01": 1_000, "2016-02": 1, "2016-03": 2_500}
    parts = [_write_month(tmp_path, "EURUSD", m, n, 5, seed) for seed, (m, n) in enumerate(sizes.items())]
    ts, bid, ask, digits = trials.load_ticks(tmp_path, "EURUSD", list(sizes))
    assert digits == 5
    for got, k in ((ts, 0), (bid, 1), (ask, 2)):
        want = np.concatenate([p[k] for p in parts])
        assert got.dtype == np.int64 and got.shape == want.shape and np.array_equal(got, want)
    # the order of the months is the order asked for, not the sorted order
    ts2, bid2, _, _ = trials.load_ticks(tmp_path, "EURUSD", ["2016-03", "2016-01"])
    assert np.array_equal(ts2, np.concatenate([parts[2][0], parts[0][0]])) and np.array_equal(bid2, np.concatenate([parts[2][1], parts[0][1]]))


def test_load_ticks_rejects_an_empty_month_list_and_a_missing_file(tmp_path: Path) -> None:
    _write_month(tmp_path, "EURUSD", "2016-01", 10, 5, 0)
    with pytest.raises(ValueError, match="no months"):
        trials.load_ticks(tmp_path, "EURUSD", [])
    with pytest.raises(FileNotFoundError):
        trials.load_ticks(tmp_path, "EURUSD", ["2016-01", "2016-02"])


def test_load_ticks_returns_the_digits_of_the_last_month(tmp_path: Path) -> None:
    _write_month(tmp_path, "XAUUSD", "2016-01", 5, 2, 1)
    _write_month(tmp_path, "XAUUSD", "2016-02", 5, 3, 2)
    assert trials.load_ticks(tmp_path, "XAUUSD", ["2016-01", "2016-02"])[3] == 3


def test_ny_close_clock_equals_the_whole_array_call(monkeypatch: pytest.MonkeyPatch) -> None:
    rng = np.random.default_rng(7)
    # across both DST changes of 2016 (13 March, 6 November)
    ts = np.sort(rng.integers(1_451_606_400_000, 1_480_550_400_000, 5_003)).astype(np.int64)
    monkeypatch.setattr(trials, "NY_CLOCK_BLOCK", 1_000)  # 6 blocks, the last one short
    got = trials.ny_close_clock(ts)
    assert got.dtype == np.int64 and np.array_equal(got, mt.ny_close_server_ms_np(ts))
