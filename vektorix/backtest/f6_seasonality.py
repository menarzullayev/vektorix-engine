"""F6 de-seasonalisation of the bar range (S2 design F6_design.md section 1; prereg-v4 F6 spec section 4).

Pure numpy, no I/O, no performance figure. ``R~_i = R_i / f_b(i)`` where ``f_b`` is the periodic factor of the bar's
intraweek slot (weekday x H4 slot on the NY-close server clock: a day starts at 17:00 New York, so weekday 0..4 = Mon..Fri
and the slot is ``hour // 4``; 30 bins for H4).

Look-ahead protection (mandatory, tested): the factors used for week ``w`` are estimated ONLY from bars of trading days
strictly before the first day of ``w`` (trailing ``window_days`` trading days), and ``sigma_day`` of bar ``i`` uses only
the ``SCALE_DAYS`` trading days before the day of ``i``. Bars before ``window_days`` trading days of history carry NaN.

Primary (decider): jump-robust shortest-half scale (Boudt-Croux-Laurent form). Sensitivity: Flexible Fourier Form
(Andersen-Bollerslev form, P = 4). Both estimate on the same trailing window and are normalised to mean 1 over bins.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from vektorix.backtest.tick_bars import ny_close_server_ms

FloatArray = NDArray[np.float64]
DAY_MS = 86_400_000
H4_MS = 14_400_000
MAD_TO_SD = 1.4826
SHORTH_TO_SD = 0.741
THIN_MIN = 30  # observations a bin needs, else the adjacent-slot bin of the same weekday is used
WINDOW_DAYS = 150  # AMENDMENT-1: 60 days gives 12 obs per weekday x H4 slot bin (< THIN_MIN); 30 weeks gives 30
SCALE_DAYS = 5  # trading days before the bar's day that feed sigma_day (the design says "day i-1 and earlier")
FFF_PAIRS = 4


def server_coords(
    open_ms: NDArray[np.int64], frame_ms: int = H4_MS
) -> tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]:
    """(trading-day ordinal, weekday 0..4, slot) of each bar open on the NY-close server clock."""
    srv = np.fromiter(
        (ny_close_server_ms(int(t)) for t in open_ms), dtype=np.int64, count=len(open_ms)
    )
    day = srv // DAY_MS
    weekday = (day + 3) % 7  # 1970-01-01 was a Thursday (3 with Monday = 0)
    slot = (srv % DAY_MS) // frame_ms
    return day, weekday, slot


def _shorth_scale(x: FloatArray) -> float:
    """Length of the shortest window containing half of the sorted values, times 0.741 (a normal-consistent SD)."""
    n = len(x)
    h = n // 2 + 1
    s = np.sort(x)
    return float(np.min(s[h - 1 :] - s[: n - h + 1])) * SHORTH_TO_SD


def _sigma_day(rng_px: FloatArray, day: NDArray[np.int64]) -> FloatArray:
    """Per bar: MAD-based SD of the bar ranges of the ``SCALE_DAYS`` trading days before the bar's own day."""
    out = np.full(len(rng_px), np.nan)
    days = np.unique(day)
    first = {int(d): int(np.searchsorted(day, d, "left")) for d in days}
    for k, d in enumerate(days):
        if k < SCALE_DAYS:
            continue
        lo = first[int(days[k - SCALE_DAYS])]
        hi = first[int(d)]
        v = rng_px[lo:hi]
        med = np.median(v)
        sd = float(np.median(np.abs(v - med))) * MAD_TO_SD
        if sd > 0:
            out[hi : (first[int(days[k + 1])] if k + 1 < len(days) else len(day))] = sd
    return out


def _fff_design(weekday: NDArray[np.int64], slot: NDArray[np.int64], slots: int) -> FloatArray:
    t = (weekday * slots + slot).astype(float) / (5 * slots)  # intraweek position in [0, 1)
    cols = [np.ones_like(t), t, t * t]
    for p in range(1, FFF_PAIRS + 1):
        cols += [np.sin(2 * np.pi * p * t), np.cos(2 * np.pi * p * t)]
    cols += [(weekday == d).astype(float) for d in range(1, 5)]
    return np.column_stack(cols)


