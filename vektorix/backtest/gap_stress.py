"""Execution-risk stress of market closures (G50 / G90 / G99 / GMAX), done as a ONE-TICK transformation of the quotes.

Source: ``research/WEEKEND_GAP_STRESS_PROTOCOL.md`` sections 2 and 3, ``research/COST_MODEL_V2_DRAFT.md`` section 3 (empirical
quantiles of the 277 market closures per instrument, 2016-10..2021-12, ``SOURCE_GAP`` excluded, ``numpy.percentile`` linear).
Frozen with the draft; they do not change with any result.

For every catalogue record of kind ``WEEKEND``, ``HOLIDAY_CLOSURE`` or ``SOURCE_TRUNCATION`` that is at least 24 hours long
(``SOURCE_GAP`` / ``INSTRUMENT_GAP`` / ``HOLIDAY_CANDIDATE`` and shorter records are never stressed) take the last tick before
the closure (``start_ms``) and the first tick after it (``end_ms``), on the RAW quotes, and::

    a   = mid_before - mid_open                  (points; the move AGAINST a long, negative when it favours it)
    bid_open -= max(0, ceil(delta - a))          (a long sees at least ``delta`` against it, through the bid)
    ask_open += max(0, ceil(delta + a))          (a short sees at least ``delta`` against it, through the ask)

only on that one tick; the next ticks stay historical. A historical gap of ``delta`` or more therefore adds nothing (no double
counting), a smaller or favourable one is topped up to ``delta`` exactly (to the point: ``ceil``). The signal reads the raw bid
(A-3) and is not touched: the shifts are applied to the execution quotes after the spread stress. The function is pure
arithmetic on arrays; the engines are fed the same transformed ticks, so they stay in parity by construction.

``GH`` = the historical gap, no transformation.

Entries (D-114, protocol 3.5): a NEW entry is never sent on a shifted opening tick (``entry_block_mask`` puts the ``blocked`` code
``GAP_OPEN`` there; the engines already refuse an entry on a blocked tick, so no engine changed). ``G50P`` / ``G90P`` / ``G99P`` /
``GMAXP`` are REPORT-ONLY sensitivity views (protocol 3.3, never a gate): the same one-tick transformation plus a permanent charge
``s * lots * point value`` on every position that stayed open after the opening tick (``permanent_charges``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray

BASE_VIEWS = ("G50", "G90", "G99", "GMAX")
GAP_VIEWS = ("GH", *BASE_VIEWS, *(f"{v}P" for v in BASE_VIEWS))  # the P views are report-only sensitivity (permanent shift)
GAP_OPEN_CODE = 4  # ``blocked`` value of a shifted opening tick (data_policy.BLOCK_REASON[4] = "GAP_OPEN")
#: points, per instrument; WEEKEND_GAP_STRESS_PROTOCOL.md section 2 (= COST_MODEL_V2_DRAFT.md section 3, v0.3, n_i = 277)
GAP_DELTAS: dict[str, dict[str, int]] = {
    "G50": {"EURUSD": 45, "GBPUSD": 80, "XAUUSD": 976},
    "G90": {"EURUSD": 214, "GBPUSD": 266, "XAUUSD": 4_756},
    "G99": {"EURUSD": 570, "GBPUSD": 660, "XAUUSD": 20_200},
    "GMAX": {"EURUSD": 1_850, "GBPUSD": 1_908, "XAUUSD": 24_501},
}
STRESS_KINDS = ("WEEKEND", "HOLIDAY_CLOSURE", "SOURCE_TRUNCATION")
MIN_CLOSURE_MS = 24 * 3_600_000


@dataclass(frozen=True)
class GapShift:
    k: int  # index of the opening tick
    a2: int  # twice the historical move against a long (an integer: mids are half points)
    shift_bid: int  # points subtracted from the opening bid (>= 0)
    shift_ask: int  # points added to the opening ask (>= 0)


def base_view(view: str) -> tuple[str, bool]:
    """``("G90", True)`` for ``G90P`` (permanent-shift sensitivity), ``("G90", False)`` for ``G90``, ``("GH", False)`` for ``GH``."""
    if view not in GAP_VIEWS:
        raise ValueError(f"gap view {view!r}; expected one of {GAP_VIEWS}")
    return (view[:-1], True) if view.endswith("P") else (view, False)


def delta_for(view: str, symbol: str) -> int | None:
    """Points of the view for the instrument; ``None`` for GH (no transformation). ``G90P`` has the size of ``G90``."""
    base, _ = base_view(view)
    if base == "GH":
        return None
    try:
        return GAP_DELTAS[base][symbol]
    except KeyError:
        raise ValueError(f"no {view} size for {symbol!r}") from None


def closures_of(catalog: Mapping[str, Any], symbol: str) -> list[tuple[int, int]]:
    """``(start_ms, end_ms)`` of the stressed closures of ``symbol`` (kind and 24 h rule above), sorted."""
    out = [(int(g["start_ms"]), int(g["end_ms"])) for g in catalog["gaps"]
           if g["symbol"] == symbol and g["kind"] in STRESS_KINDS and int(g["end_ms"]) - int(g["start_ms"]) >= MIN_CLOSURE_MS]
    return sorted(out)


class ShiftSet(NamedTuple):
    """Result of ``compute_shifts``. ``missing`` counts only SILENT losses (a closure inside the data whose edge ticks are not there);
    ``edge`` the closures that straddle the first or last tick of the data (benign: the opening, or the tick before, is not loaded);
    ``outside`` the closures of months that are not loaded at all."""

    shifts: list[GapShift]
    missing: int
    edge: int
    outside: int


def compute_shifts(ts: NDArray[np.int64], bid: NDArray[np.int64], ask: NDArray[np.int64], closures: Iterable[tuple[int, int]],
                   delta: int) -> ShiftSet:
    """Shifts for the closures whose two ticks are in the arrays, from the RAW quotes, and the coverage counters.

    A closure is found when ``ts[k] == end_ms`` and ``ts[k - 1] == start_ms`` for ``k = searchsorted(end_ms)``. One entirely outside
    the time span of the arrays is ``outside`` (months not loaded); one that straddles the first or the last tick is ``edge`` (benign);
    one INSIDE the span whose edge ticks are not there (dropped, e.g. as a duplicate) is ``missing``: it is not stressed and the
    evaluation calls it a G0 failure (D-114, M-4).
    """
    if delta < 0:
        raise ValueError("delta must be >= 0")
    shifts: list[GapShift] = []
    missing = edge = outside = 0
    first, last = int(ts[0]), int(ts[-1])
    for start, end in closures:
        if end < first or start > last:
            outside += 1
            continue
        if start < first or end > last:
            edge += 1
            continue
        k = int(np.searchsorted(ts, end, side="left"))
        if k < 1 or k >= len(ts) or int(ts[k]) != end or int(ts[k - 1]) != start:
            missing += 1
            continue
        a2 = (int(bid[k - 1]) + int(ask[k - 1])) - (int(bid[k]) + int(ask[k]))  # 2a
        s_bid = max(0, (2 * delta - a2 + 1) // 2)  # ceil(delta - a)
        s_ask = max(0, (2 * delta + a2 + 1) // 2)  # ceil(delta + a)
        shifts.append(GapShift(k, a2, s_bid, s_ask))
    return ShiftSet(shifts, missing, edge, outside)


def apply_shifts(bid: NDArray[np.int64], ask: NDArray[np.int64], shifts: Sequence[GapShift]) -> None:
    """Move the opening tick of every shift, IN PLACE (the execution quotes); no other tick changes."""
    for s in shifts:
        bid[s.k] -= s.shift_bid
        ask[s.k] += s.shift_ask


def entry_block_mask(n: int, shifts: Sequence[GapShift], blocked: NDArray[Any] | None) -> NDArray[np.uint8]:
    """The ``blocked`` array with ``GAP_OPEN_CODE`` on every shifted opening tick (an existing policy code is kept)."""
    out = np.zeros(n, dtype=np.uint8) if blocked is None else np.asarray(blocked, dtype=np.uint8).copy()
    for s in shifts:
        if out[s.k] == 0:
            out[s.k] = GAP_OPEN_CODE
    return out


class Position(NamedTuple):
    entry_tick: int
    exit_tick: int
    side: str  # "L" | "S"
    stop: int
    steps: int
    reason: str


def pair_positions(events: Sequence[Sequence[Any]]) -> list[Position]:
    """ENTRY / EXIT pairs of a decision log (structure only: no price result)."""
    out: list[Position] = []
    open_row: Sequence[Any] | None = None
    for e in events:
        if e[2] == "ENTRY":
            open_row = e
        elif e[2] == "EXIT" and open_row is not None:
            out.append(Position(int(open_row[0]), int(e[0]), str(open_row[3]), int(open_row[5]), int(open_row[6]), str(e[7])))
            open_row = None
    return out


def counters(positions: Sequence[Position], shifts: Sequence[GapShift], bid: NDArray[np.int64], ask: NDArray[np.int64]) -> dict[str, int]:
    """Protocol 4 counters (no money): positions open across a stressed opening, those whose side was moved (``s > 0``), those stopped
    out ON the shifted tick by the shift (the unshifted quote would not have reached the stop).

    ``bid`` / ``ask`` are the execution quotes AFTER the shift: the pre-shift quote is ``bid + shift_bid`` / ``ask - shift_ask``.
    """
    across = affected = stopped = 0
    for s in shifts:
        for p in positions:
            if not p.entry_tick < s.k <= p.exit_tick:
                continue
            across += 1
            long = p.side == "L"
            if (s.shift_bid if long else s.shift_ask) <= 0:
                continue
            affected += 1
            if p.exit_tick == s.k and p.reason.startswith("SL"):
                hit_before = int(bid[s.k]) + s.shift_bid <= p.stop if long else int(ask[s.k]) - s.shift_ask >= p.stop
                stopped += 0 if hit_before else 1
    return {"positions_across_closure": across, "positions_with_s_gt_0": affected, "stopped_out_by_stress": stopped}


def permanent_charges(positions: Sequence[Position], shifts: Sequence[GapShift], step_value: float) -> list[tuple[int, int, int, str, int, float]]:
    """Protocol 3.3 sensitivity: ``(exit_tick, entry_tick, opening tick, side, s_points, usd)`` for every position that was still open
    AFTER the opening tick (``entry < k < exit``); a position that exits ON it already booked the shifted price. USD = ``s * steps *
    step_value``, ``s`` = the shift of the position's own side."""
    rows: list[tuple[int, int, int, str, int, float]] = []
    for p in positions:
        for s in shifts:
            if p.entry_tick < s.k < p.exit_tick:
                pts = s.shift_bid if p.side == "L" else s.shift_ask
                if pts > 0:
                    rows.append((p.exit_tick, p.entry_tick, s.k, p.side, pts, pts * p.steps * step_value))
    return sorted(rows)


def summary(res: ShiftSet, view: str, delta: int | None) -> dict[str, Any]:
    """Counts only (for the run JSON)."""
    shifts = res.shifts
    return {"view": view, "delta_points": delta, "closures_found": len(shifts), "closures_missing": res.missing, "closures_at_data_edge": res.edge,
            "closures_outside_data": res.outside, "ticks_shifted": sum(1 for s in shifts if s.shift_bid > 0 or s.shift_ask > 0),
            "ticks_shifted_bid": sum(1 for s in shifts if s.shift_bid > 0), "ticks_shifted_ask": sum(1 for s in shifts if s.shift_ask > 0)}
