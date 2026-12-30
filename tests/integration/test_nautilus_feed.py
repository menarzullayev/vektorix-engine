"""``nautilus_feed.run_chunked`` must leave the engine exactly as one ``add_data`` + ``run()`` does, with bounded memory.

Everything is compared through a small probe strategy (market entry, stop-market and limit exits bound to the
position, sibling cancelled when one exit fills) whose fills, order ids, counters and the engine's final state are
recorded. Nothing here computes or prints a performance figure.
"""

from __future__ import annotations

import functools
import inspect
import tracemalloc
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import numpy as np
import pytest

pytest.importorskip("nautilus_trader")

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
from nautilus_trader.model.instruments import CurrencyPair
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

from tests.unit.test_turtle_reference import H1, SPEC, walk
from vektorix.backtest import nautilus_feed as nf
from vektorix.backtest import turtle_nautilus as tn
from vektorix.backtest import turtle_reference as tr
from vektorix.backtest.costs import ZERO

BASE_MS = 1_500_000_000_000
N = 300_000
SL_PTS, TP_PTS, SPIKE_PTS = 25, 40, 300
UNITS = 10_000
QUOTE_CACHE_TICKS = 10_000  # default capacity of the cache's quote-tick deque per instrument
Fill = tuple[str, int, float, float]  # role, ts_event, price, quantity


# --- probe strategy ----------------------------------------------------------------------------------------------
class Probe(Strategy):  # type: ignore[misc]
    """Enters at market on scripted tick indices (when flat), then brackets the position with a stop-market and a limit."""

    def __init__(self, inst: CurrencyPair, script: dict[int, OrderSide], hook: Callable[[int], None] | None = None) -> None:
        super().__init__(StrategyConfig(strategy_id="PROBE-001"))
        self.inst, self.script, self.hook = inst, script, hook
        self.n = 0  # ticks seen so far; the tick being handled has index ``n - 1``
        self.roles: dict[str, str] = {}
        self.sibling: dict[str, Any] = {}
        self.fills: list[Fill] = []
        self.ids: list[tuple[str, str, str, str]] = []  # role, client order id, position id, venue order id
        self.submits: list[tuple[int, str]] = []  # tick index at which the strategy submitted, role
        self.count: Counter[str] = Counter()
        self.pending = False
        self.error: BaseException | None = None

    def on_start(self) -> None:
        self.count["on_start"] += 1
        self.subscribe_quote_ticks(self.inst.id)

    def on_stop(self) -> None:
        self.count["on_stop"] += 1

    def on_order_rejected(self, event: Any) -> None:
        self.count["rejected"] += 1
        self.error = self.error or RuntimeError(f"rejected: {event}")

    def on_order_denied(self, event: Any) -> None:
        self.count["denied"] += 1
        self.error = self.error or RuntimeError(f"denied: {event}")

    def on_order_canceled(self, event: Any) -> None:
        self.count["canceled"] += 1

    def on_quote_tick(self, tick: Any) -> None:
        try:
            k = self.n
            self.n += 1
            self.count["ticks"] += 1
            if self.hook is not None:
                self.hook(k)
            side = self.script.get(k)
            if side is None:
                return
            if self.pending or self.cache.positions_open(strategy_id=self.id):
                self.count["entry_skipped"] += 1
                return
            order = self.order_factory.market(self.inst.id, side, Quantity.from_int(UNITS))
            self.roles[order.client_order_id.value] = "ENTRY"
            self.pending = True
            self.submits.append((k, "ENTRY"))
            self.submit_order(order)
        except Exception as exc:  # Nautilus would swallow it
            self.error = self.error or exc

    def on_order_filled(self, event: Any) -> None:
        try:
            role = self.roles[event.client_order_id.value]
            self.fills.append((role, int(event.ts_event), float(event.last_px), float(event.last_qty)))
            self.ids.append((role, event.client_order_id.value, str(event.position_id), event.venue_order_id.value))
            self.count[f"fill_{role}"] += 1
            if role == "ENTRY":
                self.pending = False
                self._bracket(event)
            else:
                sibling = self.sibling.pop(event.client_order_id.value)
                self.sibling.pop(sibling.client_order_id.value, None)
                if sibling.is_open:
                    self.cancel_order(sibling)
        except Exception as exc:
            self.error = self.error or exc

    def _bracket(self, event: Any) -> None:
        scale = 10**self.inst.price_precision
        px = round(float(event.last_px) * scale)
        long = event.order_side == OrderSide.BUY
        exit_side = OrderSide.SELL if long else OrderSide.BUY
        sl = px - SL_PTS if long else px + SL_PTS
        tp = px + TP_PTS if long else px - TP_PTS
        k = self.n - 1
        stop = self.order_factory.stop_market(self.inst.id, exit_side, event.last_qty, Price(sl / scale, self.inst.price_precision), reduce_only=True)
        limit = self.order_factory.limit(self.inst.id, exit_side, event.last_qty, Price(tp / scale, self.inst.price_precision), reduce_only=True)
        self.roles[stop.client_order_id.value], self.roles[limit.client_order_id.value] = "SL", "TP"
        self.sibling[stop.client_order_id.value], self.sibling[limit.client_order_id.value] = limit, stop
        self.submits += [(k, "SL"), (k, "TP")]
        self.submit_order(stop, position_id=event.position_id)
        self.submit_order(limit, position_id=event.position_id)


