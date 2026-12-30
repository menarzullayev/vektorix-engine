"""Chunked tick feed for a NautilusTrader ``BacktestEngine`` (memory-bounded replacement for ``add_data`` + ``run``).

PROBLEM. ``{turtle,breakout,nr,troika}_nautilus.run`` build every ``QuoteTick`` first (``make_ticks``), call
``engine.add_data(ticks)`` once and ``engine.run()``. That is fine for a few million ticks; for about 60 million
ticks (five years of one instrument) the tick objects alone (a ``QuoteTick`` is 120 bytes plus list slots) would be
several GB per worker process. ``run_chunked`` builds, runs and releases the ticks ``chunk_ticks`` at a time.

HOW. The engine's own streaming mode is used, exactly as documented in ``BacktestEngine.run``:

    for chunk:  engine.add_data(chunk); engine.run(streaming=True); engine.clear_data()
    engine.end()

WHAT WAS VERIFIED (nautilus_trader 1.231, by reading ``backtest/engine.pyx`` and by the tests in
``tests/integration/test_nautilus_feed.py``; "tests" means the assertion is executed there):

* ``run(streaming=True)`` does not call ``end()``; it returns when the data of the batch is exhausted, without
  advancing time-alert/timer events beyond the last tick of the batch (``_flush_accumulator_events(self._last_ns)``).
  ``end()`` flushes timers up to ``_end_ns`` (= timestamp of the last tick of the LAST batch, because every ``run``
  without explicit ``end`` sets it), stops trader, data/risk/exec engines and emulator, settles the venues, and
  writes the post-run log. Strategy ``on_stop`` is called by ``end()`` only: exactly once (tests).
* Start-up (``kernel.start()``, strategy ``on_start``, account initialisation) happens only when ``_iteration == 0``,
  i.e. in the first batch. ``clear_data`` empties the engine's data list and replaces its data iterator; it does not
  touch instruments, cache, venues, matching engines, strategies, orders or positions. A strategy keeps its Python
  state (the same object), the cache keeps orders/positions, the simulated exchange keeps resting orders (stop and
  limit orders stay in the matching engine across the batch boundary, and trigger on the first tick of the next
  batch) and the last quote (tests: entry in one chunk and stop/limit exit in a later chunk).
* Each ``run`` sets ``start`` to the ``ts_init`` of the first tick of the batch and sets all component clocks to it.
  Clocks must therefore never move backwards: the feed must be globally non-decreasing in time. ``run_chunked``
  checks this up front and raises ``ValueError`` otherwise. (A single ``add_data`` call sorts its list by
  ``ts_init`` with a stable sort; chunks are never re-sorted against each other, hence the check.) Equal timestamps
  across a chunk boundary are allowed and keep their order (tests: ticks sharing one millisecond across a boundary).
* ``add_data`` registers the data client and the subscription name on the first batch; both survive
  ``clear_data``, so the strategy's ``subscribe_quote_ticks`` (made in ``on_start``) keeps working in later batches.
* ``BacktestEngine.run`` itself calls ``end()`` when a forced stop was raised during a batch (``FORCE_STOP``);
  ``run_chunked`` then stops feeding and does NOT call ``end()`` a second time. An ``AccountError`` is re-raised by a
  streaming ``run`` (a non-streaming run swallows it, forces a stop and ends); ``run_chunked`` catches it and calls
  ``end()``, which reproduces the single-run behaviour (see "NOT verified").
* Memory: after ``clear_data`` the engine releases its two references to the batch (its own list and the iterator's
  copy); the only remaining references to old ticks are the cache's bounded quote-tick deque (default capacity
  10 000 ticks per instrument) and whatever a strategy stores itself. The test measures live tick bytes through
  ``tracemalloc`` (``QuoteTick`` objects are neither GC-tracked nor weak-referenceable, so ``gc`` cannot count them).

Not used on purpose: ``BacktestEngine.add_data_iterator`` (generator of batches). It was read, not run: the engine
then computes ``start``/``end`` from ``self._data`` (empty) as ``0`` and the year 2100, and ``add_data`` is not called, so
the market data client and the subscription names are not registered. That changes timer flushing and subscription
handling relative to a single run, which would have to be proven separately.

NOT verified: (1) strategies that use timers/time alerts or bar aggregation inside the engine (none of the four
modules does; their bars are built by ``TickBarBuilder`` inside the strategy); the source says timers are held back
at a batch end and fired by the first tick of the next batch, but this is not exercised. (2) The ``AccountError``
path (it needs a negative balance on a margin account; not reproduced, the handler is a literal mirror of the
engine's own non-streaming code). (3) Runs of tens of millions of ticks: the memory numbers are from 300 000
ticks. (4) Other order types/venue configs than market, stop-market and limit on a HEDGING margin venue.
"""

