"""Gate 2 golden tests, Nautilus side: run the engine-neutral fixtures and record what the engine does.

The same fixtures are exported for MT5 (``scripts/gate2_export_fixtures.py``). A test asserts only rules that are
written down in the fixture; where engines may follow different conventions the observed one is reported via
``observed_convention`` instead of being forced. Skipped without the ``nautilus`` extra.
"""

from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("nautilus_trader")

from vektorix.backtest import cross_engine_fixtures as cx
from vektorix.backtest.cross_engine_nautilus import Scripted as _Scripted
from vektorix.backtest.cross_engine_nautilus import run

FIXTURES = {f.id: f for f in cx.all_fixtures()}


def _exit(strategy: _Scripted) -> dict[str, Any]:
    exits = [f for f in strategy.fills if f["role"] in ("SL", "TP")]
    assert len(exits) == 1, strategy.fills
    return exits[0]


def _entry(strategy: _Scripted) -> dict[str, Any]:
    return next(f for f in strategy.fills if f["role"] == "ENTRY")


@pytest.mark.parametrize("fid", ["GT-05", "GT-06-A", "GT-06-B", "GT-06-C", "GT-06-D", "GT-06-E", "GT-08", "GT-10"])
def test_fill_index_matches_tick_timestamp(fid: str) -> None:
    fx = FIXTURES[fid]
    for fill in run(fx).fills:
        assert fx.ticks[fill["index"]].ts_ms == fill["ts_ms"], fill


def _pnl_usd(fx: cx.Fixture, order: cx.Order, entry: int, exit_: int) -> float:
    sign = 1 if order.side == "BUY" else -1
    return round(sign * (exit_ - entry) * fx.point * order.lots * fx.contract_size, 2)


@pytest.mark.parametrize("fid", ["GT-01-fx5", "GT-01-gold3", "GT-02", "GT-03", "GT-04", "GT-05", "GT-07", "GT-09", "GT-11", "GT-12", "GT-12-server", "GT-13", "GT-13-L", "GT-13-S", "GT-14"])
def test_delivery_is_exact_and_in_source_order(fid: str) -> None:
    fx = FIXTURES[fid]
    seen = run(fx).seen
    assert len(seen) == fx.expected["count"]
    assert cx.sequence_digest(seen) == fx.expected["digest"]  # every tick, every price, same order, nothing synthesised


def test_gt04_market_buy_fills_at_ask_of_its_own_tick() -> None:
    fx = FIXTURES["GT-04"]
    entry = _entry(run(fx))
    assert (entry["index"], entry["price"]) == (3, fx.expected["entry_price"])


def test_gt05_no_ticks_inside_hole_and_stop_fills_on_first_real_tick() -> None:
    fx = FIXTURES["GT-05"]
    s = run(fx)
    hole = (fx.ticks[2].ts_ms, fx.ticks[3].ts_ms)
    assert sum(1 for ts, _, _ in s.seen if hole[0] < ts < hole[1]) == fx.expected["ticks_inside_hole"]
    out = _exit(s)
    assert out["role"] == "SL" and out["ts_ms"] == fx.expected["exit_ts_ms"]
    assert out["price"] in fx.expected["exit_price_candidates"].values()


def observed_convention() -> str:
    """Which stop-fill convention Nautilus follows on a price gap (reported in CROSS_ENGINE_TEST_PLAN.md)."""
    fx = FIXTURES["GT-05"]
    price = _exit(run(fx))["price"]
    return str(next(name for name, value in fx.expected["exit_price_candidates"].items() if value == price))


def test_gt05_convention_is_one_of_the_documented_ones() -> None:
    assert observed_convention() in ("market_on_touch", "at_stop_price")


@pytest.mark.parametrize("fid", ["GT-06-A", "GT-06-B", "GT-06-C", "GT-06-D", "GT-06-E"])
def test_gt06_sl_tp(fid: str) -> None:
    fx = FIXTURES[fid]
    s = run(fx)
    entry, out = _entry(s), _exit(s)
    assert entry["price"] == fx.expected["entry_price"]
    assert (out["role"], out["index"], out["price"]) == (fx.expected["exit_reason"], fx.expected["exit_index"], fx.expected["exit_price"])
    assert _pnl_usd(fx, fx.orders[0], entry["price"], out["price"]) == fx.expected["pnl_usd"]