# --- scenarios ---------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Trade:
    """A scripted trade: market entry at tick ``entry``; the exit is forced by a one-tick spike at tick ``exit`` (or never)."""

    entry: int
    side: OrderSide
    exit: int | None
    kind: str = "SL"  # SL: spike against the position, TP: spike in its favour


@dataclass(frozen=True)
class Scenario:
    clock: np.ndarray
    bid: np.ndarray
    ask: np.ndarray
    script: dict[int, OrderSide]
    trades: tuple[Trade, ...]


def build(clock: np.ndarray, trades: tuple[Trade, ...], seed: int) -> Scenario:
    """A seeded random walk. Inside each scripted trade the price is flat until the forcing spike, so the exit happens
    on exactly the planned tick; between them regular entries every ~1500 ticks produce exits by the random walk."""
    n = len(clock)
    rng = np.random.default_rng(seed)
    bid = 110_000 + np.cumsum(rng.integers(-3, 4, n)).astype(np.int64)
    script: dict[int, OrderSide] = {}
    keep_clear: list[tuple[int, int]] = []
    last_end = -1
    for t in sorted(trades, key=lambda t: t.entry):
        end = n if t.exit is None else t.exit
        assert t.entry > last_end + 3000, "scripted trades must be well apart"
        last_end = end
        bid[t.entry:end] = bid[t.entry]
        if t.exit is not None:
            up = (t.side == OrderSide.BUY) == (t.kind == "TP")
            bid[t.exit] = bid[t.entry] + (SPIKE_PTS if up else -SPIKE_PTS)
        script[t.entry] = t.side
        keep_clear.append((t.entry - 2500, end + 2500))
    sides = [OrderSide.BUY, OrderSide.SELL]
    for k in range(1200, n - 600, 1500):
        k += int(rng.integers(0, 400))
        side = sides[int(rng.integers(0, 2))]
        if not any(a <= k <= b for a, b in keep_clear):
            script[k] = side
    return Scenario(clock, bid, bid + 8, script, trades)


def unique_clock(n: int = N) -> np.ndarray:
    return BASE_MS + np.arange(n, dtype=np.int64) * 7