from __future__ import annotations

import numpy as np
from nautilus_trader.accounting.error import AccountError
from nautilus_trader.backtest.engine import BacktestEngine
from nautilus_trader.common.component import is_backtest_force_stop
from nautilus_trader.model.data import QuoteTick
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Price, Quantity

__all__ = ["DEFAULT_CHUNK_TICKS", "QUOTE_SIZE", "chunk_bounds", "make_quote_ticks", "run_chunked"]

DEFAULT_CHUNK_TICKS = 1_000_000
QUOTE_SIZE = Quantity.from_int(1_000_000_000)  # same as ``turtle_nautilus.QUOTE_SIZE``


def make_quote_ticks(instrument: CurrencyPair, clock: np.ndarray, bid: np.ndarray, ask: np.ndarray, digits: int,
                     quote_size: Quantity = QUOTE_SIZE) -> list[QuoteTick]:
    """Quote ticks from integer point arrays, stamped with ``clock`` (milliseconds -> nanoseconds).

    Same expression as ``turtle_nautilus.make_ticks`` (prices, sizes and both timestamps are identical)."""
    scale = 10**digits
    return [QuoteTick(instrument.id, Price(b / scale, digits), Price(a / scale, digits), quote_size, quote_size, t * 1_000_000, t * 1_000_000)
            for t, b, a in zip(clock.tolist(), bid.tolist(), ask.tolist(), strict=True)]


def chunk_bounds(n: int, chunk_ticks: int) -> list[tuple[int, int]]:
    """Half-open index ranges ``[start, stop)`` that cover ``n`` ticks in chunks of ``chunk_ticks``."""
    if chunk_ticks < 1:
        raise ValueError(f"chunk_ticks must be >= 1, got {chunk_ticks}")
    return [(s, min(s + chunk_ticks, n)) for s in range(0, n, chunk_ticks)]


def _check_inputs(clock: np.ndarray, bid: np.ndarray, ask: np.ndarray) -> None:
    if clock.ndim != 1 or bid.ndim != 1 or ask.ndim != 1:
        raise ValueError("clock, bid and ask must be one-dimensional arrays")
    if not (len(clock) == len(bid) == len(ask)):
        raise ValueError(f"clock, bid and ask must have one length, got {len(clock)}, {len(bid)}, {len(ask)}")
    if len(clock) == 0:
        raise ValueError("no ticks to feed")  # ``add_data`` rejects an empty list as well
    if not np.issubdtype(clock.dtype, np.integer):
        raise ValueError(f"clock must hold integer milliseconds, got dtype {clock.dtype}")
    if bool(np.any(clock[1:] < clock[:-1])):
        raise ValueError("clock must be non-decreasing: chunks are not sorted against each other")


def run_chunked(engine: BacktestEngine, instrument: CurrencyPair, clock: np.ndarray, bid: np.ndarray, ask: np.ndarray,
                digits: int, chunk_ticks: int = DEFAULT_CHUNK_TICKS, quote_size: Quantity = QUOTE_SIZE) -> int:
    """Feed ``clock``/``bid``/``ask`` to an already configured ``engine`` in chunks and finish the run.

    The engine must already hold its venue, ``instrument`` and strategies and must be fresh (no data added, not run).
    Replaces ``engine.add_data(make_ticks(...)); engine.run()``: on return the engine is in the state a single run
    leaves (``end()`` has been called), so the caller only disposes it. Nothing here calls ``dispose``.

    Only one chunk of ``QuoteTick`` objects exists at a time (plus the cache's bounded deque). Returns the number of
    chunks that were fed (fewer than planned only if the engine force-stopped)."""
    _check_inputs(clock, bid, ask)
    bounds = chunk_bounds(len(clock), chunk_ticks)
    fed = 0
    try:
        for start, stop in bounds:
            ticks = make_quote_ticks(instrument, clock[start:stop], bid[start:stop], ask[start:stop], digits, quote_size)
            engine.add_data(ticks)
            del ticks  # the engine holds its own references until ``clear_data``
            fed += 1
            engine.run(streaming=True)
            engine.clear_data()
            if is_backtest_force_stop():
                return fed  # ``run`` has already called ``end()``
    except AccountError:
        # a non-streaming ``run`` logs this, forces a stop and ends; a streaming one re-raises it
        engine.clear_data()
        engine.end()
        return fed
    engine.end()
    return fed
