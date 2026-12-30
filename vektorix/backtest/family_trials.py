"""Run of one trial of the second wave (F1..F4, 36 trials) with the engine-neutral reference modules.

Wave 2 counterpart of ``trials.py`` + ``scripts/trial_run.py``: the registry of the 36 trials, the data-window guard
(opened BEFORE any file is read), the pure ``execute`` step (cost view, stressed quotes, reference run) and the row
builders of the files a run writes (decision logs, trade list, day-end equity). No trading rule and no tunable parameter
lives here; the rules are in ``f1_reference`` .. ``f4_reference``.

Window guard (``plan_window``). Two windows exist for a run:

* ``tierb``: 2016-01 .. 2017-03, the stress table; no flag needed;
* ``is``: trading from 2017-04 to 2021-12, warm-up months from 2016-10; refused unless ``allow_is`` is True. That flag is
  reserved for the approved in-sample wave; nothing else may pass it.

Every month from 2022-01 on (OOS and hold-out) is refused unconditionally, whatever the window name and the flag.
``plan_window`` raises ``PermissionError`` and touches no file.

Output of a run is outcome-free in its JSON (counts and digests); the trade list and the equity rows go to their own files
that only the evaluation step reads.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f1_reference as f1
from vektorix.backtest import f1_windows as f1w
from vektorix.backtest import f2_reference as f2
from vektorix.backtest import f2_windows as f2w
from vektorix.backtest import f3_reference as f3
from vektorix.backtest import f4_reference as f4
from vektorix.backtest import gap_stress, w1_swap
from vektorix.backtest import metrics as mx
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest.trials import CONTRACT, month_range

FAMILIES = ("F1", "F2", "F3", "F4")
SYMBOLS = ("EURUSD", "GBPUSD", "XAUUSD")
#: Variant values as strings (the id and the manifest carry them verbatim): F1 target in R | none, F2 k, F3 m, F4 N.
VARIANTS: dict[str, tuple[str, ...]] = {"F1": ("1", "2", "none"), "F2": ("0.5", "1.0", "1.5"), "F3": ("1.0", "1.5", "2.0"),
                                         "F4": ("10", "20", "60")}
ID_PREFIX = {"F1": "tp", "F2": "k", "F3": "m", "F4": "N"}
PARAM_NAME = {"F1": "target_R", "F2": "k", "F3": "m", "F4": "N"}
SPEC_VERSION = {"F1": "F1_F3_F4_SPEC_DRAFT v0.3", "F2": "F2_SPEC_DRAFT v0.5", "F3": "F1_F3_F4_SPEC_DRAFT v0.3",
                "F4": "F1_F3_F4_SPEC_DRAFT v0.3"}
FAMILY_TITLE = {"F1": "Asian-range breakout at the London open", "F2": "London first-hour momentum",
                "F3": "intra-session overshoot reversal", "F4": "in-week trend"}
POLICIES = ("P0", "P1", "P2", "P3")  # P3 = NON_CAUSAL veto view (duplicate-free ticks); acceptance view only, never a headline

DATA_DEFECT_REASONS = f1.DATA_DEFECT_REASONS  # one definition (D-109, audit L-17)
EVENT_STRATEGY = "turtle"  # ``metrics`` layout name of the 8-column event rows that F1..F4 share (no tail columns)
LOG_TAGS = ("events", "days", "costs", "trades", "equity")

TIERB_FIRST, TIERB_LAST = "2016-01", "2017-03"
IS_WARMUP_FIRST, IS_TRADE_FROM, IS_LAST = "2016-10", "2017-04", "2021-12"
OOS_FIRST = "2022-01"
_MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")

TRADE_COLUMNS = ("entry_tick", "exit_tick", "entry_ms", "exit_ms", "side", "steps", "entry_px", "exit_px", "entry_booked", "exit_booked",
                 "stop_px", "exit_reason", "swap_weight", "gross_usd", "slippage_usd", "swap_usd", "commission_usd", "net_usd",
                 "initial_risk_usd")
EQUITY_COLUMNS = ("day_end_ms", "day_number", "bid", "ask", "equity")
GAPPERM_COLUMNS = ("exit_tick", "entry_tick", "opening_tick", "side", "s_points", "usd")


# ---------------------------------------------------------------------------------------------------------------------
# trial registry (v3 draft)


def trial_id(family: str, symbol: str, value: str) -> str:
    """``F2-EURUSD-k1.0``: family, symbol, prefix + variant value."""
    if family not in FAMILIES:
        raise ValueError(f"unknown family {family!r}")
    if symbol not in SYMBOLS:
        raise ValueError(f"unknown symbol {symbol!r}")
    if value not in VARIANTS[family]:
        raise ValueError(f"{family}: variant {value!r} is not one of {VARIANTS[family]}")
    return f"{family}-{symbol}-{ID_PREFIX[family]}{value}"


def param_hash(family: str, symbol: str, value: str) -> str:
    text = json.dumps({"family": family, "symbol": symbol, "param": PARAM_NAME[family], "value": value, "spec": SPEC_VERSION[family]},
                      sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def build_registry(created: str = "2026-11-16") -> dict[str, Any]:
    """The 36 trials (4 families x 3 variants x 3 symbols) as a DRAFT registry. Pure: no clock, no file."""
    trials: list[dict[str, Any]] = []
    for family in FAMILIES:
        for value in VARIANTS[family]:
            for symbol in SYMBOLS:
                trials.append({"id": trial_id(family, symbol, value), "strategy": family, "instrument": symbol,
                               "variant": {"param": PARAM_NAME[family], "value": value}, "spec": SPEC_VERSION[family],
                               "param_hash": param_hash(family, symbol, value), "registered": created, "status": "DRAFT", "runs": []})
    return {
        "registry_version": 3, "status": "DRAFT", "created": created,
        "rules": ["DRAFT: not frozen, no tag. Nothing here is a result.",
                  "Any new parameter value, instrument or rule variant is a NEW trial and must be registered before it is run.",
                  "OOS and hold-out (2022-01 and later) are never opened by wave 2.",
                  "Cost, swap and policy views are reporting views of one trial, not separate trials."],
        "windows": {"is": f"{IS_TRADE_FROM}..{IS_LAST}", "tier_b_stress": f"{TIERB_FIRST}..{TIERB_LAST} (separate table, never used for acceptance)",
                    "oos": "2022-01..2024-12", "holdout": "2025-01..2026-10"},
        "warmup": {"is_first_loaded_month": IS_WARMUP_FIRST, "note": "F4 N=60 needs max(N, 20) + 1 = 61 D1 bars before the first trade"},
        "dsr_n_total": 96, "dsr_n_note": "60 (wave 1) + 36 (wave 2), D-108 draft",
        "trial_count": len(trials), "trials": trials,
    }


def load_registry_v3(path: Path) -> dict[str, dict[str, Any]]:
    """Registry file -> ``{id: trial}``. Raises ``ValueError`` on a wrong count, a duplicate id or an id that is not canonical."""
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict[str, Any]] = {}
    for t in data["trials"]:
        fam, sym, value = t["strategy"], t["instrument"], t["variant"]["value"]
        if t["id"] != trial_id(fam, sym, value):
            raise ValueError(f"registry: id {t['id']!r} is not the canonical id of {fam}/{sym}/{value}")
        out[t["id"]] = t
    if len(out) != len(data["trials"]) or len(out) != data["trial_count"]:
        raise ValueError("trial registry: ids are not unique or the count does not match")
    return out


# ---------------------------------------------------------------------------------------------------------------------
# data-window guard (no file is opened here)


@dataclass(frozen=True)
class WindowPlan:
    window: str
    months: tuple[str, ...]
    trade_from_month: str | None  # None: trade from the first month (no warm-up)

    @property
    def first(self) -> str:
        return self.months[0]

    @property
    def last(self) -> str:
        return self.months[-1]


def _month_list(first: str, last: str) -> list[str]:
    for m in (first, last):
        if not _MONTH.fullmatch(m):
            raise PermissionError(f"REFUSED: {m!r} is not a month YYYY-MM")
    return month_range(first, last)


def plan_window(window: str, months: str | None = None, allow_is: bool = False) -> WindowPlan:
    """Decide which months a run may load, or raise ``PermissionError``. Touches no file.

    ``months``: optional ``FIRST:LAST`` inside the window. ``allow_is``: reserved for the approved IS wave.
    """
    if window not in ("tierb", "is"):
        raise PermissionError(f"REFUSED: window {window!r}; the choices are tierb and is")
    if months is None:
        first, last = (TIERB_FIRST, TIERB_LAST) if window == "tierb" else (IS_WARMUP_FIRST, IS_LAST)
    else:
        parts = months.split(":")
        if len(parts) != 2:
            raise PermissionError(f"REFUSED: --months must be FIRST:LAST, got {months!r}")
        first, last = parts
    listed = _month_list(first, last)
    if not listed:
        raise PermissionError(f"REFUSED: no months in {first}:{last}")
    late = [m for m in listed if m >= OOS_FIRST]
    if late:
        raise PermissionError(f"REFUSED: months {late[:3]} are OOS / hold-out (from {OOS_FIRST}); they are never opened, with or without a flag")
    if window == "tierb":
        outside = [m for m in listed if not TIERB_FIRST <= m <= TIERB_LAST]
        if outside:
            raise PermissionError(f"REFUSED: months {outside[:3]} are outside tier B {TIERB_FIRST}..{TIERB_LAST}")
        return WindowPlan("tierb", tuple(listed), None)
    if not allow_is:
        raise PermissionError("REFUSED: window is (trading 2017-04 and later) is reserved for the approved IS wave; it needs --allow-is")
    outside = [m for m in listed if not IS_WARMUP_FIRST <= m <= IS_LAST]
    if outside:
        raise PermissionError(f"REFUSED: months {outside[:3]} are outside the IS data {IS_WARMUP_FIRST}..{IS_LAST}")
    if not listed[0] <= IS_TRADE_FROM <= listed[-1]:
        raise PermissionError(f"REFUSED: the months {listed[0]}..{listed[-1]} do not contain the first trading month {IS_TRADE_FROM}")
    return WindowPlan("is", tuple(listed), IS_TRADE_FROM)


def month_start_ms(month: str) -> int:
    if not _MONTH.fullmatch(month):
        raise ValueError(f"month must be YYYY-MM, got {month!r}")
    return int(np.datetime64(f"{month}-01", "ms").astype(np.int64))


def required_warmup_bars(family: str, value: str) -> int:
    """Table days with ticks that must precede the first trading month."""
    if family == "F4":
        return max(int(value), f4.ATR_DAYS) + 1
    if family in ("F2", "F3"):
        return 20  # M20 history
    return 1


def warmup_bars_available(ts: NDArray[np.int64], windows: Sequence[Sequence[int | str]], trade_from_ms: int) -> int:
    """Table days whose bar (previous rollover, rollover] closes at or before ``trade_from_ms`` and holds at least one tick.

    The rollover is the LAST column of the F1 and of the F2/F3/F4 table rows.
    """
    count, prev = 0, -1
    for row in windows:
        roll = int(row[-1])
        if roll > trade_from_ms:
            break
        lo = int(np.searchsorted(ts, prev, side="right")) if prev >= 0 else 0
        hi = int(np.searchsorted(ts, roll, side="right"))
        if hi > lo:
            count += 1
        prev = roll
    return count


# ---------------------------------------------------------------------------------------------------------------------
# family wiring


def reference_module(family: str) -> Any:
    return {"F1": f1, "F2": f2, "F3": f3, "F4": f4}[family]


def make_variant(family: str, value: str) -> Any:
    if value not in VARIANTS[family]:
        raise ValueError(f"{family}: variant {value!r} is not one of {VARIANTS[family]}")
    if family == "F1":
        return f1.Variant.of(None if value == "none" else float(value))
    if family == "F4":
        return f4.Variant.of(int(value))
    return reference_module(family).Variant.of(float(value))


def make_spec(family: str, symbol: str, digits: int, start_balance: float = 10_000.0) -> Any:
    if symbol not in SYMBOLS:
        raise ValueError(f"unknown symbol {symbol!r}")
    s_med = f2.S_MED_FROZEN[symbol]
    args: dict[str, Any] = {"digits": digits, "contract_size": CONTRACT[symbol], "s_med": s_med, "start_balance": start_balance}
    if family == "F1":
        return f1.Spec(**args)
    if family == "F2":
        return f2.Spec(**args)
    if family == "F3":
        return f3.Spec(**args)
    if family == "F4":
        spec = f4.Spec(**args)
        object.__setattr__(spec, "symbol", symbol)  # as f4.make_spec does
        return spec
    raise ValueError(f"unknown family {family!r}")


def build_days(family: str, months: Sequence[str], closures: Sequence[tuple[int, int]], symbol: str) -> list[Any]:
    if family == "F1":
        return list(f1w.build_days(months, closures, symbol))
    return list(f2w.build_days(months, closures, symbol))


# ---------------------------------------------------------------------------------------------------------------------
# the run


def cell(v: Any) -> str:
    """Same text as ``scripts/trial_run.cell`` (a test pins the two together)."""
    if isinstance(v, float):
        return "nan" if math.isnan(v) else f"{v:.6f}"
    if v is None:
        return ""
    return str(v)


def rows(items: Sequence[Sequence[Any]]) -> list[str]:
    return [",".join(cell(v) for v in r) for r in items]


def rows_sha256(lines: Sequence[str]) -> str:
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def combined_sha256(events: Sequence[str], days: Sequence[str], costs: Sequence[str]) -> str:
    """The digest of the three decision-log tables (same recipe as ``trial_run``: ``#`` between the tables)."""
    return hashlib.sha256("\n".join([*events, "#", *days, "#", *costs]).encode()).hexdigest()


@dataclass
class Execution:
    log: Any
    scenario: str
    ts: NDArray[np.int64]
    bid: NDArray[np.int64]  # stressed (execution) quotes
    ask: NDArray[np.int64]
    first_ms: int
    last_ms: int
    trade_from: int  # tick index of the first tick on which an entry may be sent
    gap: dict[str, Any] = field(default_factory=dict)  # counts of the G-stress transformation (empty for GH)
    costs: Any = None  # the cost functions the run used (reconciliation recomputes from the same model)
    shifts: list[gap_stress.GapShift] = field(default_factory=list)
    permanent: bool = False  # a P view (report-only permanent-shift sensitivity)


@dataclass
class PreparedView:
    """The cost / gap view applied to a set of ticks: execution quotes, raw signal quotes, the cost functions, the ``blocked`` array."""

    scenario: cost_model.Scenario
    costs: cost_model.Costs
    bid: NDArray[np.int64]
    ask: NDArray[np.int64]
    raw_bid: NDArray[np.int64] | None  # None: the bid is already raw (no transformation of the quotes at all)
    raw_ask: NDArray[np.int64] | None
    gap: dict[str, Any]
    blocked: NDArray[Any] | None = None  # the policy array plus ``GAP_OPEN`` on every shifted opening tick
    shifts: list[gap_stress.GapShift] = field(default_factory=list)
    permanent: bool = False


def scenario_of(cost: str, swap: str, symbol: str, w1: w1_swap.W1Config | None = None
                ) -> tuple[cost_model.Scenario, Callable[[int, int], cost_model.Costs]]:
    """The cost ``Scenario`` of a view and a factory ``(first_ms, last_ms) -> Costs`` (``W1Costs`` for swap ``W1``)."""
    sc = cost_model.scenario(cost, "SWAP0" if swap == "W1" else swap, symbol)
    if swap != "W1":
        return sc, lambda first, last: cost_model.Costs(sc, *cost_model.rollovers(first, last))
    if w1 is None:
        raise ValueError("swap W1 needs the W1 configuration (policy rates and m)")
    sc = replace(sc, name=f"{cost}-W1")
    return sc, lambda first, last: w1_swap.W1Costs(sc, *cost_model.rollovers(first, last), w1, symbol)


def prepare_view(family: str, symbol: str, ts: NDArray[np.int64], bid: NDArray[np.int64], ask: NDArray[np.int64], cost: str, swap: str,
                 gap: str = "GH", closures: Sequence[tuple[int, int]] = (), w1: w1_swap.W1Config | None = None,
                 blocked: NDArray[Any] | None = None) -> PreparedView:
    """Cost view (spread stress, slippage, commission, swap incl. ``W1``) and G-stress view on the ticks. ``bid`` / ``ask`` are changed IN PLACE.

    ``swap`` is SWAP0 / SWAPCUR / SWAP2X or ``W1`` (then ``w1`` is mandatory). ``gap`` is GH / G50 / G90 / G99 / GMAX (gate views) or the
    report-only P variants: the shifts are computed on the RAW quotes and applied to the execution quotes after the spread stress; the
    signal keeps the raw quotes (A-3). ``blocked`` is the policy array: the returned one adds ``GAP_OPEN`` on every shifted opening tick
    (no new entry there, protocol 3.5).
    """
    sc, make = scenario_of(cost, swap, symbol, w1)
    delta = gap_stress.delta_for(gap, symbol)
    permanent = gap_stress.base_view(gap)[1]
    res = gap_stress.ShiftSet([], 0, 0, 0)
    if delta is not None:
        res = gap_stress.compute_shifts(ts, bid, ask, closures, delta)
    keep_raw = sc.spread_mult != 1.0 or bool(res.shifts)
    raw_bid = bid.copy() if keep_raw else None
    raw_ask = ask.copy() if keep_raw and family == "F1" else None  # F1 only: the long trigger reads the raw ask (D-109, M-1)
    bid, ask = cost_model.stress_ticks(bid, ask, sc.spread_mult, inplace=True)
    gap_stress.apply_shifts(bid, ask, res.shifts)
    costs = make(int(ts[0]), int(ts[-1]))
    info = {} if delta is None else gap_stress.summary(res, gap, delta)
    merged = gap_stress.entry_block_mask(len(ts), res.shifts, blocked) if res.shifts else blocked
    return PreparedView(sc, costs, bid, ask, raw_bid, raw_ask, info, merged, res.shifts, permanent)


def execute(family: str, symbol: str, value: str, ts: NDArray[np.int64], bid: NDArray[np.int64], ask: NDArray[np.int64], digits: int,
            windows: Sequence[Any], in_gap: Callable[[int, int], bool] | None, cost: str, swap: str, blocked: NDArray[Any] | None = None,
            trade_from: int = 0, start_balance: float = 10_000.0, *, gap: str = "GH", closures: Sequence[tuple[int, int]] = (),
            w1: w1_swap.W1Config | None = None) -> Execution:
    """Apply the cost and gap view (``prepare_view``) and replay the reference. ``bid`` and ``ask`` change IN PLACE (pass arrays you own)."""
    view = prepare_view(family, symbol, ts, bid, ask, cost, swap, gap, closures, w1, blocked)
    spec = make_spec(family, symbol, digits, start_balance)
    extra = {"signal_ask": view.raw_ask} if family == "F1" else {}
    log = reference_module(family).run(ts, view.bid, view.ask, windows, spec, make_variant(family, value), trade_from=trade_from, in_gap=in_gap,
                                       costs=view.costs, blocked=view.blocked, signal_bid=view.raw_bid, **extra)
    return Execution(log, view.scenario.name, ts, view.bid, view.ask, int(ts[0]), int(ts[-1]), trade_from, view.gap, view.costs, view.shifts,
                     view.permanent)


def book_permanent_charges(exe: Execution, symbol: str, digits: int, lot_step: float = 0.01) -> list[tuple[int, int, int, str, int, float]]:
    """Report-only permanent-shift sensitivity (``G90P`` ...): add ``s * lots * point value`` to the commission column of every position
    that stayed open after a stressed opening (the costs rows of ``exe.log`` change IN PLACE). Returns the charge rows; ``[]`` when the
    view is not a P view."""
    if not exe.permanent or not exe.shifts:
        return []
    positions = gap_stress.pair_positions(exe.log.events)
    rows = gap_stress.permanent_charges(positions, exe.shifts, CONTRACT[symbol] * lot_step / 10**digits)
    by_exit: dict[int, float] = {}
    for exit_tick, _entry, _k, _side, _pts, usd in rows:
        by_exit[exit_tick] = by_exit.get(exit_tick, 0.0) + usd
    exe.log.costs[:] = [(*c[:5], c[5] + by_exit.get(int(c[0]), 0.0)) for c in exe.log.costs]
    return rows


def inertness(exe: Execution, symbol: str, digits: int, full: bool, lot_step: float = 0.01) -> dict[str, Any]:
    """D-3 / M-5: how much the W1 swap and the G-stress can have mattered in this run. Counts always; USD sums only when ``full``."""
    costs = exe.log.costs
    out: dict[str, Any] = {"trades_total": len(costs), "trades_across_rollover": sum(1 for c in costs if int(c[3]) > 0),
                           "swap_weight_total": sum(int(c[3]) for c in costs)}
    out |= gap_stress.counters(gap_stress.pair_positions(exe.log.events), exe.shifts, exe.bid, exe.ask)  # all zero without a gap view
    out["ticks_shifted"] = exe.gap.get("ticks_shifted", 0)
    out["gap_open_entries_blocked"] = sum(1 for e in exe.log.events if e[2] == "SKIP" and e[7] == "SKIPPED_BLOCKED:GAP_OPEN")
    if full:
        out["w1_swap_sum_usd"] = float(sum(float(c[4]) for c in costs))
    return out


def trades_of(log: Any, symbol: str, digits: int, lot_step: float = 0.01) -> list[mx.Trade]:
    return mx.trades_from_log(EVENT_STRATEGY, log.events, log.costs, digits, CONTRACT[symbol], lot_step)


def is_limit_exit(reason: str) -> bool:
    """A target exit is a LIMIT fill at the target price with no slippage (D-106); ``TP_DATA_DEFECT`` is only a label on it."""
    return reason.startswith("TP")


def reconcile_family(trades: Sequence[mx.Trade], model: cost_model.Costs, lot_step: float = 0.01,
                     tolerance: float = mx.RECON_TOLERANCE, extra_commission: Mapping[int, float] | None = None,
                     model_tolerance: float | None = None) -> mx.Reconciliation:
    """``metrics.reconcile`` with the F1 / F3 limit-exit rule: a ``TP`` exit books NO slippage, so its exit slip must be 0.

    ``metrics.reconcile`` expects the scenario's slip on both fills and would call every target fill a model mismatch.
    Everything else is the same: the identity ``net = gross + slippage + swap + commission`` (residual <= tolerance), and the
    recomputation of the swap weight, swap USD, commission and the entry / stop-fill slip from the cost model.
    """
    sc = model.scenario
    fixed_slip = sc.slip_spread_mult == 0.0
    worst, worst_i = 0.0, None
    model_res, mismatches = 0.0, 0
    for i, t in enumerate(trades):
        res = abs(t.net_usd - (t.gross_usd + t.slippage_usd + t.swap_usd + t.commission_usd))
        if res > worst or worst_i is None:
            worst, worst_i = res, i
        weight, swap = model.swap_for(t.side, t.entry_ms, t.exit_ms, t.steps, t.step_value, t.entry_px)
        if weight != t.swap_weight:
            mismatches += 1
        expected_commission = model.commission_usd(t.steps, lot_step) + (extra_commission or {}).get(t.exit_tick, 0.0)  # report-only G*P charges
        model_res = max(model_res, abs(t.swap_usd - swap), abs(-t.commission_usd - expected_commission))
        entry_slip, exit_slip = abs(t.entry_booked - t.entry_px), abs(t.exit_booked - t.exit_px)
        if is_limit_exit(t.exit_reason):
            bad = exit_slip != 0 or (fixed_slip and entry_slip != sc.slip_points) or entry_slip < sc.slip_points
        else:
            bad = (fixed_slip and (entry_slip != sc.slip_points or exit_slip != sc.slip_points)) or min(entry_slip, exit_slip) < sc.slip_points
        mismatches += int(bad)
    # the log files hold money with 6 decimals: a caller that reads them passes model_tolerance=1e-6 for the model comparison
    ok = worst <= tolerance and model_res <= (tolerance if model_tolerance is None else model_tolerance) and mismatches == 0
    return mx.Reconciliation(len(trades), worst, tolerance, worst_i, model_res, mismatches, ok)


def trade_rows(trades: Sequence[mx.Trade]) -> list[tuple[Any, ...]]:
    return [(t.entry_tick, t.exit_tick, t.entry_ms, t.exit_ms, t.side, t.steps, t.entry_px, t.exit_px, t.entry_booked, t.exit_booked,
             t.stop_px, t.exit_reason, t.swap_weight, t.gross_usd, t.slippage_usd, t.swap_usd, t.commission_usd, t.net_usd,
             t.initial_risk_usd) for t in trades]


def equity_rows(trades: Sequence[mx.Trade], exe: Execution, digits: int, symbol: str, start_balance: float,
                trade_from_ms: int | None, lot_step: float = 0.01) -> list[tuple[Any, ...]]:
    """Day-end (New York 17:00) quotes of the stressed ticks and the mark-to-market equity on them.

    Days that end before ``trade_from_ms`` are dropped (the metrics must see the trading window only).
    """
    e_ts, e_bid, e_ask = mx.day_ends_from_ticks(exe.ts, exe.bid, exe.ask, "ny17")
    keep = np.ones(len(e_ts), dtype=bool) if trade_from_ms is None else e_ts >= trade_from_ms
    e_ts, e_bid, e_ask = e_ts[keep], e_bid[keep], e_ask[keep]
    eq = mx.daily_equity(trades, start_balance, e_ts, e_bid, e_ask, CONTRACT[symbol] * lot_step / 10**digits)
    day = np.asarray(mt.ny_close_server_ms_np(e_ts) // mx.DAY_MS, dtype=np.int64)
    return [(int(a), int(d), int(b), int(c), float(x)) for a, d, b, c, x in zip(e_ts, day, e_bid, e_ask, eq, strict=True)]


def event_counts(log: Any) -> dict[str, Any]:
    """Counts only: events by kind, skip / cancel reasons, exits by reason, and the G9 numerator and denominator."""
    by_kind: dict[str, int] = {}
    skips: dict[str, int] = {}
    exits: dict[str, int] = {}
    for e in log.events:
        by_kind[e[2]] = by_kind.get(e[2], 0) + 1
        if e[2] in ("SKIP", "CANCEL"):
            skips[f"{e[2]}:{e[7]}"] = skips.get(f"{e[2]}:{e[7]}", 0) + 1
        if e[2] == "EXIT":
            exits[e[7]] = exits.get(e[7], 0) + 1
    entries = by_kind.get("ENTRY", 0)
    defects = sum(exits.get(r, 0) for r in DATA_DEFECT_REASONS)
    return {"events_by_kind": by_kind, "reasons_of_skips_and_cancels": skips, "exits_by_reason": exits,
            "g9": {"entries": entries, "data_defect_exits": defects, "share": f"{defects}/{entries}" if entries else "0/0",
                   "unexplained": entries > 0 and defects * 50 > entries}}