def explicit_trades(n: int = N) -> tuple[Trade, ...]:
    """Entries/exits placed on the first and last tick of every chunk of 1 000 AND of 50 000 ticks."""
    b, s = OrderSide.BUY, OrderSide.SELL
    return (
        Trade(50_000, b, 50_300, "TP"),   # submitted on the first tick of a chunk
        Trade(99_999, s, 100_400, "SL"),  # submitted on the last tick of a chunk, exit in the next chunk
        Trade(149_000, b, 150_000, "SL"),  # the stop fires on the first tick of a chunk
        Trade(199_000, s, 199_999, "SL"),  # the stop fires on the last tick of a chunk
        Trade(249_500, b, 250_000, "TP"),  # the limit fires on the first tick of a chunk
        Trade(274_990, s, 275_010, "TP"),
        Trade(n - 500, b, None),  # still open, with its two exit orders resting, when the data ends
    )


@functools.cache
def scenario_unique() -> Scenario:
    return build(unique_clock(), explicit_trades(), seed=7)


def straddling(clock: np.ndarray, c: int) -> list[int]:
    """Chunk boundaries (index of the first tick of a chunk) whose two neighbouring ticks share a timestamp."""
    return [m for m in range(c, len(clock), c) if clock[m - 1] == clock[m]]


@functools.cache
def scenario_groups() -> Scenario:
    """Groups of 4 ticks per millisecond. Chunks of 1 002 and 50 002 ticks put odd-numbered boundaries inside a group."""
    clock = BASE_MS + np.arange(N, dtype=np.int64) // 4
    b, s = OrderSide.BUY, OrderSide.SELL
    trades = (
        Trade(51_102 - 200, b, 51_102, "SL"),        # exit on the first tick after a boundary inside a group (C=1002)
        Trade(101_202, s, 101_502, "TP"),            # entry submitted on the first tick after such a boundary
        Trade(151_302 - 1, b, 151_302 + 250, "SL"),  # entry submitted on the last tick before such a boundary
        Trade(200_000 - 100, s, 200_000 + 10, "SL"),
        Trade(250_010 - 1, s, 250_010 + 300, "TP"),  # (C=50_002) the fifth boundary
    )
    return build(clock, trades, seed=11)


@functools.cache
def scenario_random_ties() -> Scenario:
    """Gaps of 0, 1 or 2 ms between ticks: about a third of all neighbouring ticks share a timestamp."""
    clock = BASE_MS + np.cumsum(np.random.default_rng(3).integers(0, 3, N)).astype(np.int64)
    return build(clock, (), seed=13)


# --- engine ------------------------------------------------------------------------------------------------------
def make_engine() -> tuple[BacktestEngine, CurrencyPair]:
    """The set-up of ``turtle_nautilus.run`` (venue, account, instrument)."""
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=tn.VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(tn.ACCOUNT_USD, USD)])
    inst = tn.make_instrument(SPEC)
    engine.add_instrument(inst)
    return engine, inst


def run_probe(sc: Scenario, chunk: int | None, hook: Callable[[int], None] | None = None) -> dict[str, Any]:
    """``chunk=None``: one ``add_data`` + ``run()`` with ``turtle_nautilus.make_ticks``; else ``run_chunked``."""
    engine, inst = make_engine()
    probe = Probe(inst, sc.script, hook)
    engine.add_strategy(probe)
    try:
        if chunk is None:
            engine.add_data(tn.make_ticks(inst, sc.clock, sc.bid, sc.ask, SPEC.digits))
            engine.run()
            fed = 1
        else:
            fed = nf.run_chunked(engine, inst, sc.clock, sc.bid, sc.ask, SPEC.digits, chunk_ticks=chunk)
        res = engine.get_result()
        cache = engine.kernel.cache
        account = cache.account_for_venue(tn.VENUE)
        state = {
            "iterations": res.iterations, "events": res.total_events, "orders": res.total_orders, "positions": res.total_positions,
            "summary": dict(res.summary), "open_positions": len(cache.positions_open()), "open_orders": len(cache.orders_open()),
            "closed_orders": len(cache.orders_closed()), "balance": str(account.balance_total(USD)), "clock_ns": engine.kernel.clock.timestamp_ns(),
        }
    finally:
        engine.dispose()
    assert probe.error is None, probe.error
    return {"fills": probe.fills, "ids": probe.ids, "submits": probe.submits, "count": dict(probe.count), "state": state, "chunks": fed}


