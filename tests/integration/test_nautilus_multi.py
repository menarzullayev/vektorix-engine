"""``nautilus_multi.run_many``: several real strategies in ONE engine run write the logs they write when they run alone.

Not a profitability test: nothing here computes or prints a performance figure, only whether two logs are equal. Logs are
compared through the ``repr`` of every row, so NaN and float bits count (a tolerance would hide a different order of
operations).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest

pytest.importorskip("nautilus_trader")

from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.enums import AccountType, OmsType, OrderSide
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.trading.strategy import Strategy, StrategyConfig

from tests.unit import test_breakout_reference as tb
from tests.unit.test_nr_reference import CLOSE, CLOSE20, HARD, HARD20, SPEC
from tests.unit.test_nr_reference import H1 as NR_H1
from tests.unit.test_nr_reference import walk as nr_walk
from tests.unit.test_troika_reference import D1_TP1, D1_TP3, H1_TP1
from tests.unit.test_troika_reference import SHIFT as TROIKA_SHIFT
from vektorix.backtest import breakout_nautilus as bn
from vektorix.backtest import costs as cm
from vektorix.backtest import nautilus_feed as nf
from vektorix.backtest import nautilus_multi as nm
from vektorix.backtest import nr_nautilus as nn
from vektorix.backtest import nr_reference as nr
from vektorix.backtest import troika_nautilus as tz
from vektorix.backtest import troika_reference as trr
from vektorix.backtest import turtle_nautilus as tn
from vektorix.backtest import turtle_reference as tr

H1 = 3_600_000
M15 = 900_000
H4 = 4 * H1
D1 = 24 * H1
MODULE_DIR = Path(nm.__file__).parent
Ticks = tuple[np.ndarray, np.ndarray, np.ndarray]


def key(log: Any) -> tuple[str, str, str]:
    return repr(log.events), repr(log.bars), repr(log.costs)


def entries(log: Any) -> int:
    return sum(1 for e in log.events if e[2] == "ENTRY")


def solo(job: nm.Job, bar_ts: np.ndarray, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray) -> Any:
    """What the job's own module returns for the same arguments (the reference of every comparison in this file)."""
    kw: dict[str, Any] = {"trade_from": job.trade_from, "in_gap": job.in_gap, "costs": job.costs, "blocked": job.blocked}
    log_clock = ts if job.ts_ms is None else job.ts_ms
    if job.strategy == "nr":
        return nn.run(bar_ts, log_clock, bid, ask, job.frame_ms, job.spec, job.variant, **kw)
    if job.strategy == "breakout":
        return bn.run(bar_ts, log_clock, bid, ask, job.frame_ms, job.spec, job.variant, **kw)
    if job.strategy == "turtle":
        return tn.run(bar_ts, log_clock, bid, ask, job.frame_ms, job.spec, **kw)
    return tz.run(bar_ts, log_clock, bid, ask, job.day_ts, job.variant, job.spec, **kw)


def assert_equal_to_solo(jobs: list[nm.Job], bar_ts: np.ndarray, ts: np.ndarray, bid: np.ndarray, ask: np.ndarray, logs: list[Any]) -> None:
    assert len(logs) == len(jobs)
    for i, (job, got) in enumerate(zip(jobs, logs, strict=True)):
        want = solo(job, bar_ts, ts, bid, ask)
        assert entries(want) > 0, f"job #{i} {job.strategy} does not trade: the comparison would prove nothing"
        assert key(got) == key(want), f"job #{i} {job.strategy} {job.variant}: multi log differs from the solo log"


# --- (a) the 8 NR variants -------------------------------------------------------------------------------------------------


def nr_jobs(spec: nr.Spec = SPEC, **kw: Any) -> list[nm.Job]:
    return [nm.Job("nr", spec, v, f, **kw) for f in (M15, NR_H1) for v in (HARD, CLOSE, HARD20, CLOSE20)]