def test_gt13_take_profit_jumped_over_fills_at_the_limit_price() -> None:
    fx = FIXTURES["GT-13"]
    out = _exit(run(fx))
    assert (out["role"], out["index"]) == ("TP", fx.expected["exit_index"])
    assert out["price"] == fx.expected["exit_price_candidates"]["at_limit_price"]  # MT5 gives the better tick price instead


@pytest.mark.parametrize("fid", ["GT-13-L", "GT-13-S"])
def test_gt13_sides_fill_at_the_limit_price_on_the_right_tick(fid: str) -> None:
    fx = FIXTURES[fid]
    s = run(fx)
    entry, out = _entry(s), _exit(s)
    assert entry["price"] == fx.expected["entry_price"]
    assert (out["role"], out["index"], out["price"]) == ("TP", fx.expected["exit_index"], fx.expected["exit_price_candidates"]["at_limit_price"])


def test_gt14_ticks_after_the_end_never_reach_the_strategy() -> None:
    fx = FIXTURES["GT-14"]
    s = run(fx)
    assert len(s.seen) == fx.expected["count"] < len(fx.ticks) and s.seen[-1][0] <= fx.expected["end_ms"]
    assert [f["role"] for f in s.fills] == ["ENTRY"]  # the stop would only be hit by the out-of-range ticks


def test_gt07_first_tick_order_and_open_position_at_end() -> None:
    fx = FIXTURES["GT-07"]
    s = run(fx)
    assert list(s.seen[0]) == fx.expected["first"] and list(s.seen[-1]) == fx.expected["last"]
    assert [f["role"] for f in s.fills] == ["ENTRY"] and _entry(s)["index"] == 0  # engine does not force-close at the end
    assert _pnl_usd(fx, fx.orders[0], _entry(s)["price"], s.seen[-1][1]) == fx.expected["unrealized_usd_at_last_bid"]


def test_gt08_gross_pnl_and_commission_follow_the_configured_fee() -> None:
    fx = FIXTURES["GT-08"]
    s = run(fx)
    entry, out = _entry(s), _exit(s)
    assert (entry["price"], out["price"]) == (fx.expected["entry_price"], fx.expected["exit_price"])
    assert _pnl_usd(fx, fx.orders[0], entry["price"], out["price"]) == fx.expected["gross_usd"]
    # Nautilus charges taker_fee x notional per fill, in the quote currency (USD here)
    for fill in (entry, out):
        notional = fill["qty"] * fill["price"] * fx.point
        assert fill["commission"] == pytest.approx(notional * s.taker_fee, abs=0.01)


def test_gt09_timestamps_unchanged_across_dst() -> None:
    fx = FIXTURES["GT-09"]
    assert [ts for ts, _, _ in run(fx).seen] == fx.expected["ts_ms"]


def test_gt10_position_sizing_and_realised_risk() -> None:
    fx = FIXTURES["GT-10"]
    for case in fx.expected["cases"]:
        assert cx.position_size(case["equity"], case["risk"], case["sl_points"], 1.0, 0.01, 0.01) == case["expect_lots"]
    s = run(fx)
    entry, out = _entry(s), _exit(s)
    assert (entry["price"], out["role"], out["price"]) == (fx.expected["entry_price"], "SL", fx.expected["exit_price"])
    assert _pnl_usd(fx, fx.orders[0], entry["price"], out["price"]) == fx.expected["pnl_usd"]


def test_fixtures_export_roundtrip(tmp_path: Any) -> None:
    files = cx.export(tmp_path)
    assert len(files) == len(FIXTURES)
    for path in files:
        fx = FIXTURES[path.stem]
        rows = [line.split(",") for line in path.read_text(encoding="ascii").splitlines()]
        back = [(int(ts), round(float(bid) * 10**fx.digits), round(float(ask) * 10**fx.digits)) for ts, bid, ask in rows]
        assert cx.sequence_digest(back) == fx.tick_digest()