def assert_same(got: dict[str, Any], want: dict[str, Any], what: str) -> None:
    """Every compared item on its own, so a failure names the item and the first differing row."""
    for key in ("fills", "ids", "submits"):
        a, b = got[key], want[key]
        first = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), None)
        assert len(a) == len(b) and first is None, f"{what}: {key} differ (len {len(a)} vs {len(b)}, first row {first}: {a[first] if first is not None else ''} vs {b[first] if first is not None else ''})"
    assert got["count"] == want["count"], f"{what}: counters {got['count']} vs {want['count']}"
    assert got["state"] == want["state"], f"{what}: final engine state {got['state']} vs {want['state']}"


@functools.cache
def single_run(name: str) -> dict[str, Any]:
    return run_probe({"unique": scenario_unique, "groups": scenario_groups, "random": scenario_random_ties}[name](), None)


# --- 1. chunk sizes and the three boundary cases -------------------------------------------------------------------
def test_the_scenario_is_a_real_trading_run() -> None:
    ref = single_run("unique")
    c = ref["count"]
    assert c["on_start"] == 1 and c["on_stop"] == 1, c
    assert c["ticks"] == N and c["fill_ENTRY"] >= 100 and c["fill_SL"] >= 20 and c["fill_TP"] >= 20, c
    assert c["canceled"] == c["fill_SL"] + c["fill_TP"], "every exit fill cancels its sibling, exactly once"
    assert not {"rejected", "denied"} & set(c)
    assert ref["state"]["open_positions"] == 1 and ref["state"]["open_orders"] == 2, ref["state"]  # the last scripted trade is still open


