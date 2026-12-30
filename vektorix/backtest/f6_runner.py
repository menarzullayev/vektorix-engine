"""F6 trial runner: one trial = one instrument x one exit variant on its OWN account (spec section 12b), evaluated on fixed
walk-forward blocks with ``walk_forward.evaluate_blocks`` (nothing is selected; the six trials are evaluated separately).

Pieces, all engine code untouched: ``f6_data`` (ticks, H4 bars), ``f6_seasonality`` + ``f6_signals`` (plans, from data BEFORE each
entry only), ``f6_replay.Replayer`` (fills, exits), ``risk_guard.RiskGuard`` / ``F6Gate`` (limits, mark-to-market daily equity),
``costs`` / ``w1_swap`` / ``gap_stress`` (acceptance view S2 + W1 + G90, gold slippage 1.5 x spread, every cost x ``cost_mult``).

View (a) "all trades, flagged": the per-trade and open-risk caps are flags. View (b) "real account": the caps reject
(``TRADE_RISK`` = the minimum lot loses more than 3 % of equity). The demo stage is decided on view (b).
"""

from __future__ import annotations

import json
import multiprocessing
import os
from collections.abc import Callable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
from numpy.typing import NDArray

from vektorix.backtest import costs as cost_model
from vektorix.backtest import f6_data as fd
from vektorix.backtest import f6_replay as rp
from vektorix.backtest import f6_seasonality as se
from vektorix.backtest import f6_signals as sg
from vektorix.backtest import f6_walkforward as fw
from vektorix.backtest import gap_stress, w1_swap
from vektorix.backtest import selection_stats as ss
from vektorix.backtest import walk_forward as wf
from vektorix.backtest.data_policy import GapIndex
from vektorix.backtest.f1_reference import Spec
from vektorix.backtest.f2_reference import S_MED_FROZEN
from vektorix.backtest.risk_guard import F6Gate, RiskGuard, RiskLimits, ny17_day
from vektorix.backtest.trials import CONTRACT

N_TRIALS = 141
N_SHARPES = 6  # registered F6 trials: the DSR needs the Sharpe of every one of them
ALLOWED = ("2017-04", "2026-10")
VIEWS = ("a", "b")


@dataclass(frozen=True)
class RunConfig:
    root: Path
    symbol: str
    variant: str
    capital: float
    view: str = "b"
    risk: float = 0.01
    swap: str = "W1"  # "W1" (needs ``w1``) or "SWAP0" (synthetic tests only)
    gap: str = "G90"
    w1: w1_swap.W1Config | None = None
    closures: Sequence[tuple[int, int]] = ()
    in_gap: Callable[[int, int], bool] | None = None
    window: tuple[str, str] = (
        fd.FIRST_MONTH,
        fd.LAST_MONTH,
    )  # months the signals may read (tests use a short one)
    catalog: Path | None = (
        None  # gaps catalogue: closures + in_gap are built from it (picklable for worker processes)
    )
    rates: Path | None = (
        None  # policy-rate table and m file: the W1 configuration is built from them
    )
    m_file: Path | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.view not in VIEWS or self.variant not in sg.VARIANTS or self.symbol not in CONTRACT:
            raise ValueError(f"bad run config {self.symbol} {self.variant} view {self.view}")
        if self.swap == "W1" and self.w1 is None and not (self.rates and self.m_file):
            raise ValueError("swap W1 needs the W1 configuration (w1, or rates + m_file)")


