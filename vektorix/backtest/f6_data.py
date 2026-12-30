"""F6 data layer: curated Exness tick months -> integer ticks, and closed H4 bars on the NY-close grid. No signal, no P/L here.

``load_ticks`` reads only months inside the F6 window (2016-10 .. 2026-10; anything else raises before a file is opened).
``h4_bars`` builds bid bars on the NY-close server clock (a day starts 17:00 New York, H4 bars open at NY 17, 21, 01, 05, 09, 13)
and returns their UTC open times, so DST needs no special case: the offset between the two clocks is constant inside a bar and
changes only on the two Sundays when FX is closed. The last bar of the input is dropped (it may be incomplete); an interval
without ticks produces no bar. ``bar_audit`` reports structure only (grid hours, bar spacing, bars per week).
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from numpy.typing import NDArray

from vektorix.backtest.mt5_ticks import ny_close_server_ms_np
from vektorix.backtest.trials import month_range

H4_MS = 14_400_000
FIRST_MONTH, LAST_MONTH = "2016-10", "2026-10"
_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
GRID_HOURS_NY = (17, 21, 1, 5, 9, 13)
Ticks = tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64], NDArray[np.uint16]]


def check_months(first: str, last: str) -> list[str]:
    if (
        not (_MONTH.fullmatch(first[:7]) and _MONTH.fullmatch(last[:7]))
        or len(first) != 7
        or len(last) != 7
    ):
        raise ValueError("months must look like YYYY-MM")
    if first < FIRST_MONTH or last > LAST_MONTH or first > last:
        raise PermissionError(
            f"F6 may read {FIRST_MONTH} .. {LAST_MONTH} only, asked {first} .. {last}"
        )
    return month_range(first, last)


DAY_MS = 86_400_000
EARLY_OPEN_FROM_MS = (
    23 * 3_600_000
)  # server clock 23:00 = 16:00 New York: the hour in which the broker's week sometimes opened early


def clean_ticks(ts_ms: NDArray[np.int64]) -> tuple[NDArray[np.bool_], dict[str, int]]:
    """Mask of the ticks to KEEP and the counts of what is dropped, decided by the NY-close server clock (day starts 17:00 New York).

    * server Saturday (New York Friday 17:00 .. Saturday 17:00): quotes after the close of the week: dropped (``saturday``);
    * server Sunday (New York Saturday 17:00 .. Sunday 17:00): only the hour 16:00-17:00 New York of the Sunday is kept, it is the
      real early open of the broker's week in the winters 2016-2019 (``sunday_early_kept``); every other Sunday tick is dropped
      (``sunday_other``). Kept early ticks join the first H4 bar of the week in ``h4_bars`` (that bar still closes at its usual time).

    Only the ticks near a weekend are converted to New York time; the others cannot be affected.
    """
    n = len(ts_ms)
    keep = np.ones(n, dtype=bool)
    days = ts_ms // DAY_MS
    wd = (days + 3) % 7  # UTC weekday, Monday = 0
    hour = (ts_ms % DAY_MS) // 3_600_000
    cand = np.flatnonzero(((wd == 4) & (hour >= 19)) | (wd == 5) | (wd == 6))
    out = {"saturday": 0, "sunday_early_kept": 0, "sunday_other": 0}
    if cand.size:
        srv = ny_close_server_ms_np(ts_ms[cand])
        sday = (srv // DAY_MS + 3) % 7  # server weekday
        tod = srv % DAY_MS
        sat = sday == 5
        sun = sday == 6
        early = sun & (tod >= EARLY_OPEN_FROM_MS)
        drop = sat | (sun & ~early)
        keep[cand[drop]] = False
        out = {
            "saturday": int(sat.sum()),
            "sunday_early_kept": int(early.sum()),
            "sunday_other": int((sun & ~early).sum()),
        }
    return keep, out


def load_ticks(
    root: Path, symbol: str, first: str, last: str, report: dict[str, int] | None = None
) -> Ticks:
    """``(ts_ms, bid_i, ask_i, flags)`` of the months ``first .. last`` after ``clean_ticks``, in file order; ticks must not go back in
    time. ``report``: counts of dropped / kept weekend ticks are ADDED into it. Bars and replay both read ticks only through here."""
    months = check_months(first, last)
    parts: list[
        tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64], NDArray[np.uint16]]
    ] = []
    for m in months:
        t = pq.read_table(root / symbol / f"{m}.parquet", columns=["ts", "bid_i", "ask_i", "flags"])
        ts = (
            t.column("ts")
            .cast(pa.timestamp("ms", tz="UTC"))
            .cast(pa.int64())
            .to_numpy()
            .astype(np.int64)
        )
        keep, counts = clean_ticks(ts)
        if report is not None:
            for k, v in counts.items():
                report[k] = report.get(k, 0) + v
        parts.append(
            (
                ts[keep],
                t.column("bid_i").to_numpy().astype(np.int64)[keep],
                t.column("ask_i").to_numpy().astype(np.int64)[keep],
                t.column("flags").to_numpy().astype(np.uint16)[keep],
            )
        )
    ts, bid, ask, fl = (np.concatenate(c) for c in zip(*parts, strict=True))
    if len(ts) > 1 and np.any(np.diff(ts) < 0):
        raise ValueError(f"{symbol}: ticks go back in time")
    return ts, bid, ask, fl


def _agg(ts_ms: NDArray[np.int64], bid_i: NDArray[np.int64], frame_ms: int) -> pd.DataFrame:
    """Partial bars of one tick chunk, indexed by server-clock key (a bar can be split between two chunks)."""
    if len(ts_ms) != len(bid_i):
        raise ValueError("ts_ms and bid_i differ in length")
    srv = ny_close_server_ms_np(ts_ms)
    key = srv // frame_ms * frame_ms
    early = (
        srv // DAY_MS + 3
    ) % 7 == 6  # only the kept early-open ticks of the server Sunday reach here (``clean_ticks``)
    key = np.where(
        early, (srv // DAY_MS + 1) * DAY_MS, key
    )  # the first bar of Monday; it opens and closes at its usual time
    df = pd.DataFrame({"k": key, "off": srv - ts_ms, "p": bid_i})
    g = df.groupby("k", sort=True)
    return g.agg(
        open=("p", "first"),
        high=("p", "max"),
        low=("p", "min"),
        close=("p", "last"),
        ticks=("p", "count"),
        off=("off", "first"),
    )


def _finish(agg: pd.DataFrame) -> dict[str, NDArray[np.int64]]:
    agg = agg.iloc[:-1]  # the last interval may be incomplete
    out = {"open_ms": agg.index.to_numpy(dtype=np.int64) - agg["off"].to_numpy(dtype=np.int64)}
    for c in ("open", "high", "low", "close", "ticks"):
        out[c] = agg[c].to_numpy(dtype=np.int64)
    return out


def h4_bars(
    ts_ms: NDArray[np.int64], bid_i: NDArray[np.int64], frame_ms: int = H4_MS
) -> dict[str, NDArray[np.int64]]:
    """Closed H4 bars: ``open_ms`` (UTC), ``open``, ``high``, ``low``, ``close`` (bid), ``ticks``."""
    return _finish(_agg(ts_ms, bid_i, frame_ms))


def h4_bars_months(
    root: Path,
    symbol: str,
    first: str,
    last: str,
    frame_ms: int = H4_MS,
    report: dict[str, int] | None = None,
) -> dict[str, NDArray[np.int64]]:
    """Bars of a month range without holding all ticks: each month is aggregated, a bar split by a month boundary is merged."""
    parts = []
    for m in check_months(first, last):
        ts, bid, _, _ = load_ticks(root, symbol, m, m, report)
        parts.append(_agg(ts, bid, frame_ms))
    allp = pd.concat(parts)
    g = allp.groupby(level=0, sort=True)
    agg = g.agg(
        open=("open", "first"),
        high=("high", "max"),
        low=("low", "min"),
        close=("close", "last"),
        ticks=("ticks", "sum"),
        off=("off", "first"),
    )
    return _finish(agg)


def digits_of(root: Path, symbol: str, month: str) -> int:
    meta = pq.read_schema(root / symbol / f"{month}.parquet").metadata or {}
    return int(meta[b"vektorix.price_decimals"])


def bar_audit(open_ms: NDArray[np.int64], frame_ms: int = H4_MS) -> dict[str, object]:
    """Structure of a bar grid (no prices): bars off the NY grid hours, spacing histogram, bars per FX week."""
    ny = pd.to_datetime(open_ms, unit="ms", utc=True).tz_convert("America/New_York")
    off_grid = int((~np.isin(ny.hour, GRID_HOURS_NY) | (ny.minute != 0)).sum())
    d = np.diff(open_ms)
    spacing = {
        int(v): int(c)
        for v, c in zip(*np.unique(d[d <= 2 * frame_ms], return_counts=True), strict=True)
    }
    long_gaps = int((d > 2 * frame_ms).sum())
    wk = pd.Series(1, index=ny.tz_localize(None) + pd.Timedelta(hours=7)).resample("W-SUN").sum()
    full = int((wk == 30).sum())
    return {
        "bars": len(open_ms),
        "off_grid": off_grid,
        "increasing": bool(np.all(d > 0)),
        "spacing_ms": spacing,
        "gaps_over_8h": long_gaps,
        "weeks": int((wk > 0).sum()),
        "weeks_with_30_bars": full,
    }