def boundary_cases(c: int) -> dict[str, bool]:
    """Which of the three chunk-boundary cases occur in the single run's own record, for chunk size ``c``."""
    sc, ref = scenario_unique(), single_run("unique")
    clock_ns = sc.clock * 1_000_000

    def idx(ts: int) -> int:  # timestamps are unique, so a tick is found by its time
        return int(np.searchsorted(clock_ns, ts))

    entries = [idx(f[1]) for f in ref["fills"] if f[0] == "ENTRY"]
    exits = [idx(f[1]) for f in ref["fills"] if f[0] != "ENTRY"]
    stops = [idx(f[1]) for f in ref["fills"] if f[0] == "SL"]
    submitted = [k for k, role in ref["submits"] if role == "ENTRY"]
    pairs = list(zip(entries, exits, strict=False))  # the probe holds one position at a time: fills alternate
    return {
        "a: boundary between an entry and its exit": any(e // c != x // c for e, x in pairs),
        "b: stop fills on the first tick of a chunk": any(k % c == 0 for k in stops),
        "b: stop fills on the last tick of a chunk": any(k % c == c - 1 for k in stops),
        "b: limit fills on the first tick of a chunk": any(idx(f[1]) % c == 0 for f in ref["fills"] if f[0] == "TP"),
        "c: order submitted on the first tick of a chunk": any(k % c == 0 for k in submitted),
        "c: order submitted on the last tick of a chunk": any(k % c == c - 1 for k in submitted),
    }


@pytest.mark.parametrize("c", [1_000, 50_000])
def test_the_three_boundary_cases_really_occur(c: int) -> None:
    cases = boundary_cases(c)
    assert all(cases.values()), f"chunk={c}: {cases}"


@pytest.mark.parametrize("c", [1_000, 50_000, 1_000_000])
def test_chunked_run_is_identical_to_a_single_run(c: int) -> None:
    got = run_probe(scenario_unique(), c)
    assert got["chunks"] == -(-N // c)
    assert_same(got, single_run("unique"), f"chunk={c}")


# --- 2. equal timestamps across a chunk boundary --------------------------------------------------------------------
@pytest.mark.parametrize("c", [1_002, 50_002])
def test_ticks_sharing_a_millisecond_across_a_boundary_groups_of_four(c: int) -> None:
    sc = scenario_groups()
    st = straddling(sc.clock, c)
    assert len(st) >= 3, f"chunk={c}: only {len(st)} boundaries split a millisecond"
    for b in (51_102, 101_202, 151_302) if c == 1_002 else (250_010,):
        assert b in st and sc.clock[b - 1] == sc.clock[b], f"boundary {b} must split a millisecond"
    got = run_probe(sc, c)
    assert got["count"]["fill_SL"] >= 5 and got["count"]["fill_TP"] >= 5, got["count"]
    assert_same(got, single_run("groups"), f"groups chunk={c}")


@pytest.mark.parametrize("c", [1_000, 50_000])
def test_ticks_sharing_a_millisecond_across_a_boundary_random_gaps(c: int) -> None:
    sc = scenario_random_ties()
    assert len(straddling(sc.clock, c)) >= 1
    got = run_probe(sc, c)
    assert got["count"]["fill_ENTRY"] >= 100
    assert_same(got, single_run("random"), f"random ties chunk={c}")


# --- 3. memory ----------------------------------------------------------------------------------------------------------
def tick_line() -> int:
    """Line number, in ``nautilus_feed.py``, of the statement that constructs the ``QuoteTick`` objects."""
    lines, first = inspect.getsourcelines(nf.make_quote_ticks)
    return first + next(i for i, text in enumerate(lines) if "QuoteTick(" in text)


def live_tick_bytes() -> int:
    """Live bytes allocated by that one line: the ``QuoteTick`` objects that exist right now (``QuoteTick`` is neither
    GC-tracked nor weak-referenceable, so ``gc`` cannot count them; ``tracemalloc`` sees their allocation site)."""
    snap = tracemalloc.take_snapshot().filter_traces([tracemalloc.Filter(True, nf.__file__)])
    return sum(s.size for s in snap.statistics("lineno") if s.traceback[0].lineno == tick_line())


def test_chunked_run_holds_about_one_chunk_of_ticks_not_all() -> None:
    chunk = 20_000
    sc = scenario_unique()
    live_chunked: list[int] = []

    def sample_chunked(k: int) -> None:
        if k % chunk in (0, chunk - 1):  # first tick of a chunk (the old one must be gone) and last tick (the new one is fully there)
            live_chunked.append(live_tick_bytes())

    live_single: list[int] = []

    def sample_single(k: int) -> None:
        if k == N - 1:
            live_single.append(live_tick_bytes())

    def feed_single(hook: Callable[[int], None]) -> None:
        engine, inst = make_engine()
        engine.add_strategy(Probe(inst, sc.script, hook))
        try:
            engine.add_data(nf.make_quote_ticks(inst, sc.clock, sc.bid, sc.ask, SPEC.digits))
            engine.run()
        finally:
            engine.dispose()

    tracemalloc.start()
    try:
        tracemalloc.reset_peak()
        feed_single(sample_single)
        peak_single = tracemalloc.get_traced_memory()[1]
        tracemalloc.clear_traces()
        tracemalloc.reset_peak()
        run_probe(sc, chunk, sample_chunked)
        peak_chunked = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()

    per_tick = live_single[0] / N
    max_live_ticks = max(live_chunked) / per_tick
    msg = (f"QuoteTick bytes alive at the end of a single run: {live_single[0] / 2**20:.1f} MiB = {per_tick:.0f} B/tick for {N} ticks; "
           f"chunked (chunk={chunk}): max live {max(live_chunked) / 2**20:.2f} MiB = {max_live_ticks:.0f} ticks = {max_live_ticks / chunk:.2f} chunks "
           f"(cache keeps up to {QUOTE_CACHE_TICKS}); tracemalloc peak whole process: single {peak_single / 2**20:.1f} MiB, chunked {peak_chunked / 2**20:.1f} MiB")
    print(msg)
    assert live_single[0] > 0.8 * N * 100, msg  # the instrument is working: a QuoteTick is 120 bytes
    assert max_live_ticks <= 2 * chunk, msg
    assert max_live_ticks >= 0.9 * chunk, msg  # and it does see the whole chunk, so the bound above is not vacuous
    assert peak_chunked < peak_single / 3, msg


# --- 4. applicability to the four modules: the Turtle set-up with run_chunked -------------------------------------------
def turtle_run_chunked(bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, frame_ms: int, spec: tr.Spec, chunk: int) -> tr.Log:
    """``turtle_nautilus.run`` line for line, except that ``add_data(make_ticks(..))`` + ``run()`` is one ``run_chunked``."""
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=tn.VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(tn.ACCOUNT_USD, USD)])
    inst = tn.make_instrument(spec)
    engine.add_instrument(inst)
    strategy = tn.TurtleStrategy(inst, spec, ts_ms, frame_ms, 0, None, ZERO, ask - bid)
    engine.add_strategy(strategy)
    try:
        nf.run_chunked(engine, inst, bar_ts, bid, ask, spec.digits, chunk_ticks=chunk)
    finally:
        engine.dispose()
    if strategy.error is not None:
        raise strategy.error
    return strategy.result


