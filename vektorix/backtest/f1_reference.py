"""Engine-neutral reference for F1, the Asian-range breakout at the London open (F1_F3_F4_SPEC_DRAFT v0.2, D-106).

PARITY TOOL, NOT A BACKTEST: it writes the decision log the Nautilus and MT5 versions must reproduce; no performance
figure is returned. Conventions inherited from ``f2_reference`` (integer points, the private balance only for sizing,
costs booked through ``costs.exec_price``, the skip order, L3, ``DATA_DEFECT`` / G9) are not repeated here.

NEW HYPOTHESES MUST SET ``Spec.margin_covers_stop=True`` (audit F-4). Without it an entry only needs the margin to fit the
balance, so the equity can fall to the margin before the stop is hit. The default stays False ONLY so that the frozen F1-F4
decision logs reproduce; the same field drives the matching ``*_nautilus`` version (F3 and F4 inherit it).

Rules, per day ``(a0, a1, e1, exit, rollover)`` of ``f1_windows``:
* range ticks: ``a0 <= ts < a1``; ``H`` / ``L`` = max / min of the RAW (signal) bid over them. The day needs at least
  ``min_minutes`` (300) distinct UTC minutes with a tick in the range, else ``NO_SIGNAL`` / ``THIN_WINDOW``; ``H == L``
  is ``NO_SIGNAL`` / ``FLAT_RANGE``;
* buffer ``b = s_med`` (points). TRIGGER (D-109, audit M-1; raw quotes, so every cost view triggers on the same tick): the
  first tick ``e`` with ``a1 <= ts < e1`` and RAW ASK ``>= H + b`` (long, a buy stop is hit by the ask) or RAW BID
  ``<= L - b`` (short); raw ask = ``signal_ask`` (``None``: the ask of the tick), raw bid = ``signal_bid``. One tick can in
  principle satisfy both (the raw spread would have to be ``>= H - L + 2 b``, a crossed or absurd quote): the long side wins.
  None: ``NO_SIGNAL`` / ``NO_BREAK``. One trade per day;
* entry on tick ``e`` itself (a stop-entry order is filled on the tick that reaches it, SS-38): long at ``ask[e]``,
  short at ``bid[e]`` (the quotes of the cost view);
* stop: long ``L - b``, short ``H + b``; ``D = |fill - stop|`` for the stop distance and the size (execution fill); the L3
  test uses ``D_raw = |raw fill - stop|`` (raw ask for a long, raw bid for a short; D-109, audit Q-7), so that every cost view
  passes the same days;
* target (variant ``tp``: 1, 2 or None times the range ``R = H - L``): long ``fill + tp * R``, short ``fill - tp * R``.
  It is a LIMIT order: reached when long ``bid >= target`` / short ``ask <= target``, filled AT THE TARGET with no
  slippage (D-106). The stop is checked first on a tick where both are reached (protective first, SS-11);
* time exit: the first tick with ``ts >= exit``; ``END_OF_TEST`` without one; an exit tick at or after ``rollover``
  becomes ``DATA_DEFECT`` / ``SL_DATA_DEFECT`` / ``TP_DATA_DEFECT`` (a label only);
* skip order at ``e``: ``WARMUP_DATA``, ``LAST_TICK``, ``SKIPPED_BLOCKED:gap`` (a blocking gap intersects
  ``[a0 - 5 min, ts[e]]``), ``SKIPPED_BLOCKED:P*``, ``SKIPPED_COST`` (``D_raw < 15 * s_med``), ``SKIPPED_BEYOND_LEVEL``
  (``D <= 0`` or the stop already reached on ``e``), ``SKIPPED_SIZE``, ``SKIPPED_MARGIN``.

``Log.days``: ``(day_key, n_range, n_minutes, H, L, trigger_ts, decision, reason)`` (``H`` = ``L`` = 0 and
``trigger_ts`` = -1 when absent). ``Log.events`` / ``Log.costs``: the ``f2_reference`` layouts; EXIT reasons ``SL``,
``TP``, ``TIME_EXIT``, ``END_OF_TEST`` and the ``*DATA_DEFECT`` labels.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON
from vektorix.backtest.f2_reference import DATA_DEFECT_REASONS as _F2_DATA_DEFECT_REASONS
from vektorix.backtest.f2_reference import S_MED_FROZEN, SCAN_BLOCK, _first_beyond, round_half_up
from vektorix.backtest.f2_reference import g9_data_defects as _g9

TP_VALUES = (Fraction(1), Fraction(2), None)
DATA_DEFECT_REASONS = (*_F2_DATA_DEFECT_REASONS, "TP_DATA_DEFECT")
SKIP_REASONS = ("WARMUP_DATA", "LAST_TICK", "SKIPPED_BLOCKED:gap", "SKIPPED_BLOCKED:P1", "SKIPPED_BLOCKED:P2",
                "SKIPPED_BLOCKED:P3", "SKIPPED_COST", "SKIPPED_BEYOND_LEVEL", "SKIPPED_SIZE", "SKIPPED_MARGIN")
__all__ = ["S_MED_FROZEN", "Log", "Spec", "Variant", "g9_data_defects", "run"]


@dataclass(frozen=True)
class Spec:
    digits: int
    contract_size: float
    s_med: int
    lot_step: float = 0.01
    lot_min: float = 0.01
    lot_max: float = 200.0
    leverage: float = 100.0
    start_balance: float = 10_000.0
    risk: float = 0.01
    cost_mult: int = 15
    late_ms: int = 300_000  # gap look-around before a0
    min_minutes: int = 300  # distinct UTC minutes with a tick inside the 7-hour range
    margin_covers_stop: bool = False  # new hypotheses: True (audit F-4): also SKIPPED_MARGIN when the equity at the stop would not exceed the margin


@dataclass(frozen=True)
class Variant:
    tp: Fraction | None

    def __post_init__(self) -> None:
        if self.tp not in TP_VALUES:
            raise ValueError(f"tp must be 1, 2 or None, got {self.tp!r}")

    @classmethod
    def of(cls, tp: float | None) -> Variant:
        return cls(None if tp is None else Fraction(tp))


@dataclass
class Log:
    events: list[tuple[int, int, str, str, int, int, int, str]] = field(default_factory=list)
    days: list[tuple[str, int, int, int, int, int, str, str]] = field(default_factory=list)
    costs: list[tuple[int, int, int, int, float, float]] = field(default_factory=list)


def g9_data_defects(log: Log) -> dict[str, int | bool | str]:
    """G9 for the F1 / F3 / F4 families: the gate of ``f2_reference`` (one implementation) with the label set of these families."""
    return _g9(log, DATA_DEFECT_REASONS)  # type: ignore[arg-type]  # the same log layout, a structurally equal class


def _earliest(*idx: int) -> int:
    hits = [i for i in idx if i >= 0]
    return min(hits) if hits else -1


def run(ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, windows: Sequence[Sequence[int | str]], spec: Spec,
        variant: Variant, trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None,
        costs: Costs | None = None, blocked: np.ndarray | None = None, *, signal_bid: np.ndarray | None = None,
        signal_ask: np.ndarray | None = None) -> Log:
    """Replay over ``f1_windows`` rows ``(day_key, a0, a1, e1, exit, dst_offset_min, rollover)``."""
    cst = ZERO if costs is None else costs
    n = len(ts_ms)
    if n == 0:
        raise ValueError("f1_reference.run: no ticks")
    if len(bid) != n or len(ask) != n:
        raise ValueError("f1_reference.run: ts_ms, bid and ask differ in length")
    sig = bid if signal_bid is None else signal_bid
    if len(sig) != n:
        raise ValueError("f1_reference.run: signal_bid and ts_ms differ in length")
    sig_ask = ask if signal_ask is None else signal_ask
    if len(sig_ask) != n:
        raise ValueError("f1_reference.run: signal_ask and ts_ms differ in length")
    last = n - 1
    log = Log()
    scale = 10**spec.digits
    step_value = spec.contract_size * spec.lot_step / scale
    min_steps = round_half_up(spec.lot_min / spec.lot_step)
    max_steps = round_half_up(spec.lot_max / spec.lot_step)
    b = spec.s_med
    balance = spec.start_balance
    prev_exit = -1

    for row in windows:
        key = str(row[0])
        a0, a1, e1, exit_ms, rollover = (int(row[i]) for i in (1, 2, 3, 4, 6))
        if not (a0 < a1 < e1 < exit_ms and prev_exit < a0):
            raise ValueError(f"day table row {key}: need a0 < a1 < e1 < exit and the previous exit before a0")
        prev_exit = exit_ms
        lo = int(np.searchsorted(ts_ms, a0, side="left"))
        hi = int(np.searchsorted(ts_ms, a1, side="left"))  # range ticks lo .. hi - 1; entry window starts at hi
        we = int(np.searchsorted(ts_ms, e1, side="left"))  # entry window ticks hi .. we - 1
        n_range = hi - lo
        n_min = 0
        h = lo_ = 0
        if n_range > 0:
            seg = sig[lo:hi]
            h, lo_ = int(seg.max()), int(seg.min())
            minutes = ts_ms[lo:hi] // 60_000
            n_min = 1 + int(np.count_nonzero(np.diff(minutes)))
        decision, reason, trig_ts = "NO_SIGNAL", "", -1
        e = -1
        if n_min < spec.min_minutes:
            reason = "THIN_WINDOW"
        elif h == lo_:
            reason = "FLAT_RANGE"
        else:
            up, dn = h + b, lo_ - b
            e = _earliest(_first_beyond(sig_ask, hi, we - 1, up, below=False), _first_beyond(sig, hi, we - 1, dn, below=True))
            if e < 0:
                reason = "NO_BREAK"
            else:
                decision, trig_ts = "SIGNAL", int(ts_ms[e])
        if decision == "SIGNAL":
            long = int(sig_ask[e]) >= h + b  # both sides on one tick (raw spread >= R + 2 b): the long side wins
            side = "L" if long else "S"
            fill = int(ask[e]) if long else int(bid[e])
            stop = lo_ - b if long else h + b
            dist = fill - stop if long else stop - fill
            dist_raw = (int(sig_ask[e]) - stop) if long else (stop - int(sig[e]))
            rng = h - lo_
            target = None if variant.tp is None else (fill + int(variant.tp * rng) if long else fill - int(variant.tp * rng))
            skip, n_steps, skip_stop = "", 0, 0
            if e < trade_from:
                skip = "WARMUP_DATA"
            elif e >= last:
                skip = "LAST_TICK"
            elif in_gap is not None and in_gap(a0 - spec.late_ms - 1, int(ts_ms[e])):
                skip = "SKIPPED_BLOCKED:gap"
            elif blocked is not None and int(blocked[e]) != 0:
                skip = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(blocked[e])]
            else:
                skip_stop = stop
                eb, ea = int(bid[e]), int(ask[e])
                if dist_raw < spec.cost_mult * spec.s_med:
                    skip = "SKIPPED_COST"
                elif dist <= 0 or ((eb <= stop) if long else (ea >= stop)):
                    skip = "SKIPPED_BEYOND_LEVEL"
                else:
                    n_steps = min(math.floor(spec.risk * balance / (dist * step_value) + 1e-9), max_steps)
                    margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                    if n_steps < min_steps:
                        skip = "SKIPPED_SIZE"
                    elif margin > balance or (spec.margin_covers_stop and margin >= balance - dist * n_steps * step_value):
                        skip = "SKIPPED_MARGIN"
            if skip:
                shown = n_steps if skip in ("SKIPPED_SIZE", "SKIPPED_MARGIN") else 0
                log.events.append((e, int(ts_ms[e]), "SKIP", side, fill, skip_stop, shown, skip))
                decision, reason = "SKIP", skip
            else:
                decision, reason = "ENTRY", "SIGNAL"
                entry_ms = int(ts_ms[e])
                log.events.append((e, entry_ms, "ENTRY", side, fill, stop, n_steps, "SIGNAL"))
                entry_booked = cst.exec_price(fill, long, int(ask[e]) - int(bid[e]))
                x = int(np.searchsorted(ts_ms, exit_ms, side="left"))
                scan_end = min(x, last)
                px = bid if long else ask
                j_sl = _first_beyond(px, e + 1, scan_end, stop, below=long)
                j_tp = -1 if target is None else _first_beyond(px, e + 1, scan_end, target, below=not long)
                if j_sl >= 0 and (j_tp < 0 or j_sl <= j_tp):
                    j, exit_reason = j_sl, "SL"
                elif j_tp >= 0:
                    j, exit_reason = j_tp, "TP"
                elif x <= last:
                    j, exit_reason = x, "TIME_EXIT"
                else:
                    j, exit_reason = last, "END_OF_TEST"
                if exit_reason != "END_OF_TEST" and int(ts_ms[j]) >= rollover:
                    exit_reason = "DATA_DEFECT" if exit_reason == "TIME_EXIT" else exit_reason + "_DATA_DEFECT"
                side_sign = 1 if long else -1
                margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                at = e
                while at <= j:  # risk invariant monitor (as in f2_reference)
                    end = min(at + SCAN_BLOCK, j + 1)
                    equity = balance + side_sign * (px[at:end].astype(np.float64) - fill) * n_steps * step_value
                    for off in np.flatnonzero(equity <= margin):
                        idx = at + int(off)
                        log.events.append((idx, int(ts_ms[idx]), "RISK_ALERT", side, int(px[idx]), stop, n_steps, "MARGIN_LEVEL"))
                    at = end
                if exit_reason.startswith("TP"):
                    assert target is not None
                    exit_price = exit_booked = target  # limit order: filled at the limit, no slippage (D-106)
                else:
                    exit_price = int(px[j])
                    exit_booked = cst.exec_price(exit_price, not long, int(ask[j]) - int(bid[j]))
                weight, swap = cst.swap_for(side_sign, entry_ms, int(ts_ms[j]), n_steps, step_value, fill)
                commission = cst.commission_usd(n_steps, spec.lot_step)
                balance += side_sign * (exit_booked - entry_booked) * n_steps * step_value + swap - commission
                log.costs.append((j, abs(entry_booked - fill), abs(exit_booked - exit_price), weight, swap, commission))
                log.events.append((j, int(ts_ms[j]), "EXIT", side, exit_price, stop, n_steps, exit_reason))
        log.days.append((key, n_range, n_min, h, lo_, trig_ts, decision, reason))
    return log
