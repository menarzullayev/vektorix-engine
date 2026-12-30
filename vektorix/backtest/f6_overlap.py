"""F6 de-trending acceptance tests A1-A4 and F1-overlap metrics O1-O5 (S2 design F6_design.md sections 2 and 3).

Inputs are COUNTS AND TIMESTAMPS ONLY (episode starts, entry events); nothing here sees a price return or a P/L. Thresholds
are the ones fixed in the design before any F6 outcome exists; the verdict functions are mechanical.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from numpy.typing import NDArray

NY = ZoneInfo("America/New_York")
BUCKETS = ("asia", "london", "overlap", "ny_afternoon", "late", "weekend_edge")
A1_BAND, A2_MAX_V, A3_BAND = (0.75, 1.25), 0.10, (0.80, 1.20)
A4_EXCLUDE_ABOVE = 0.20
MATCH_MS = 60 * 60_000
F1_WINDOW = (7, 12)  # London local hours, entry window [07:00, 12:00)


def session_bucket(open_ms: int) -> str:
    """Session bucket of an H4 bar by its NY-local open: Sun 17:00 -> weekend_edge, 17-19 late, 19-03 asia, 03-08 london, 08-12 overlap, 12-17 ny_afternoon."""
    t = datetime.fromtimestamp(open_ms / 1000, UTC).astimezone(NY)
    if t.weekday() == 6:
        return "weekend_edge"
    h = t.hour
    if 17 <= h < 19:
        return "late"
    if h >= 19 or h < 3:
        return "asia"
    if h < 8:
        return "london"
    return "overlap" if h < 12 else "ny_afternoon"


def _ratios(start_labels: list[Any], all_labels: list[Any], keys: Any) -> dict[Any, float]:
    s = {k: start_labels.count(k) for k in keys}
    e = {k: all_labels.count(k) for k in keys}
    ns, ne = max(sum(s.values()), 1), max(sum(e.values()), 1)
    return {k: (s[k] / ns) / (e[k] / ne) if e[k] else float("nan") for k in keys}


def a1_session(
    episode_start_ms: NDArray[np.int64], bar_open_ms: NDArray[np.int64]
) -> dict[str, Any]:
    r = _ratios(
        [session_bucket(int(t)) for t in episode_start_ms],
        [session_bucket(int(t)) for t in bar_open_ms],
        BUCKETS,
    )
    ok = all(A1_BAND[0] <= v <= A1_BAND[1] for v in r.values() if np.isfinite(v))
    return {"ratios": r, "pass": bool(ok)}


def a2_cramers_v(
    episode_bin: NDArray[np.int64], bar_bin: NDArray[np.int64], n_bins: int
) -> dict[str, Any]:
    """Cramer's V of the episode-count-by-bin table against bin exposure (2 x n_bins table)."""
    ep = np.bincount(episode_bin, minlength=n_bins).astype(float)
    ex = np.bincount(bar_bin, minlength=n_bins).astype(float)
    keep = ex > 0
    tab = np.vstack([ep[keep], ex[keep] - ep[keep]])
    n = tab.sum()
    if n == 0 or tab.shape[1] < 2:
        return {"v": float("nan"), "pass": False}
    exp = tab.sum(1, keepdims=True) * tab.sum(0, keepdims=True) / n
    chi2 = float(((tab - exp) ** 2 / np.where(exp > 0, exp, 1)).sum())
    v = float(np.sqrt(chi2 / (n * 1)))  # min(rows, cols) - 1 = 1 for a 2-row table
    return {"v": v, "pass": v <= A2_MAX_V}


def a3_weekday(ep_weekday: NDArray[np.int64], bar_weekday: NDArray[np.int64]) -> dict[str, Any]:
    r = _ratios([int(w) for w in ep_weekday], [int(w) for w in bar_weekday], range(5))
    ok = all(A3_BAND[0] <= v <= A3_BAND[1] for v in r.values() if np.isfinite(v))
    return {"ratios": r, "pass": bool(ok)}