@pytest.mark.parametrize("chunk", [997, 10_000, 1_000_000])
def test_turtle_log_from_a_chunked_feed_equals_turtle_nautilus_run(chunk: int) -> None:
    ts, bid, ask = walk(bars=1500, seed=5)
    want = tn.run(ts, ts, bid, ask, H1, SPEC)
    got = turtle_run_chunked(ts, ts, bid, ask, H1, SPEC, chunk)
    assert len(want.events) > 10 and any(e[2] == "EXIT" for e in want.events), "the walk must trade, or the comparison is empty"
    assert got.events == want.events
    assert got.costs == want.costs
    assert len(got.bars) == len(want.bars) and all(x[:9] == y[:9] and x[10] == y[10] and (x[9] == y[9] or (np.isnan(x[9]) and np.isnan(y[9])))
                                                   for x, y in zip(got.bars, want.bars, strict=True))


def test_ticks_are_built_exactly_like_turtle_nautilus_make_ticks() -> None:
    ts, bid, ask = walk(bars=50, seed=3)
    inst = tn.make_instrument(SPEC)
    want = tn.make_ticks(inst, ts, bid, ask, SPEC.digits)
    got = [t for lo in range(0, len(ts), 777) for t in nf.make_quote_ticks(inst, ts[lo:lo + 777], bid[lo:lo + 777], ask[lo:lo + 777], SPEC.digits)]
    assert nf.QUOTE_SIZE == tn.QUOTE_SIZE
    assert len(got) == len(want) == len(ts)
    assert [t.to_dict(t) for t in got] == [t.to_dict(t) for t in want]


# --- validation (negative tests) ------------------------------------------------------------------------------------------
def tiny() -> tuple[BacktestEngine, CurrencyPair, np.ndarray, np.ndarray, np.ndarray]:
    engine, inst = make_engine()
    ts = np.arange(10, dtype=np.int64) + BASE_MS
    bid = np.full(10, 110_000, dtype=np.int64)
    return engine, inst, ts, bid, bid + 8


def test_chunk_bounds_cover_everything_once() -> None:
    assert nf.chunk_bounds(10, 4) == [(0, 4), (4, 8), (8, 10)]
    assert nf.chunk_bounds(8, 4) == [(0, 4), (4, 8)]
    assert nf.chunk_bounds(3, 1_000_000) == [(0, 3)]