@lru_cache(maxsize=8)
def _catalog(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


@lru_cache(maxsize=8)
def _w1(rates: Path, m_file: Path) -> w1_swap.W1Config:
    m, source = w1_swap.load_m_file(m_file)
    return w1_swap.W1Config(w1_swap.PolicyRates.from_csv(rates), m, source)


def effective(
    cfg: RunConfig,
) -> tuple[w1_swap.W1Config | None, Sequence[tuple[int, int]], Callable[[int, int], bool] | None]:
    """``(w1, closures, in_gap)``: the injected objects, else built from the file paths of the config."""
    w1 = (
        cfg.w1
        if cfg.w1 is not None or not (cfg.rates and cfg.m_file)
        else _w1(cfg.rates, cfg.m_file)
    )
    if cfg.catalog is None:
        return w1, cfg.closures, cfg.in_gap
    cat = _catalog(cfg.catalog)
    return (
        w1,
        gap_stress.closures_of(cat, cfg.symbol),
        GapIndex.from_catalog(cat, cfg.symbol).in_gap,
    )


CACHE_DIR: Path | None = (
    None  # set by ``set_cache``: bars + plans of a symbol are computed once and shared by the worker processes
)
SIGNALS_VERSION = "f6-signals-1"


def set_cache(path: Path | None) -> None:
    global CACHE_DIR
    CACHE_DIR = path
    signals_for.cache_clear()


@lru_cache(maxsize=8)
def signals_for(
    root: Path, symbol: str, first: str = fd.FIRST_MONTH, last: str = fd.LAST_MONTH
) -> tuple[NDArray[np.int64], list[sg.Plan]]:
    """Bars of the whole window and the plans from them (fixed rules; de-seasonalised range, buffer = frozen ``s_med``).

    A plan at bar ``i`` uses bars up to ``i`` only (tested), so computing over the whole window leaks nothing into any block.
    """
    f = None if CACHE_DIR is None else CACHE_DIR / f"{SIGNALS_VERSION}-{symbol}-{first}-{last}.npz"
    if f is not None and f.exists():
        z = np.load(f)
        cols = [z[k] for k in ("signal_bar", "entry_bar", "side", "box_high", "box_low", "stop")]
        return z["open_ms"], [sg.Plan(*(int(x) for x in row)) for row in zip(*cols, strict=True)]
    b = fd.h4_bars_months(root, symbol, first, last)
    rt, _ = se.deseasonalise(b["open_ms"], (b["high"] - b["low"]).astype(float))
    plans, _ = sg.plans(
        b["open_ms"],
        b["high"],
        b["low"],
        b["close"],
        sg.compression_ratio(rt),
        S_MED_FROZEN[symbol],
    )
    if f is not None:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + f".tmp{os.getpid()}.npz")
        saved = {
            k: np.array([getattr(p, k) for p in plans], dtype=np.int64)
            for k in ("signal_bar", "entry_bar", "side", "box_high", "box_low", "stop")
        }
        np.savez(tmp, open_ms=b["open_ms"], **saved)  # type: ignore[arg-type]
        os.replace(tmp, f)
    return b["open_ms"], plans


@lru_cache(maxsize=1)
def _ticks(
    root: Path, symbol: str, first: str, last: str
) -> tuple[NDArray[np.int64], NDArray[np.int64], NDArray[np.int64]]:
    ts, bid, ask, _ = fd.load_ticks(root, symbol, first, last)
    return ts, bid, ask


def _costs_view(
    cfg: RunConfig,
    ts: NDArray[np.int64],
    raw_bid: NDArray[np.int64],
    raw_ask: NDArray[np.int64],
    cost_mult: float,
) -> tuple[Any, Any, NDArray[np.int64], NDArray[np.int64]]:
    """``(costs, blocked, bid, ask)``: execution quotes (spread x1.5 x ``cost_mult``, G90 shifts on the opening ticks, computed on the
    RAW quotes), the cost functions (S2 slippage, W1 swap) and the entry-block mask. The inputs are not changed."""
    sym = cfg.symbol
    bid, ask = raw_bid.copy(), raw_ask.copy()
    sc = cost_model.scenario(
        "SS06A", "SWAP0", sym, gold_heavy_slippage=(sym == "XAUUSD")
    )  # gold S2 = 1.5 x spread (O-3)
    sc = replace(
        sc,
        name=f"S2-{cfg.swap}-{cfg.gap}-x{cost_mult}",
        spread_mult=sc.spread_mult * cost_mult,
        slip_points=round(sc.slip_points * cost_mult),
        slip_spread_mult=sc.slip_spread_mult * cost_mult,
        commission_per_lot=sc.commission_per_lot * cost_mult,
    )
    w1, closures, _ = effective(cfg)
    delta = gap_stress.delta_for(cfg.gap, sym)
    shifts = (
        gap_stress.compute_shifts(ts, bid, ask, closures, delta).shifts if delta is not None else []
    )
    cost_model.stress_ticks(bid, ask, sc.spread_mult, inplace=True)
    gap_stress.apply_shifts(bid, ask, shifts)
    roll = cost_model.rollovers(int(ts[0]), int(ts[-1]))
    costs = (
        w1_swap.W1Costs(sc, *roll, w1, sym)
        if cfg.swap == "W1" and w1 is not None
        else cost_model.Costs(sc, *roll)
    )
    blocked = gap_stress.entry_block_mask(len(ts), shifts, None) if shifts else None
    return costs, blocked, bid, ask