def a4_news_share(
    trigger_ms: NDArray[np.int64], tier1_ms: NDArray[np.int64], window_ms: int = 15 * 60_000
) -> dict[str, Any]:
    """Share of breakout triggers within +-15 min of a Tier-1 event; above 20 % the triggers are excluded mechanically."""
    if len(trigger_ms) == 0:
        return {"share": float("nan"), "exclude": False}
    near = np.array(
        [bool(len(tier1_ms)) and np.min(np.abs(tier1_ms - t)) <= window_ms for t in trigger_ms]
    )
    share = float(near.mean())
    return {"share": share, "exclude": share > A4_EXCLUDE_ABOVE}


def a_verdict(a1: dict[str, Any], a2: dict[str, Any], a3: dict[str, Any]) -> str:
    """A1-A3 all pass -> ``PASS``; otherwise the pre-committed branch (FFF once, else halt) applies."""
    return "PASS" if a1["pass"] and a2["pass"] and a3["pass"] else "FAIL"


def match_events(
    a: list[tuple[str, int, int]], b: list[tuple[str, int, int]], tol_ms: int = MATCH_MS
) -> int:
    """Matched pairs of ``(day_key, side, ts_ms)`` events: same day, same side, |dt| <= tol. One-to-one greedy by time."""
    used: set[int] = set()
    m = 0
    for day, side, ts in sorted(a, key=lambda e: e[2]):
        best, bd = None, None
        for j, (d2, s2, t2) in enumerate(b):
            if j in used or d2 != day or s2 != side:
                continue
            dt = abs(t2 - ts)
            if dt <= tol_ms and (bd is None or dt < bd):
                best, bd = j, dt
        if best is not None:
            used.add(best)
            m += 1
    return m


def match_events_any_side(
    a: list[tuple[str, int, int]], b: list[tuple[str, int, int]], tol_ms: int = MATCH_MS
) -> tuple[int, int]:
    """(pairs matched ignoring side, of which same side) - O4 needs the direction agreement among day+time matches."""
    used: set[int] = set()
    m = same = 0
    for day, side, ts in sorted(a, key=lambda e: e[2]):
        cand = [
            (abs(t2 - ts), j)
            for j, (d2, _s2, t2) in enumerate(b)
            if j not in used and d2 == day and abs(t2 - ts) <= tol_ms
        ]
        if cand:
            _, j = min(cand)
            used.add(j)
            m += 1
            same += int(b[j][1] == side)
    return m, same


def overlap_metrics(
    a: list[tuple[str, int, int]], b: list[tuple[str, int, int]], a_london_hours: list[int]
) -> dict[str, Any]:
    """O1 Jaccard, O2 conditional shares, O4 direction agreement, O5 window share. ``a_london_hours``: London-local entry hour of each A event."""
    m_any, m_same = match_events_any_side(a, b)
    m_dir = match_events(a, b)
    union = len(a) + len(b) - m_dir
    o5 = (
        float(np.mean([F1_WINDOW[0] <= h < F1_WINDOW[1] for h in a_london_hours]))
        if a_london_hours
        else float("nan")
    )
    return {
        "J": m_dir / union if union else float("nan"),
        "p_f1_given_f6": m_dir / len(a) if a else float("nan"),
        "p_f6_given_f1": m_dir / len(b) if b else float("nan"),
        "O4": m_same / m_any if m_any else float("nan"),
        "O5": o5,
    }


def overlap_verdict(m: dict[str, Any]) -> str:
    """REDUNDANT -> halt; PARTIAL -> only the variant excluding F1's entry window; DISTINCT -> as specified."""
    j, p, o4, o5 = m["J"], m["p_f1_given_f6"], m["O4"], m["O5"]
    if j >= 0.50 or (p >= 0.60 and o4 >= 0.80):
        return "REDUNDANT"
    if j >= 0.20 or o5 >= 0.50:
        return "PARTIAL"
    return "DISTINCT"