@pytest.mark.parametrize("seed", [5, 21])
def test_eight_nr_variants_in_one_engine_equal_their_solo_logs(seed: int) -> None:
    ts, bid, ask = nr_walk(seed=seed)
    jobs = nr_jobs()
    logs = nm.run_many(jobs, ts, ts, bid, ask)
    assert_equal_to_solo(jobs, ts, ts, bid, ask, logs)
    assert len({key(lg) for lg in logs}) >= 4, "the variants must differ, otherwise one wrongly shared strategy could pass"


# --- (b) 6 Breakout variants -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("seed", [1, 11])
def test_six_breakout_variants_two_timeframes_three_targets_equal_their_solo_logs(seed: int) -> None:
    ts, bid, ask = tb.walk(bars=3000, seed=seed)
    jobs = [nm.Job("breakout", tb.SPEC, v, f) for f in (M15, H1) for v in (tb.V1, tb.V2, tb.V3)]
    logs = nm.run_many(jobs, ts, ts, bid, ask)
    assert_equal_to_solo(jobs, ts, ts, bid, ask, logs)
    assert len({key(lg) for lg in logs}) == 6


# --- (c) clocks --------------------------------------------------------------------------------------------------------------


def test_turtle_h4_and_h1_share_the_tick_stream_and_equal_their_solo_logs() -> None:
    ts, bid, ask = tb.walk(bars=3000, seed=1)
    jobs = [nm.Job("turtle", tr.Spec(digits=5, contract_size=100_000.0), None, f) for f in (H1, H4)]
    assert_equal_to_solo(jobs, ts, ts, bid, ask, nm.run_many(jobs, ts, ts, bid, ask))


def test_a_job_that_needs_another_tick_clock_is_refused_with_a_clear_error() -> None:
    ts, bid, ask = tb.walk(bars=600, seed=1)
    d1_clock = ts + 7 * H1  # a Turtle D1 job stamps its ticks with the New-York-close clock: another set of timestamps
    spec = tr.Spec(digits=5, contract_size=100_000.0)
    jobs = [nm.Job("turtle", spec, None, H4, name="turtle-h4"), nm.Job("turtle", spec, None, D1, bar_ts=d1_clock, name="turtle-d1")]
    with pytest.raises(nm.ClockMismatch, match=r"turtle-d1.*differ from the shared tick stream.*separate run_many"):
        nm.run_many(jobs, ts, ts, bid, ask)
    # the same job is accepted when the stream itself carries its clock, and then it equals the solo run on that clock
    d1_job = nm.Job("turtle", spec, None, D1, bar_ts=d1_clock)
    assert nm.run_many([d1_job], d1_clock, ts, bid, ask)[0].bars == tn.run(d1_clock, ts, bid, ask, D1, spec).bars
    # equal clocks are not a mismatch, whether it is the same object or an equal copy
    same = [nm.Job("turtle", spec, None, H4, bar_ts=ts), nm.Job("turtle", spec, None, H1, bar_ts=ts.copy())]
    assert len(nm.run_many(same, ts, ts, bid, ask)) == 2


def test_turtle_d1_clock_alone_equals_its_solo_run() -> None:
    ts, bid, ask = tb.walk(bars=3000, seed=1)
    d1_clock = ts + 7 * H1
    spec = tr.Spec(digits=5, contract_size=100_000.0)
    job = nm.Job("turtle", spec, None, D1, bar_ts=d1_clock)
    got = nm.run_many([job], d1_clock, ts, bid, ask)[0]
    want = tn.run(d1_clock, ts, bid, ask, D1, spec)
    assert key(got) == key(want) and entries(want) > 0


# --- (d) a mixed set with different costs, gap functions, blocked arrays, warm-up --------------------------------------------