def make_trial(cfg: RunConfig, cost_mult: float = 1.0) -> wf.TrialFn:
    """``trial_fn(first, last)`` for ``walk_forward``: replays the trial on one period from ``cfg.capital`` with a fresh guard."""
    digits = fd.digits_of(cfg.root, cfg.symbol, cfg.window[0])
    spec = replace(
        Spec(
            digits=digits,
            contract_size=CONTRACT[cfg.symbol],
            s_med=S_MED_FROZEN[cfg.symbol],
            start_balance=cfg.capital,
        ),
        risk=cfg.risk,
    )
    limits = (
        RiskLimits(flag_only=frozenset({"TRADE_RISK", "OPEN_RISK"}))
        if cfg.view == "a"
        else RiskLimits()
    )

    in_gap = effective(cfg)[2]

    def trial_fn(first: str, last: str) -> wf.TrialRun:
        start, end = wf.span_ms(first, last)
        bars, plans = signals_for(cfg.root, cfg.symbol, *cfg.window)
        ts, bid0, ask0 = _ticks(cfg.root, cfg.symbol, first, last)
        costs, blocked, bid, ask = _costs_view(
            cfg, ts, bid0, ask0, cost_mult
        )  # the cached ticks stay raw
        guard = RiskGuard(cfg.capital, limits, day_of=ny17_day)
        gate = F6Gate(guard)
        rep = rp.Replayer(
            cfg.symbol,
            ts,
            bid,
            ask,
            bars,
            spec,
            cfg.variant,
            window_start_ms=start,
            window_end_ms=end,
            in_gap=in_gap,
            costs=costs,
            blocked=blocked,
            risk=gate,
            account=rp.Account(cfg.capital),
        )
        gate.attach([rep])
        for p in plans:
            if start <= int(bars[p.entry_bar]) < end:
                rep.step(p)
        gate.finish()
        return wf.TrialRun.from_guard(rep.log.trades, guard, quotes_ms=(ts,))

    return trial_fn


CHUNK_MONTHS = 6
TAIL_MS = (
    6 * 86_400_000
)  # ticks kept after a chunk: a position opened late in it exits within 48 h of wall time plus a weekend


def _month_after(m: str) -> str:
    y, mo = int(m[:4]), int(m[5:])
    return f"{y + (mo == 12):04d}-{mo % 12 + 1:02d}"


def _chunks(first: str, last: str, step: int = CHUNK_MONTHS) -> list[tuple[str, str]]:
    out, a = [], first
    while a <= last:
        b = a
        for _ in range(step - 1):
            nxt = _month_after(b)
            if nxt > last:
                break
            b = nxt
        out.append((a, b))
        a = _month_after(b)
    return out