@pytest.mark.parametrize(("what", "args"), [
    ("chunk_ticks must be", {"chunk_ticks": 0}),
    ("non-decreasing", {"clock": np.array([5, 4, 6, 7, 8, 9, 10, 11, 12, 13], dtype=np.int64)}),
    ("one length", {"bid": np.full(9, 110_000, dtype=np.int64)}),
    ("no ticks", {"clock": np.array([], dtype=np.int64), "bid": np.array([], dtype=np.int64), "ask": np.array([], dtype=np.int64)}),
    ("integer milliseconds", {"clock": np.arange(10, dtype=np.float64)}),
    ("one-dimensional", {"clock": np.zeros((2, 5), dtype=np.int64)}),
])
def test_bad_input_is_refused_before_anything_is_fed(what: str, args: dict[str, Any]) -> None:
    engine, inst, ts, bid, ask = tiny()
    kw: dict[str, Any] = {"clock": ts, "bid": bid, "ask": ask, "chunk_ticks": 5} | args
    try:
        with pytest.raises(ValueError, match=what):
            nf.run_chunked(engine, inst, kw["clock"], kw["bid"], kw["ask"], 5, chunk_ticks=kw["chunk_ticks"])
        assert not engine.kernel.cache.orders_total_count()
    finally:
        engine.dispose()


def test_equal_timestamps_are_accepted() -> None:
    engine, inst, ts, bid, ask = tiny()
    ts[:] = BASE_MS
    try:
        assert nf.run_chunked(engine, inst, ts, bid, ask, 5, chunk_ticks=3) == 4
    finally:
        engine.dispose()


class StubEngine:
    """Records the calls ``run_chunked`` makes; ``run`` can raise or force a stop like the real engine does."""

    def __init__(self, on_run: Callable[[int], None] | None = None) -> None:
        self.calls: list[str] = []
        self.on_run = on_run
        self.runs = 0

    def add_data(self, ticks: list[Any]) -> None:
        self.calls.append(f"add_data({len(ticks)})")

    def run(self, streaming: bool = False) -> None:
        assert streaming
        self.runs += 1
        self.calls.append("run")
        if self.on_run is not None:
            self.on_run(self.runs)

    def clear_data(self) -> None:
        self.calls.append("clear_data")

    def end(self) -> None:
        self.calls.append("end")


def test_the_call_sequence_is_add_run_clear_per_chunk_then_one_end() -> None:
    _, inst, ts, bid, ask = tiny()
    stub = StubEngine()
    assert nf.run_chunked(stub, inst, ts, bid, ask, 5, chunk_ticks=4) == 3
    assert stub.calls == ["add_data(4)", "run", "clear_data", "add_data(4)", "run", "clear_data", "add_data(2)", "run", "clear_data", "end"]


def test_account_error_ends_the_run_like_a_non_streaming_run_does() -> None:
    from nautilus_trader.accounting.error import AccountBalanceNegative

    def boom(i: int) -> None:
        if i == 2:
            raise AccountBalanceNegative(Decimal("-1"), USD)

    _, inst, ts, bid, ask = tiny()
    stub = StubEngine(boom)
    assert nf.run_chunked(stub, inst, ts, bid, ask, 5, chunk_ticks=3) == 2
    assert stub.calls[-2:] == ["clear_data", "end"] and stub.calls.count("end") == 1


def test_a_forced_stop_has_already_ended_the_engine_so_end_is_not_called_again() -> None:
    from nautilus_trader.common.component import set_backtest_force_stop

    def stop(i: int) -> None:
        if i == 2:
            set_backtest_force_stop(True)

    _, inst, ts, bid, ask = tiny()
    stub = StubEngine(stop)
    try:
        assert nf.run_chunked(stub, inst, ts, bid, ask, 5, chunk_ticks=3) == 2
    finally:
        set_backtest_force_stop(False)
    assert "end" not in stub.calls and stub.runs == 2
