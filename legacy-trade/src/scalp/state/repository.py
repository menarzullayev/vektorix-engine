from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from scalp.monitoring.logger import get_logger

_log = get_logger("state")


_SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
    signal_id TEXT PRIMARY KEY,
    timestamp TEXT NOT NULL,
    symbol TEXT NOT NULL,
    direction TEXT NOT NULL,
    entry_price REAL NOT NULL,
    sl_price REAL NOT NULL,
    tp_prices_json TEXT NOT NULL,
    tier TEXT NOT NULL,
    confluence_score INTEGER NOT NULL,
    confluence_max INTEGER NOT NULL,
    confluence_breakdown_json TEXT NOT NULL,
    setup_type TEXT NOT NULL,
    reason TEXT NOT NULL,
    htf_bias TEXT NOT NULL,
    killzone TEXT,
    in_silver_bullet INTEGER NOT NULL,
    accepted INTEGER NOT NULL,
    rejection_reason TEXT
);

CREATE TABLE IF NOT EXISTS positions (
    ticket INTEGER PRIMARY KEY,
    signal_id TEXT NOT NULL,
    tier_index INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    lot_size REAL NOT NULL,
    entry_price REAL NOT NULL,
    sl_price REAL,
    tp_price REAL,
    magic INTEGER NOT NULL,
    time_open TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
);

CREATE TABLE IF NOT EXISTS trade_records (
    ticket INTEGER PRIMARY KEY,
    signal_id TEXT NOT NULL,
    tier_index INTEGER NOT NULL,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    lot_size REAL NOT NULL,
    entry_price REAL NOT NULL,
    exit_price REAL NOT NULL,
    sl_price REAL,
    tp_price REAL,
    profit REAL NOT NULL,
    swap REAL NOT NULL DEFAULT 0,
    commission REAL NOT NULL DEFAULT 0,
    magic INTEGER NOT NULL,
    time_open TEXT NOT NULL,
    time_close TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL,
    won INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS equity (
    timestamp TEXT NOT NULL,
    balance REAL NOT NULL,
    equity REAL NOT NULL,
    margin REAL NOT NULL,
    margin_free REAL NOT NULL,
    PRIMARY KEY (timestamp)
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    event_type TEXT NOT NULL,
    payload_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_trade_records_time_close ON trade_records (time_close);
CREATE INDEX IF NOT EXISTS idx_trade_records_signal ON trade_records (signal_id);
CREATE INDEX IF NOT EXISTS idx_events_type ON events (event_type);
"""


class Repository:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path, timeout=10.0, isolation_level=None)
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def insert_signal(
        self,
        signal_id: str,
        timestamp: datetime,
        symbol: str,
        direction: str,
        entry_price: float,
        sl_price: float,
        tp_prices: list[float],
        tier: str,
        confluence_score: int,
        confluence_max: int,
        confluence_breakdown: dict[str, int],
        setup_type: str,
        reason: str,
        htf_bias: str,
        killzone: str | None,
        in_silver_bullet: bool,
        accepted: bool,
        rejection_reason: str = "",
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """INSERT OR IGNORE INTO signals VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )""",
                (
                    signal_id,
                    timestamp.isoformat(),
                    symbol,
                    direction,
                    entry_price,
                    sl_price,
                    json.dumps(tp_prices),
                    tier,
                    confluence_score,
                    confluence_max,
                    json.dumps(confluence_breakdown),
                    setup_type,
                    reason,
                    htf_bias,
                    killzone,
                    int(in_silver_bullet),
                    int(accepted),
                    rejection_reason,
                ),
            )

    def insert_position(
        self,
        ticket: int,
        signal_id: str,
        tier_index: int,
        symbol: str,
        side: str,
        lot_size: float,
        entry_price: float,
        sl_price: float | None,
        tp_price: float | None,
        magic: int,
        time_open: datetime,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO positions VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open'
                )""",
                (
                    ticket,
                    signal_id,
                    tier_index,
                    symbol,
                    side,
                    lot_size,
                    entry_price,
                    sl_price,
                    tp_price,
                    magic,
                    time_open.isoformat(),
                ),
            )

    def close_position(self, ticket: int) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE positions SET status='closed' WHERE ticket=?", (ticket,)
            )

    def get_open_positions(self) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return list(conn.execute("SELECT * FROM positions WHERE status='open'"))

    def get_position(self, ticket: int) -> sqlite3.Row | None:
        with self._connect() as conn:
            cur = conn.execute("SELECT * FROM positions WHERE ticket=?", (ticket,))
            return cur.fetchone()

    def insert_trade_record(
        self,
        ticket: int,
        signal_id: str,
        tier_index: int,
        symbol: str,
        side: str,
        lot_size: float,
        entry_price: float,
        exit_price: float,
        sl_price: float | None,
        tp_price: float | None,
        profit: float,
        swap: float,
        commission: float,
        magic: int,
        time_open: datetime,
        time_close: datetime,
        won: bool,
    ) -> None:
        duration = int((time_close - time_open).total_seconds())
        with self._connect() as conn:
            conn.execute(
                """INSERT OR REPLACE INTO trade_records VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )""",
                (
                    ticket,
                    signal_id,
                    tier_index,
                    symbol,
                    side,
                    lot_size,
                    entry_price,
                    exit_price,
                    sl_price,
                    tp_price,
                    profit,
                    swap,
                    commission,
                    magic,
                    time_open.isoformat(),
                    time_close.isoformat(),
                    duration,
                    int(won),
                ),
            )

    def trade_records_since(self, since_iso: str) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return list(
                conn.execute(
                    "SELECT * FROM trade_records WHERE time_close >= ? ORDER BY time_close DESC",
                    (since_iso,),
                )
            )

    def all_trade_records(self, limit: int = 100) -> list[sqlite3.Row]:
        with self._connect() as conn:
            return list(
                conn.execute(
                    "SELECT * FROM trade_records ORDER BY time_close DESC LIMIT ?",
                    (limit,),
                )
            )

    def setup_type_stats(self, setup_type: str, lookback: int = 30) -> tuple[int, int, float]:
        with self._connect() as conn:
            rows = list(
                conn.execute(
                    """SELECT t.won FROM trade_records t
                       JOIN signals s ON t.signal_id = s.signal_id
                       WHERE s.setup_type = ?
                       ORDER BY t.time_close DESC
                       LIMIT ?""",
                    (setup_type, lookback),
                )
            )
        samples = len(rows)
        wins = sum(1 for r in rows if r["won"] == 1)
        wr = wins / samples if samples > 0 else 0.5
        return samples, wins, wr

    def setup_type_smoothed_wr(
        self,
        setup_type: str,
        lookback: int = 30,
        prior_alpha: float = 4.0,
        prior_beta: float = 4.0,
    ) -> tuple[int, float]:
        samples, wins, _ = self.setup_type_stats(setup_type, lookback)
        losses = samples - wins
        smoothed = (prior_alpha + wins) / (prior_alpha + prior_beta + wins + losses)
        return samples, smoothed

    def insert_equity_snapshot(
        self,
        timestamp: datetime,
        balance: float,
        equity: float,
        margin: float,
        margin_free: float,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO equity VALUES (?, ?, ?, ?, ?)",
                (timestamp.isoformat(), balance, equity, margin, margin_free),
            )

    def append_event(
        self,
        timestamp: datetime,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO events (timestamp, event_type, payload_json) VALUES (?, ?, ?)",
                (timestamp.isoformat(), event_type, json.dumps(payload, default=str)),
            )