def make_continuous(
    cfg: RunConfig, cost_mult: float = 1.0, chunk_months: int = CHUNK_MONTHS
) -> wf.TrialFn:
    """``trial_fn(first, last)``: ONE account and ONE ``RiskGuard`` over the whole period, so the 10/15/20 % rules, the daily loss
    and ``net_usd`` are those of a single continuous account. Ticks are read in chunks of ``chunk_months`` (plus a tail past the
    chunk end for positions still open); entries stop at the chunk end, the open position carries into the next chunk, and only
    the last chunk closes what is still open (``END_OF_FOLD``). The result does not depend on the chunk size (tested)."""
    digits = fd.digits_of(cfg.root, cfg.symbol, cfg.window[0])
    spec = replace(
        Spec(
            digits=digits,
            contract_size=CONTRACT[cfg.symbol],
            s_med=S_MED_FROZEN[cfg.symbol],
            start_balance=cfg.capital,
        ),
        risk=cfg.risk,
    )
    limits = (
        RiskLimits(flag_only=frozenset({"TRADE_RISK", "OPEN_RISK"}))
        if cfg.view == "a"
        else RiskLimits()
    )
    in_gap = effective(cfg)[2]

    def trial_fn(first: str, last: str) -> wf.TrialRun:
        bars, plans = signals_for(cfg.root, cfg.symbol, *cfg.window)
        guard = RiskGuard(cfg.capital, limits, day_of=ny17_day)
        gate = F6Gate(guard)
        account = rp.Account(cfg.capital)
        trades: list[Any] = []
        busy = -1
        last_ts = None
        parts = _chunks(first, last, chunk_months)
        for k, (a, b) in enumerate(parts):
            start, end = wf.span_ms(a, b)
            final = k == len(parts) - 1
            read_to = b if final or _month_after(b) > cfg.window[1] else _month_after(b)
            ts, bid0, ask0 = _ticks(cfg.root, cfg.symbol, a, read_to)
            if not final:
                cut = int(np.searchsorted(ts, end + TAIL_MS, side="left"))
                ts, bid0, ask0 = ts[:cut], bid0[:cut], ask0[:cut]
            costs, blocked, bid, ask = _costs_view(cfg, ts, bid0, ask0, cost_mult)
            rep = rp.Replayer(
                cfg.symbol,
                ts,
                bid,
                ask,
                bars,
                spec,
                cfg.variant,
                window_start_ms=start,
                window_end_ms=end if final else None,
                entry_end_ms=end,
                in_gap=in_gap,
                costs=costs,
                blocked=blocked,
                risk=gate,
                account=account,
            )
            rep.busy_until = busy
            if k:
                gate.risk_scale(
                    start, cfg.symbol
                )  # book the marks and the pending close of the previous chunk on ITS quotes
            gate.attach([rep])
            for p in plans:
                if start <= int(bars[p.entry_bar]) < end:
                    rep.step(p)
            busy = rep.busy_until
            trades += rep.log.trades
            last_ts = ts
        gate.finish()
        return wf.TrialRun.from_guard(
            trades, guard, quotes_ms=(last_ts,) if last_ts is not None else ()
        )

    return trial_fn


def blocks(first_test: str | None = None, last: str = fd.LAST_MONTH) -> list[wf.Block]:
    fl = fw.folds(first_test or fw.FIRST_TRADE_MONTH, last) if first_test else fw.folds()
    return [wf.Block(f"{f.test_first}..{f.test_last}", f.test_first, f.test_last) for f in fl]


def evaluate(
    cfg: RunConfig,
    block_list: Sequence[wf.Block] | None = None,
    allowed: tuple[str, str] = ALLOWED,
    n_sharpes: int = N_SHARPES,
) -> wf.WalkForwardResult:
    """One trial over its blocks at the three cost multiples; the DSR is filled in by ``finalize`` once all trials are known."""
    return wf.evaluate_blocks(
        lambda c: make_trial(cfg, c),
        list(block_list or blocks()),
        start_balance=cfg.capital,
        n_trials=N_TRIALS,
        n_sharpes=n_sharpes,
        allowed=allowed,
        day_of=ny17_day,
    )


def evaluate_continuous(
    cfg: RunConfig,
    first: str | None = None,
    last: str = fd.LAST_MONTH,
    allowed: tuple[str, str] = ALLOWED,
    n_sharpes: int = N_SHARPES,
) -> wf.WalkForwardResult:
    """The decision run: one account over ``first .. last`` (default: the first walk-forward test month .. 2026-10), at the three
    cost multiples. Demo gate, DSR and the 20 % stop read THIS result. ``evaluate`` (fresh account per block) is diagnostics."""
    one = wf.Block(f"{first or blocks()[0].first}..{last}", first or blocks()[0].first, last)
    return wf.evaluate_blocks(
        lambda c: make_continuous(cfg, c),
        [one],
        start_balance=cfg.capital,
        n_trials=N_TRIALS,
        n_sharpes=n_sharpes,
        allowed=allowed,
        day_of=ny17_day,
    )


def daily_sharpe_of(result: wf.WalkForwardResult) -> float:
    r = np.asarray(result.base.daily_returns, dtype=float)
    return float(ss.daily_sharpe(r[:, None])[0])