def flags(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.where(rng.random(n) < 0.30, rng.integers(1, 4, n), 0).astype(np.uint8)


def gap_every(mod: int) -> Callable[[int, int], bool]:
    return lambda _a, b: (b // H1) % mod == 0


def mixed_setup() -> tuple[Ticks, list[nm.Job]]:
    ts, bid, ask = tb.walk(bars=3000, seed=1)
    scn_a, scn_b = cm.scenario("SS06A", "SWAPCUR", "EURUSD"), cm.scenario("SS06B", "SWAP2X", "EURUSD")
    bid, ask = cm.stress_ticks(bid, ask, scn_a.spread_mult)  # the ticks are shared, so one stress for all
    roll = cm.rollovers(int(ts[0]), int(ts[-1]))
    n = len(ts)
    day = ts + TROIKA_SHIFT
    spec = SPEC
    jobs = [
        nm.Job("nr", spec, HARD, H1, costs=cm.Costs(scn_a, *roll), blocked=flags(n, 1), name="nr-hard-h1"),
        nm.Job("nr", spec, CLOSE20, M15, trade_from=n // 5, in_gap=gap_every(11), name="nr-close20-m15"),
        nm.Job("breakout", tb.SPEC, tb.V2, H1, costs=cm.Costs(scn_b, *roll), blocked=flags(n, 2), in_gap=gap_every(7), name="breakout-tp2-h1"),
        nm.Job("breakout", tb.SPEC, tb.V3, M15, blocked=flags(n, 3), name="breakout-tp3-m15"),
        nm.Job("troika", trr.Spec(digits=5, contract_size=100_000.0), D1_TP1, day_ts=day, costs=cm.Costs(scn_a, *roll), blocked=flags(n, 4),
               name="troika-d1-tp1"),
        nm.Job("troika", trr.Spec(digits=5, contract_size=100_000.0), H1_TP1, day_ts=day, in_gap=gap_every(13), trade_from=n // 4,
               name="troika-h1-tp1"),
        nm.Job("troika", trr.Spec(digits=5, contract_size=100_000.0), D1_TP3, day_ts=day, costs=cm.Costs(scn_b, *roll), name="troika-d1-tp3"),
        nm.Job("turtle", tr.Spec(digits=5, contract_size=100_000.0), None, H4, costs=cm.Costs(scn_b, *roll), blocked=flags(n, 5), name="turtle-h4"),
        nm.Job("turtle", tr.Spec(digits=5, contract_size=100_000.0), None, H1, in_gap=gap_every(9), name="turtle-h1"),
    ]
    return (ts, bid, ask), jobs


def test_mixed_strategies_with_their_own_costs_gaps_and_blocked_arrays_equal_their_solo_logs() -> None:
    (ts, bid, ask), jobs = mixed_setup()
    logs = nm.run_many(jobs, ts, ts, bid, ask)
    assert_equal_to_solo(jobs, ts, ts, bid, ask, logs)
    assert any(r[1] != 0 for lg, j in zip(logs, jobs, strict=True) if j.costs is not None for r in lg.costs), "costs must reach the ledgers"
    refused = sum(1 for lg in logs for e in lg.events if str(e[7]).startswith("SKIPPED_BLOCKED:P"))
    assert refused > 0, "the blocked arrays must refuse something"


def test_a_job_does_not_depend_on_the_others_in_the_engine() -> None:
    """The same job in a set of one, of three and of nine jobs, in two different orders, writes the same log."""
    (ts, bid, ask), jobs = mixed_setup()
    full = nm.run_many(jobs, ts, ts, bid, ask)
    for i in (0, 4, 7):
        assert key(nm.run_many([jobs[i]], ts, ts, bid, ask)[0]) == key(full[i])
    reverse = nm.run_many(jobs[::-1], ts, ts, bid, ask)[::-1]
    assert [key(a) for a in reverse] == [key(b) for b in full]


# --- (e) chunked feeding in the multi run ------------------------------------------------------------------------------------


@pytest.mark.parametrize("chunk", [997, 10_000])
def test_small_chunks_in_the_multi_run_change_nothing(chunk: int) -> None:
    (ts, bid, ask), jobs = mixed_setup()
    whole = nm.run_many(jobs, ts, ts, bid, ask)
    chunked = nm.run_many(jobs, ts, ts, bid, ask, chunk_ticks=chunk)
    assert [key(a) for a in chunked] == [key(b) for b in whole]
    assert_equal_to_solo(jobs, ts, ts, bid, ask, chunked)


# --- (f) failures ------------------------------------------------------------------------------------------------------------


def test_a_failing_job_makes_run_many_raise_naming_that_job(monkeypatch: pytest.MonkeyPatch) -> None:
    ts, bid, ask = nr_walk(seed=5)
    jobs = [nm.Job("nr", SPEC, HARD, NR_H1, name="fine-a"), nm.Job("nr", SPEC, CLOSE, NR_H1, name="broken"), nm.Job("nr", SPEC, HARD20, NR_H1, name="fine-b")]
    original = nn.NrStrategy._close_bar

    def explode(self: Any, k: int, bar: Any, pos: int) -> None:
        if self.id.value == "NR-001" and len(self._closes) == 100:  # job #1 only, 100 bars into the run
            raise RuntimeError("injected failure")
        original(self, k, bar, pos)

    monkeypatch.setattr(nn.NrStrategy, "_close_bar", explode)
    with pytest.raises(nm.JobFailed, match=r"job 'broken': RuntimeError: injected failure") as caught:
        nm.run_many(jobs, ts, ts, bid, ask)
    assert list(caught.value.failed) == ["broken"], "the others were not affected while the run went on"
    assert isinstance(caught.value.__cause__, RuntimeError)
    monkeypatch.undo()
    # nothing is left over: the same jobs run fine afterwards and equal their solo logs
    assert_equal_to_solo(jobs, ts, ts, bid, ask, nm.run_many(jobs, ts, ts, bid, ask))


def test_an_engine_rejection_of_one_job_is_reported_for_that_job(monkeypatch: pytest.MonkeyPatch) -> None:
    ts, bid, ask = tb.walk(bars=3000, seed=1)
    jobs = [nm.Job("breakout", tb.SPEC, tb.V1, H1, name="ok"), nm.Job("breakout", tb.SPEC, tb.V2, H1, name="rejected")]
    original = bn.BreakoutStrategy._filled

    def refuse(self: Any, event: Any) -> None:
        if self.id.value == "BREAKOUT-001":
            raise bn.EngineRejection("injected rejection")
        original(self, event)

    monkeypatch.setattr(bn.BreakoutStrategy, "_filled", refuse)
    with pytest.raises(nm.JobFailed) as caught:
        nm.run_many(jobs, ts, ts, bid, ask)
    assert list(caught.value.failed) == ["rejected"] and "EngineRejection" in str(caught.value) and "'rejected'" in str(caught.value)


def test_malformed_jobs_and_arrays_are_refused_before_any_engine_exists() -> None:
    ts, bid, ask = nr_walk(bars=60)
    ok = nm.Job("nr", SPEC, HARD, NR_H1, name="x")
    with pytest.raises(ValueError, match="no jobs"):
        nm.run_many([], ts, ts, bid, ask)
    with pytest.raises(ValueError, match="not unique"):
        nm.run_many([ok, ok], ts, ts, bid, ask)
    with pytest.raises(ValueError, match="unknown strategy"):
        nm.run_many([nm.Job("macd", SPEC, HARD, NR_H1)], ts, ts, bid, ask)
    with pytest.raises(ValueError, match="needs a variant"):
        nm.run_many([nm.Job("nr", SPEC, None, NR_H1)], ts, ts, bid, ask)
    with pytest.raises(ValueError, match="needs frame_ms"):
        nm.run_many([nm.Job("nr", SPEC, HARD)], ts, ts, bid, ask)
    with pytest.raises(ValueError, match="troika needs day_ts"):
        nm.run_many([nm.Job("troika", SPEC, D1_TP1)], ts, ts, bid, ask)
    with pytest.raises(ValueError, match="blocked has 3 ticks"):
        nm.run_many([nm.Job("nr", SPEC, HARD, NR_H1, blocked=np.zeros(3, dtype=np.uint8))], ts, ts, bid, ask)
    with pytest.raises(ValueError, match="bid has"):
        nm.run_many([ok], ts, ts, bid[:-1], ask)
    gold = nr.Spec(digits=3, contract_size=100.0)
    with pytest.raises(ValueError, match="3 price digits"):
        nm.run_many([ok, nm.Job("nr", gold, HARD, NR_H1, name="gold")], ts, ts, bid, ask)
    odd = nr.Spec(digits=5, contract_size=100_000.0, lot_step=0.001 / 3)  # a lot step that is not a whole number of units
    with pytest.raises(ValueError, match="whole number of units"):
        nm.run_many([ok, nm.Job("nr", odd, HARD, NR_H1, name="odd")], ts, ts, bid, ask)
    with pytest.raises(ValueError, match="isolation must be"):
        nm.run_many([ok], ts, ts, bid, ask, isolation="none")
    with pytest.raises(ValueError, match="at most"):
        nm.run_many([nm.Job("nr", SPEC, HARD, NR_H1, name=f"j{i}") for i in range(nm.MAX_JOBS + 1)], ts, ts, bid, ask)


# --- what a strategy may touch -----------------------------------------------------------------------------------------------

FORBIDDEN = (r"cancel_all_orders", r"close_all_positions", r"\.close_position\(", r"portfolio", r"self\.account",
             r"cache\.account", r"positions_open", r"cache\.positions?", r"cache\.orders\(", r"orders_closed",
             r"cache\.position\(")
# every place a strategy cancels or modifies an order, with the expression it passes. Each one is an order the strategy created
# itself (a field assigned in ``_filled`` / ``_try_entry``, or a loop variable over those fields); a new call site fails this
# test so that somebody looks at it.
OWN_ORDER_CALLS = {"turtle": {"self._stop_order"}, "breakout": {"order", "sibling"}, "nr": {"order"},
                   "troika": {"self._sibling", "self._stop_order", "order"}}


@pytest.mark.parametrize("module", ["turtle", "breakout", "nr", "troika"])
def test_no_strategy_touches_venue_wide_state(module: str) -> None:
    source = (MODULE_DIR / f"{module}_nautilus.py").read_text(encoding="utf-8")
    code = re.sub(r'"""[\s\S]*?"""', "", source)  # docstrings talk about these calls
    code = "\n".join(line.split("#")[0] for line in code.splitlines())
    for pattern in FORBIDDEN:
        assert not re.search(pattern, code), f"{module}_nautilus uses {pattern}"
    for m in re.finditer(r"orders_open\(([^)]*)\)", code):
        assert "strategy_id=self.id" in m.group(1), f"{module}_nautilus: instrument-wide cache.orders_open({m.group(1)})"
    sites = {m.group(2).strip() for m in re.finditer(r"self\.(cancel_order|modify_order)\(([^,)]*)", code)}
    assert sites == OWN_ORDER_CALLS[module], (module, sites)


class RestingLimit(Strategy):  # type: ignore[misc]
    """Another strategy in the engine: leaves a resting limit order open for the whole run."""

    def __init__(self, inst: Any) -> None:
        super().__init__(StrategyConfig(strategy_id="REST"))
        self.inst = inst
        self.sent = False

    def on_start(self) -> None:
        self.subscribe_quote_ticks(self.inst.id)

    def on_quote_tick(self, tick: Any) -> None:
        if not self.sent:
            self.sent = True
            self.submit_order(self.order_factory.limit(self.inst.id, OrderSide.BUY, Quantity.from_int(1000), Price(0.5, 5)))


def test_the_final_state_check_of_nr_looks_at_its_own_orders_only() -> None:
    ts, bid, ask = nr_walk(seed=5)
    engine = BacktestEngine(config=BacktestEngineConfig(logging=LoggingConfig(bypass_logging=True)))
    engine.add_venue(venue=nn.VENUE, oms_type=OmsType.HEDGING, account_type=AccountType.MARGIN, base_currency=USD,
                     starting_balances=[Money(nn.ACCOUNT_USD, USD)])
    inst = nn.make_instrument(SPEC)
    engine.add_instrument(inst)
    mine = nn.make_strategy(inst, ts, NR_H1, SPEC, HARD)
    engine.add_strategy(mine)
    engine.add_strategy(RestingLimit(inst))
    try:
        nf.run_chunked(engine, inst, ts, bid, ask, SPEC.digits)
        foreign = [str(o.client_order_id) for o in engine.cache.orders_open()]
        assert foreign, "another strategy's order is open at the end: the old instrument-wide check would have failed the run"
        mine.check_final_state(engine)
        assert mine.error is None and entries(mine.result) > 0
    finally:
        engine.dispose()


# --- the shared account and the ids ----------------------------------------------------------------------------------------


def test_the_shared_account_does_not_bind_even_when_it_is_far_too_small() -> None:
    """8 strategies hold positions at once on a 1 USD account (it goes deeply negative): the logs do not change."""
    ts, bid, ask = nr_walk(seed=5)
    jobs = nr_jobs()
    big = nm.run_many(jobs, ts, ts, bid, ask)
    tiny = nm.run_many(jobs, ts, ts, bid, ask, account_usd=1)
    assert [key(a) for a in tiny] == [key(b) for b in big]
    assert all(entries(lg) > 0 for lg in big)


def test_strategy_ids_are_unique_per_job_and_the_solo_ids_are_unchanged() -> None:
    ts, bid, ask = nr_walk(bars=60)
    inst = nn.make_instrument(SPEC)
    # before registration the ids are what a solo run has always passed (the trader then numbers the tag: ``NR-000``)
    assert nn.make_strategy(inst, ts, NR_H1, SPEC, HARD).id.value == "NR-001-None"
    assert bn.make_strategy(inst, ts, bid, ask, H1, tb.SPEC, tb.V1).id.value == "BREAKOUT-001-None"
    assert tn.make_strategy(inst, ts, bid, ask, H1, tr.Spec(digits=5, contract_size=100_000.0)).id.value == "TURTLE-001-None"
    assert tz.make_strategy(inst, ts, bid, ask, ts, D1_TP1, trr.Spec(digits=5, contract_size=100_000.0)).id.value == "TROIKA-001-None"
    assert nn.make_strategy(inst, ts, NR_H1, SPEC, HARD, strategy_id="NR", order_id_tag="007").id.value == "NR-007"
    # run_many gives every job its own tag, also for two jobs of one module (the trader refuses a duplicate tag)
    ids = []
    original = nn.NrStrategy.on_start

    def record(self: Any) -> None:
        ids.append(self.id.value)
        original(self)

    nn.NrStrategy.on_start = record  # type: ignore[method-assign]
    try:
        nm.run_many([nm.Job("nr", SPEC, HARD, NR_H1), nm.Job("nr", SPEC, CLOSE, NR_H1)], ts, ts, bid, ask)
    finally:
        nn.NrStrategy.on_start = original  # type: ignore[method-assign]
    assert ids == ["NR-000", "NR-001"]


# --- why every job trades its own copy of the instrument ---------------------------------------------------------------------


def test_one_shared_instrument_is_not_identity_safe_two_limit_fills_on_one_tick_disturb_each_other() -> None:
    """Measured, Nautilus 1.231: when a resting LIMIT order fills at its own price while the market is beyond it, the matching engine
    moves its simulated bid (sell) / ask (buy) to that price for the REST of the same ``iterate`` (``determine_limit_price_and_volume``
    in ``backtest/engine.pyx``, "Marketable SELL would have filled at limit"; the market is restored when the iterate ends). Any
    other order of the same instrument that is matched afterwards sees the moved market: a sell limit above the moved bid is not
    filled on this tick (here: two ticks later), and a sell stop between the moved and the real bid would be triggered by a price
    that never occurred. Strategies on separate instruments have separate matching engines and cannot disturb each other."""
    (ts, bid, ask), jobs = mixed_setup()
    pair = [jobs[4], jobs[6]]  # two Troika D1 jobs; both take profit on tick 114414 at different limit prices (110081 and 110085)
    want = [solo(j, ts, ts, bid, ask) for j in pair]
    shared = nm.run_many(pair, ts, ts, bid, ask, isolation="shared")
    assert key(shared[0]) == key(want[0])
    assert key(shared[1]) != key(want[1])
    late = [(a[0], b[0]) for a, b in zip(shared[1].events, want[1].events, strict=True) if a != b]
    assert late == [(114416, 114414)], "the TP limit fill of the second job comes two ticks late"
    isolated = nm.run_many(pair, ts, ts, bid, ask)  # the default
    assert [key(lg) for lg in isolated] == [key(lg) for lg in want]
