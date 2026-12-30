"""Dukascopy historical bid/ask tick source (D-004, D-012).

Dukascopy publishes one LZMA-compressed ``.bi5`` file per instrument-hour:
``https://datafeed.dukascopy.com/datafeed/{SYMBOL}/{YYYY}/{MM0}/{DD}/{HH}h_ticks.bi5``
where ``MM0`` is the zero-based month (January = ``00``). An empty body means "no ticks
in that hour" (weekend, holiday). Each record is 20 bytes, big-endian:

    uint32  milliseconds since the start of the hour
    uint32  ask price in points
    uint32  bid price in points
    float32 ask volume
    float32 bid volume

Prices are integers scaled by ``point_scale`` (e.g. 1e5 for EURUSD). The scale is a
property of the instrument; it is verified against plausible price ranges by
``sanity_check`` rather than trusted blindly.

This module only reads public market data; it never executes downloaded content.
"""

from __future__ import annotations

import lzma
import struct
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import pairwise

BASE_URL = "https://datafeed.dukascopy.com/datafeed"
RECORD = struct.Struct(">IIIff")
USER_AGENT = "vektorix-research/0.1 (historical data backfill)"


@dataclass(frozen=True)
class Instrument:
    symbol: str
    point_scale: float
    plausible_min: float  # sanity bounds for decoded mid prices (whole history)
    plausible_max: float


INSTRUMENTS: dict[str, Instrument] = {
    "EURUSD": Instrument("EURUSD", 1e5, 0.8, 1.7),
    "GBPUSD": Instrument("GBPUSD", 1e5, 1.0, 2.2),
    "XAUUSD": Instrument("XAUUSD", 1e3, 900.0, 6000.0),
}


@dataclass(frozen=True)
class Tick:
    ts_ms: int  # Unix epoch milliseconds, UTC
    bid: float
    ask: float
    bid_volume: float
    ask_volume: float


def hour_url(symbol: str, hour_start: datetime) -> str:
    """Build the .bi5 URL for one UTC hour (month is zero-based in the path)."""
    if hour_start.tzinfo is None or hour_start.utcoffset() != timedelta(0):
        raise ValueError("hour_start must be timezone-aware UTC")
    if hour_start.minute or hour_start.second or hour_start.microsecond:
        raise ValueError("hour_start must be aligned to the hour")
    return (
        f"{BASE_URL}/{symbol}/{hour_start.year:04d}/{hour_start.month - 1:02d}/"
        f"{hour_start.day:02d}/{hour_start.hour:02d}h_ticks.bi5"
    )


def decode_bi5(payload: bytes, hour_start: datetime, point_scale: float) -> list[Tick]:
    """Decode one hour of compressed ticks. Empty payload -> no ticks."""
    if not payload:
        return []
    raw = lzma.decompress(payload)
    if len(raw) % RECORD.size:
        raise ValueError(f"corrupt bi5: {len(raw)} bytes is not a multiple of {RECORD.size}")
    base_ms = int(hour_start.timestamp() * 1000)
    ticks: list[Tick] = []
    for ms, ask_pts, bid_pts, ask_vol, bid_vol in RECORD.iter_unpack(raw):
        if ms >= 3_600_000:
            raise ValueError(f"tick offset {ms} ms outside the hour")
        ticks.append(Tick(base_ms + ms, bid_pts / point_scale, ask_pts / point_scale, bid_vol, ask_vol))
    return ticks


def fetch_hour(symbol: str, hour_start: datetime, *, retries: int = 4, timeout: float = 30.0) -> bytes:
    """Download one hour; returns b"" for hours without data (HTTP 404 or empty body)."""
    url = hour_url(symbol, hour_start)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # fixed https host
                return bytes(response.read())
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return b""
            if attempt == retries:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries:
                raise
        time.sleep(min(30.0, 1.5 * 2**attempt))
    raise RuntimeError("unreachable")


def sanity_check(ticks: list[Tick], instrument: Instrument) -> list[str]:
    """Return human-readable problems (empty list = looks sane)."""
    problems: list[str] = []
    if not ticks:
        return problems
    crossed = sum(1 for t in ticks if t.bid > t.ask)
    if crossed:
        problems.append(f"{crossed} ticks with bid > ask")
    mids = [(t.bid + t.ask) / 2 for t in ticks]
    lo, hi = min(mids), max(mids)
    if lo < instrument.plausible_min or hi > instrument.plausible_max:
        problems.append(
            f"mid range {lo:.5f}..{hi:.5f} outside plausible {instrument.plausible_min}..{instrument.plausible_max}"
            " (wrong point_scale?)"
        )
    if any(b.ts_ms < a.ts_ms for a, b in pairwise(ticks)):
        problems.append("timestamps not monotonic")
    return problems


def hours_in_range(start: datetime, end: datetime) -> list[datetime]:
    """UTC hour starts in [start, end)."""
    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("start/end must be timezone-aware")
    cur = start.astimezone(UTC).replace(minute=0, second=0, microsecond=0)
    out: list[datetime] = []
    while cur < end:
        out.append(cur)
        cur += timedelta(hours=1)
    return out
