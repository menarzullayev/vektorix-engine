"""F6 signal layer: compression, episodes and breakout trade plans (prereg-v4 F6 spec section 5). NOT a backtest.

Rules (H4 bars on the NY-close grid; prices are integer points, as in ``f1_reference``):

* ``C_t = mean(R~[t-4..t]) / mean(R~[t-19..t])``, compression when ``C_t <= q`` (q = 0.7 frozen);
* an episode is a maximal run of consecutive bars with compression. "Consecutive" means adjacent on the bar grid: a missing
  bar (weekend, outage) cuts the run, and an episode that ends at such a cut produces no plan (``GAP_CUT``);
* the signal bar is the first bar after the run (``C > q``). Everything is decided at ITS CLOSE; the entry is at the open of the
  next bar (market order: long at the ask, short at the bid), never inside the signal bar;
* box = high / low of the last ``BOX_BARS`` (5) bars ending at the last compression bar; buffer ``b`` in points (``s_med``);
* long when ``close > H_box + b``, short when ``close < L_box - b``; otherwise ``NO_BREAK`` (the episode expires);
* stop: long ``L_box - b``, short ``H_box + b`` (opposite box edge). Targets / time exit: ``VARIANTS`` below, applied by the
  replay (stage 2); this module only returns the plan.

``Plan`` rows carry bar indices, never a P/L. ``Log`` lists every episode with its decision, so counts can be audited.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

H4_MS = 14_400_000
SHORT_N, LONG_N, BOX_BARS = 5, 20, 5
Q = 0.7
TIME_EXIT_BARS = 12  # 48 h of wall-clock time from the open of the entry bar
VARIANTS: dict[str, float | None] = {
    "tp1R": 1.0,
    "time": None,
}  # target in R (R = |entry - stop|), None = no target
REASONS = ("TRADE", "NO_BREAK", "GAP_CUT", "NO_ENTRY_BAR", "SHORT_BOX_HISTORY")


@dataclass(frozen=True)
class Plan:
    signal_bar: int  # index of the bar whose close triggers the plan
    entry_bar: int  # index of the bar whose first tick is the entry
    side: int  # +1 long, -1 short
    box_high: int
    box_low: int
    stop: int  # price in points


@dataclass
class Log:
    """Per episode: (first_bar, last_bar, signal_bar, decision, reason) - decision TRADE or NO_TRADE."""

    episodes: list[tuple[int, int, int, str, str]] = field(default_factory=list)


def compression_ratio(rt: NDArray[np.float64]) -> NDArray[np.float64]:
    """ATR_dt(5) / ATR_dt(20) over R~; NaN while either window holds a NaN."""
    n = len(rt)
    out = np.full(n, np.nan)
    if n < LONG_N:
        return out
    c = np.concatenate(([0.0], np.cumsum(np.where(np.isfinite(rt), rt, 0.0))))
    bad = np.concatenate(([0], np.cumsum(~np.isfinite(rt))))
    for t in range(LONG_N - 1, n):
        if bad[t + 1] - bad[t + 1 - LONG_N] == 0:
            out[t] = ((c[t + 1] - c[t + 1 - SHORT_N]) / SHORT_N) / (
                (c[t + 1] - c[t + 1 - LONG_N]) / LONG_N
            )
    return out


def _adjacent(open_ms: NDArray[np.int64], i: int, frame_ms: int) -> bool:
    return i > 0 and int(open_ms[i] - open_ms[i - 1]) == frame_ms


def plans(
    open_ms: NDArray[np.int64],
    high: NDArray[np.int64],
    low: NDArray[np.int64],
    close: NDArray[np.int64],
    ratio: NDArray[np.float64],
    buffer: int,
    *,
    q: float = Q,
    frame_ms: int = H4_MS,
) -> tuple[list[Plan], Log]:
    """All trade plans of one instrument from bar arrays and the compression ratio (no look-ahead: bar i uses bars <= i)."""
    n = len(open_ms)
    if not (len(high) == len(low) == len(close) == len(ratio) == n):
        raise ValueError("bar arrays differ in length")
    if buffer < 0:
        raise ValueError("buffer must be >= 0 points")
    out: list[Plan] = []
    log = Log()
    comp = np.isfinite(ratio) & (ratio <= q)
    i = 0
    while i < n:
        if not comp[i]:
            i += 1
            continue
        first = i
        while i + 1 < n and comp[i + 1] and _adjacent(open_ms, i + 1, frame_ms):
            i += 1
        last = i
        sig = last + 1
        i = sig  # resume at the signal bar: it starts a new episode only if a gap (not C > q) ended this one
        if (
            sig >= n
            or not _adjacent(open_ms, sig, frame_ms)
            or not np.isfinite(ratio[sig])
            or ratio[sig] <= q
        ):
            log.episodes.append((first, last, min(sig, n - 1), "NO_TRADE", "GAP_CUT"))
            continue
        lo_b = last - BOX_BARS + 1
        if lo_b < 0 or any(not _adjacent(open_ms, k, frame_ms) for k in range(lo_b + 1, last + 1)):
            log.episodes.append((first, last, sig, "NO_TRADE", "SHORT_BOX_HISTORY"))
            continue
        hb, lb = int(np.max(high[lo_b : last + 1])), int(np.min(low[lo_b : last + 1]))
        c = int(close[sig])
        side = 1 if c > hb + buffer else -1 if c < lb - buffer else 0
        if side == 0:
            log.episodes.append((first, last, sig, "NO_TRADE", "NO_BREAK"))
            continue
        if sig + 1 >= n or not _adjacent(open_ms, sig + 1, frame_ms):
            log.episodes.append((first, last, sig, "NO_TRADE", "NO_ENTRY_BAR"))
            continue
        out.append(Plan(sig, sig + 1, side, hb, lb, lb - buffer if side == 1 else hb + buffer))
        log.episodes.append((first, last, sig, "TRADE", "TRADE"))
    return out, log


def target_price(entry_px: int, stop_px: int, side: int, variant: str) -> int | None:
    """Target of a variant in points, from the execution fill; ``None`` for the time-only variant."""
    k = VARIANTS[variant]
    if k is None:
        return None
    return round(entry_px + side * k * abs(entry_px - stop_px))