@dataclass(frozen=True)
class Diagnostics:
    fallback_cells: int  # (bin, week) cells that needed the adjacent-slot fallback
    total_cells: int  # (bin, week) cells estimated

    @property
    def fallback_share(self) -> float:
        return self.fallback_cells / self.total_cells if self.total_cells else float("nan")


def deseasonalise(
    open_ms: NDArray[np.int64],
    rng_px: FloatArray,
    *,
    method: str = "robust",
    window_days: int = WINDOW_DAYS,
    frame_ms: int = H4_MS,
) -> tuple[FloatArray, Diagnostics]:
    """``R~`` per bar (NaN until the warm-up is over) and the thin-bin diagnostics. ``method``: ``robust`` | ``fff``."""
    if method not in ("robust", "fff"):
        raise ValueError(f"method must be 'robust' or 'fff', got {method!r}")
    n = len(open_ms)
    if len(rng_px) != n:
        raise ValueError("open_ms and rng_px differ in length")
    if n > 1 and np.any(np.diff(open_ms) <= 0):
        raise ValueError("open_ms must be strictly increasing")
    slots = DAY_MS // frame_ms
    day, weekday, slot = server_coords(open_ms, frame_ms)
    if n and np.max(weekday) > 4:
        raise ValueError(
            "bars on a Saturday or Sunday of the NY-close server clock: the grid is not an FX week"
        )
    rng_px = np.asarray(rng_px, dtype=float)
    b = weekday * slots + slot
    # week id: a new week starts at the first bar whose weekday is smaller than the previous bar's (or after a >2-day gap)
    new_week = np.zeros(n, dtype=bool)
    if n:
        new_week[0] = True
        new_week[1:] = (weekday[1:] < weekday[:-1]) | (day[1:] - day[:-1] > 2)
    starts = np.flatnonzero(new_week)
    sig = _sigma_day(rng_px, day)
    out = np.full(n, np.nan)
    fb = tot = 0
    uniq_days = np.unique(day)
    for wi, s in enumerate(starts):
        e = starts[wi + 1] if wi + 1 < len(starts) else n
        d0 = day[s]
        prior = uniq_days[uniq_days < d0]
        if len(prior) < window_days:
            continue
        lo_day = prior[-window_days]
        lo = int(np.searchsorted(day, lo_day, "left"))
        w_b, w_r, w_s = b[lo:s], rng_px[lo:s], sig[lo:s]
        ok = np.isfinite(w_s) & (w_r > 0)
        if method == "robust":
            z = np.where(ok, w_r / np.where(ok, w_s, 1.0), np.nan)
            f = np.full(5 * slots, np.nan)
            cnt = np.zeros(5 * slots, dtype=int)
            for k in range(5 * slots):
                v = z[(w_b == k) & ok]
                cnt[k] = len(v)
                if len(v) >= THIN_MIN:
                    f[k] = _shorth_scale(v)
            thin = ~np.isfinite(f)
            pop = np.flatnonzero(cnt > 0)
            for k in map(int, np.flatnonzero(thin)):
                wd, sl = divmod(
                    int(k), slots
                )  # adjacent slot of the same weekday (pre-specified fallback)
                for alt in sorted(range(slots), key=lambda a: abs(a - sl)):
                    j = wd * slots + alt
                    if j != k and np.isfinite(f[j]) and not thin[j]:
                        f[k] = f[j]
                        break
            fb += int(thin[pop].sum()) if len(pop) else 0
            tot += len(pop)
        else:
            x = _fff_design(weekday[lo:s], slot[lo:s], slots)[ok]
            y = np.log(w_r[ok])
            beta, *_ = np.linalg.lstsq(x, y, rcond=None)
            grid_wd, grid_sl = np.divmod(np.arange(5 * slots), slots)
            f = np.exp(_fff_design(grid_wd, grid_sl, slots) @ beta)
            tot += 5 * slots
        good = np.isfinite(f) & (f > 0)
        if not good.any():
            continue
        f = f / np.mean(f[good])
        seg = np.arange(s, e)
        fac = f[b[seg]]
        out[seg] = np.where(np.isfinite(fac) & (fac > 0), rng_px[seg] / fac, np.nan)
    return out, Diagnostics(fb, tot)
