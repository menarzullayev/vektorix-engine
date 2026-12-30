"""Several REAL strategies of ``{turtle,breakout,nr,troika}_nautilus`` in ONE ``BacktestEngine`` run.

``run_many(jobs, bar_ts, ts_ms, bid, ask)`` builds one engine, one strategy instance per job, feeds the tick stream once
(in chunks) and returns one ``Log`` per job: the log the job's own module returns when it runs alone (``<module>.run``).

WHAT MAKES THE LOGS IDENTICAL (every point is checked by reading the code AND by ``tests/integration/test_nautilus_multi.py``).

1. Orders and positions. Every strategy submits, modifies and cancels only orders it created itself. Not one of the four
   modules calls ``cancel_all_orders``, ``close_all_positions``, ``cache.orders_open()`` without a strategy filter,
   ``cache.positions_open()`` or reads ``portfolio`` / ``account`` (``test_no_strategy_touches_venue_wide_state`` greps the
   sources and lists every ``cancel_order`` / ``modify_order`` call site). The one instrument-wide look was the final-state
   check of ``nr_nautilus.run`` (``cache.orders_open()``): it is now ``NrStrategy.check_final_state`` and filters by
   ``strategy_id``; ``run_many`` calls the same method per strategy. Events reach a strategy by the message bus topic
   ``events.order.<strategy_id>``, so it sees only the events of its own orders. The venue is ``OmsType.HEDGING``: every entry
   fill opens its own position, exits are bound to that position id, and ``reduce_only`` is checked by the engine against the
   position of the order (``cache.position_for_order``), not against the instrument.
2. Sizing and margin. The size of every order comes from the strategy's private ledger (``self._balance``,
   ``spec.start_balance``) and the private margin test (``margin > self._balance`` -> ``SKIPPED_MARGIN``). No strategy reads the
   engine's account. The shared account (``ACCOUNT_USD``, 100 million USD, instrument ``margin_init`` 1 %) does not bind, and in
   this configuration it CANNOT: measured (``test_the_shared_account_does_not_bind_even_when_it_is_far_too_small``), 8 strategies
   holding positions at the same time on a 1 USD account (the balance goes to about -16 000 USD) get no rejection and write the
   same logs as on 100 million. Nautilus 1.231 does not check margin or balance for orders of this margin account. What
   ``ACCOUNT_USD`` does protect against is the engine's ``AccountError`` (negative balance), which stops a run; ``run_many`` turns
   a run that stopped early into an error (each strategy must have seen every tick). Worst case, for orientation: every
   strategy holds at most one position of at most ``lot_max`` (200) lots, i.e. 0.01 * 200 * contract * price of shared margin
   (EURUSD about 0.24 million USD, XAUUSD about 0.26 million), so 100 million cover about 380 strategies at their largest size
   at the same moment; ``MAX_JOBS`` (300) is set below that.
3. Event order and the one thing that is NOT shared-safe. Per tick the engine does: the instrument's matching engine processes
   the tick (resting stop / limit orders fill), the data engine publishes the tick to the subscribers of that instrument
   (``on_quote_tick``), then the venue drains all queued commands and iterates the matching engines until nothing is pending
   (``_process_and_settle_venues``): market orders fill, and orders sent from fill callbacks are drained in the next pass of
   the same loop. A strategy alone on its instrument sees: fills of resting orders -> its ``on_quote_tick`` -> fills of its market
   orders -> fills of the orders it sent from those callbacks (the sequence the modules' docstrings describe).
   FOUND BY THE TESTS: two strategies on ONE instrument do NOT keep this sequence. When a resting LIMIT order fills at its own
   price while the market is beyond it, ``OrderMatchingEngine.determine_limit_price_and_volume`` moves the matching core's bid
   (sell) or ask (buy) to the limit price for the rest of that ``iterate`` and restores it afterwards. Any other order of the same
   instrument that is matched later in the same iterate sees the moved market: a sell limit above the moved bid is not filled on
   its tick (a take-profit two ticks late in ``test_one_shared_instrument_is_not_identity_safe...``), a sell stop between the
   moved and the real bid is triggered by a price that never occurred. With one instrument per strategy this cannot happen, so
   ``run_many`` (``isolation="instrument"``, the default) registers one copy of the instrument per job (``EURUSD-J003.SIM``: own
   matching engine, order book and market state) and sends every job its own quote ticks, interleaved per time step; every
   data point is settled completely before the next one, so each strategy sees its solo sequence. The cost is one quote tick per
   job and tick. ``isolation="shared"`` keeps one instrument for all jobs (faster); its logs can differ from the solo logs and it
   exists for measurements only.

LIMITS (refused with a clear error): all jobs share the tick clock (``bar_ts`` = timestamps of the quote ticks; a job that needs
another clock - Turtle D1 with the New-York-close clock - raises ``ClockMismatch``), the tick count and the price precision.
The log clock (``ts_ms``), the D1 clock of Troika, costs, gap function, ``blocked`` array, spec, variant and ``trade_from`` are per
job.

FAILURE. If any job ends with an error (``EngineRejection``, an exception inside its callbacks, an unexpected final state, ticks
it never saw) ``run_many`` raises ``JobFailed`` naming every failed job after the engine has been disposed; no partial result is
returned. While the run goes on the other strategies are not affected (they read nothing of the failed one), but their logs are
discarded because the run is reported as failed. The first failed job's error is the exception's ``__cause__``.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from nautilus_trader.accounting.error import AccountError
from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.common.component import is_backtest_force_stop
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType, OmsType
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Money

from vektorix.backtest.costs import Costs
from vektorix.backtest.nautilus_feed import (
    DEFAULT_CHUNK_TICKS,
    chunk_bounds,
    make_quote_ticks,
    run_chunked,
)
from vektorix.backtest.nautilus_feed import _check_inputs as feed_check

__all__ = ["ACCOUNT_USD", "MAX_JOBS", "STRATEGIES", "ClockMismatch", "Job", "JobFailed", "run_many"]

ACCOUNT_USD = 100_000_000  # the same shared account the modules use for a solo run
MAX_JOBS = 300  # below the ~380 simultaneous worst-case positions the shared margin can carry (see the module docstring)
STRATEGIES = ("turtle", "breakout", "nr", "troika")
ISOLATIONS = ("instrument", "shared")


class ClockMismatch(ValueError):
    """A job needs tick timestamps other than the ones of the shared tick stream."""


class JobFailed(RuntimeError):
    """One or more jobs failed; ``failed`` maps the job names to their errors (the first one is ``__cause__``)."""

    def __init__(self, failed: dict[str, BaseException]) -> None:
        self.failed = failed
        super().__init__("; ".join(f"job {name!r}: {type(err).__name__}: {err}" for name, err in failed.items()))


@dataclass(frozen=True, eq=False)
class Job:
    """One strategy instance: the arguments of ``<strategy>_nautilus.run`` that are not the shared tick arrays.

    ``strategy``: ``turtle`` | ``breakout`` | ``nr`` | ``troika``. ``variant``: the module's ``Variant`` (``None`` for turtle).
    ``frame_ms``: bar length (turtle, breakout, nr). ``day_ts``: D1 clock by tick index (troika). ``bar_ts``: the tick clock this
    job needs, ``None`` = the shared one (a different clock is refused). ``ts_ms``: log clock, ``None`` = the shared one.
    """

    strategy: str
    spec: Any
    variant: Any = None
    frame_ms: int | None = None
    trade_from: int = 0
    in_gap: Callable[[int, int], bool] | None = None
    costs: Costs | None = None
    blocked: np.ndarray | None = None
    day_ts: np.ndarray | None = None
    bar_ts: np.ndarray | None = None
    ts_ms: np.ndarray | None = None
    name: str | None = None


def _label(job: Job, index: int) -> str:
    return job.name if job.name is not None else f"{job.strategy}#{index}"


def _validate(jobs: Sequence[Job], bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray) -> list[str]:
    if not jobs:
        raise ValueError("run_many: no jobs")
    if len(jobs) > MAX_JOBS:
        raise ValueError(f"run_many: {len(jobs)} jobs, at most {MAX_JOBS} (the shared account margin is not a model, see the module docstring)")
    n = len(bar_ts)
    for label, arr in (("ts_ms", ts_ms), ("bid", bid), ("ask", ask)):
        if len(arr) != n:
            raise ValueError(f"run_many: {label} has {len(arr)} ticks, bar_ts has {n}")
    names = [_label(j, i) for i, j in enumerate(jobs)]
    if len(set(names)) != len(names):
        raise ValueError(f"run_many: job names are not unique: {names}")
    for name, job in zip(names, jobs, strict=True):
        if job.strategy not in STRATEGIES:
            raise ValueError(f"job {name!r}: unknown strategy {job.strategy!r} (one of {STRATEGIES})")
        if job.strategy != "turtle" and job.variant is None:
            raise ValueError(f"job {name!r}: {job.strategy} needs a variant")
        if job.strategy == "troika":
            if job.day_ts is None:
                raise ValueError(f"job {name!r}: troika needs day_ts")
        elif job.frame_ms is None:
            raise ValueError(f"job {name!r}: {job.strategy} needs frame_ms")
        if job.bar_ts is not None and job.bar_ts is not bar_ts and not np.array_equal(job.bar_ts, bar_ts):
            raise ClockMismatch(f"job {name!r} needs tick timestamps that differ from the shared tick stream (for instance Turtle D1 with the "
                                f"New-York-close clock); jobs with different tick clocks cannot share one engine run: run them in separate "
                                f"run_many calls")
        for label, optional in (("blocked", job.blocked), ("day_ts", job.day_ts), ("ts_ms", job.ts_ms)):
            if optional is not None and len(optional) != n:
                raise ValueError(f"job {name!r}: {label} has {len(optional)} ticks, the tick stream has {n}")
    return names


def _build(job: Job, mod: Any, inst: CurrencyPair, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, index: int) -> Any:
    ids = {"strategy_id": job.strategy.upper(), "order_id_tag": f"{index:03d}"}  # unique per job: StrategyId e.g. ``NR-003``
    log_clock = job.ts_ms if job.ts_ms is not None else ts_ms
    if job.strategy == "nr":
        return mod.make_strategy(inst, log_clock, job.frame_ms, job.spec, job.variant, job.trade_from, job.in_gap, job.costs, job.blocked, **ids)
    if job.strategy == "breakout":
        return mod.make_strategy(inst, log_clock, bid, ask, job.frame_ms, job.spec, job.variant, job.trade_from, job.in_gap, job.costs,
                                 job.blocked, **ids)
    if job.strategy == "turtle":
        return mod.make_strategy(inst, log_clock, bid, ask, job.frame_ms, job.spec, job.trade_from, job.in_gap, job.costs, job.blocked, **ids)
    return mod.make_strategy(inst, log_clock, bid, ask, job.day_ts, job.variant, job.spec, job.trade_from, job.in_gap, job.costs, job.blocked,
                             **ids)


def _job_instrument(base: CurrencyPair, index: int) -> CurrencyPair:
    """``base`` under its own id (``EURUSD-J003.SIM``): its own matching engine, order book and market state in the venue."""
    d = dict(CurrencyPair.to_dict(base))
    d["id"], d["raw_symbol"] = f"EURUSD-J{index:03d}.{base.id.venue.value}", f"EURUSD-J{index:03d}"
    return CurrencyPair.from_dict(d)


def _feed_instruments(engine: BacktestEngine, instruments: Sequence[CurrencyPair], clock: np.ndarray, bid: np.ndarray, ask: np.ndarray,
                      digits: int, chunk_ticks: int) -> None:
    """``nautilus_feed.run_chunked`` for several instruments that all follow the same ticks: per time step one quote tick per
    instrument (in job order, the stable sort of ``add_data`` keeps that order), ``chunk_ticks`` time steps per chunk. The
    streaming protocol, the force-stop handling and the ``AccountError`` handling are the ones of ``run_chunked``."""
    feed_check(clock, bid, ask)
    try:
        for start, stop in chunk_bounds(len(clock), chunk_ticks):
            per_instrument = [make_quote_ticks(inst, clock[start:stop], bid[start:stop], ask[start:stop], digits) for inst in instruments]
            ticks = [tick for step in zip(*per_instrument, strict=True) for tick in step]
            del per_instrument
            engine.add_data(ticks)
            del ticks
            engine.run(streaming=True)
            engine.clear_data()
            if is_backtest_force_stop():
                return  # ``run`` has already called ``end()``
    except AccountError:
        engine.clear_data()
        engine.end()
        return
    engine.end()


def run_many(jobs: Sequence[Job], bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, *,
             chunk_ticks: int | None = None, account_usd: int = ACCOUNT_USD, isolation: str = "instrument") -> list[Any]:
    """Run every job on the same ticks in one engine; returns the jobs' logs in job order (each equal to the solo ``run``).

    ``bar_ts`` stamps the engine's quote ticks, ``ts_ms`` is the default log clock, ``bid`` / ``ask`` are integer points.
    ``isolation="instrument"`` (default): every job trades its own copy of the instrument (own matching engine), the logs are
    identical to solo runs. ``isolation="shared"``: all jobs trade ONE instrument; faster, but NOT identity-safe (module
    docstring, section 3) - for measurements only. ``chunk_ticks``: time steps per chunk (``None``: about
    ``DEFAULT_CHUNK_TICKS`` quote ticks per chunk, i.e. that many divided by the number of jobs in instrument mode).
    Raises ``ClockMismatch`` for a job that needs another tick clock, ``ValueError`` for malformed jobs / arrays, ``JobFailed``
    when a job fails (see the module docstring).
    """
    if isolation not in ISOLATIONS:
        raise ValueError(f"run_many: isolation must be one of {ISOLATIONS}, got {isolation!r}")
    names = _validate(jobs, bar_ts, ts_ms, bid, ask)
    mods = {s: importlib.import_module(f"vektorix.backtest.{s}_nautilus") for s in {j.strategy for j in jobs}}
    base = [mods[j.strategy].make_instrument(j.spec) for j in jobs]
    digits = jobs[0].spec.digits
    for name, job in zip(names, jobs, strict=True):
        if job.spec.digits != digits:
            raise ValueError(f"job {name!r}: {job.spec.digits} price digits, job {names[0]!r} has {digits}: one tick stream has one precision")
    # the instrument depends on the spec's price precision only (``make_instrument``), so one precision means one instrument
    insts = [base[0]] * len(jobs) if isolation == "shared" else [_job_instrument(b, i) for i, b in enumerate(base)]
    steps = chunk_ticks if chunk_ticks is not None else (DEFAULT_CHUNK_TICKS if isolation == "shared" else max(1, DEFAULT_CHUNK_TICKS // len(jobs)))
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    first = mods[jobs[0].strategy]
    engine.add_venue(venue=first.VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(account_usd, USD)])
    for inst in dict.fromkeys(insts):  # one instrument in shared mode, one per job otherwise
        engine.add_instrument(inst)
    strategies = [_build(job, mods[job.strategy], inst, ts_ms, bid, ask, i) for i, (job, inst) in enumerate(zip(jobs, insts, strict=True))]
    for strategy in strategies:
        engine.add_strategy(strategy)
    failed: dict[str, BaseException] = {}
    try:
        if isolation == "shared":
            run_chunked(engine, insts[0], bar_ts, bid, ask, digits, steps)
        else:
            _feed_instruments(engine, insts, bar_ts, bid, ask, digits, steps)
        for name, job, strategy in zip(names, jobs, strategies, strict=True):
            if job.strategy == "nr":
                strategy.check_final_state(engine)
            if strategy.error is None and strategy._n != len(bar_ts):
                strategy.error = RuntimeError(f"saw {strategy._n} of {len(bar_ts)} ticks: the engine stopped early")
            if strategy.error is not None:
                failed[name] = strategy.error
    finally:
        engine.dispose()
    if failed:
        raise JobFailed(failed) from next(iter(failed.values()))
    return [s.result for s in strategies]