def finalize(
    results: dict[str, wf.WalkForwardResult],
) -> tuple[dict[str, wf.WalkForwardResult], dict[str, float]]:
    """Fill the DSR of every trial (``N = 141``) with the per-day Sharpes of ALL trials tried; the Sharpes are returned for the report.

    A trial without a usable return series is left out of the pool and keeps ``dsr = None`` (the demo gate fails it). The pool is the
    trials of THIS runner; the Sharpes of the other families of the v4 wave join it by passing their values in ``extra`` of the caller.
    """
    sharpes = {
        k: daily_sharpe_of(r)
        for k, r in results.items()
        if len(r.base.daily_returns) >= wf.MIN_DSR_DAYS
    }
    pool = list(sharpes.values())
    return {k: wf.with_dsr(r, pool) for k, r in results.items()}, sharpes


def closed_dd(result: wf.WalkForwardResult, capital: float) -> float:
    """Worst closed-trade drawdown over the blocks (each block restarts from ``capital``): reported beside the mark-to-market one."""
    worst = 0.0
    for p in result.base.periods:
        eq, peak = capital, capital
        for t in (t for t in result.base.trades if t.get("period") == p.label):
            eq += float(t["net_usd"])
            peak = max(peak, eq)
            worst = max(worst, 1.0 - eq / peak)
    return worst


@dataclass(frozen=True)
class Unit:
    """One independent job: a trial on its own account and view. Order of ``units`` is the order of the results."""

    trial_id: str
    cfg: RunConfig
    block_list: tuple[wf.Block, ...] | None = None  # default: the 15 walk-forward test windows
    allowed: tuple[str, str] = ALLOWED
    mode: str = (
        "continuous"  # continuous = decision run; blocks = fresh account per block (diagnostics)
    )
    first: str | None = None  # continuous: first month (default: first walk-forward test month)
    n_sharpes: int = N_SHARPES


def _evaluate_unit(unit: Unit) -> wf.WalkForwardResult:
    if unit.mode == "blocks":
        return evaluate(unit.cfg, unit.block_list, unit.allowed, unit.n_sharpes)
    return evaluate_continuous(unit.cfg, unit.first, unit.cfg.window[1], unit.allowed)


def _init_worker(cache: Path | None) -> None:
    set_cache(cache)


def run_units(
    units: Sequence[Unit], workers: int = 1, cache: Path | None = None
) -> list[wf.WalkForwardResult]:
    """Evaluate the units, in parallel when ``workers > 1``; the result list is in the order of ``units`` and, because every unit is
    deterministic and shares no state with another, byte-for-byte what a sequential run gives. ``cache``: directory for the
    bars + plans of each symbol (computed once, read by every worker)."""
    set_cache(cache)
    if (
        cache is not None
    ):  # build the signal cache sequentially before the workers start: no two processes compute the same symbol
        for sym_cfg in {(u.cfg.root, u.cfg.symbol, u.cfg.window): u.cfg for u in units}.values():
            signals_for(sym_cfg.root, sym_cfg.symbol, *sym_cfg.window)
    if workers <= 1 or len(units) <= 1:
        return [_evaluate_unit(u) for u in units]
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(
        max_workers=min(workers, len(units)),
        mp_context=ctx,
        initializer=_init_worker,
        initargs=(cache,),
    ) as ex:
        return list(ex.map(_evaluate_unit, units))


def tick_report(
    root: Path, symbol: str, first: str = fd.FIRST_MONTH, last: str = fd.LAST_MONTH
) -> dict[str, int]:
    """Counts of the weekend ticks ``clean_ticks`` dropped / kept over the window (timestamps only, no prices): for the report."""
    out: dict[str, int] = {}
    for m in fd.check_months(first, last):
        ts = (
            pq.read_table(root / symbol / f"{m}.parquet", columns=["ts"])
            .column("ts")
            .cast(pa.timestamp("ms", tz="UTC"))
            .cast(pa.int64())
            .to_numpy()
            .astype(np.int64)
        )
        for k, v in fd.clean_ticks(ts)[1].items():
            out[k] = out.get(k, 0) + v
    return out
