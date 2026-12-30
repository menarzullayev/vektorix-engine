"""Gate 2 pieces that need neither MT5 nor Nautilus: reference bars, tick hand-over files, three-way comparison."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from vektorix.backtest import cross_engine_compare as cmp
from vektorix.backtest import cross_engine_fixtures as cx
from vektorix.backtest import mt5_ticks as mt
from vektorix.backtest.tick_bars import (
    H1_MS,
    M1_MS,
    TickBarBuilder,
    ticks_consistent_with_bars,
    time_bars,
)

FIXTURES = {f.id: f for f in cx.all_fixtures()}


def rows(fx: cx.Fixture) -> list[tuple[int, int, int]]:
    return [(t.ts_ms, t.bid, t.ask) for t in fx.ticks]


def arrays(fx: cx.Fixture) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    r = rows(fx)
    return (np.array([x[0] for x in r], dtype=np.int64), np.array([x[1] for x in r], dtype=np.int64), np.array([x[2] for x in r], dtype=np.int64))


# ---------------------------------------------------------------- reference bars

def test_gt11_reference_bars_match_the_hand_derived_ones() -> None:
    fx = FIXTURES["GT-11"]
    bars = time_bars(rows(fx), M1_MS)
    assert [[*b.ohlc(), b.ticks] for b in bars] == fx.expected["m1_bid_bars"]
    minutes = (bars[-1].open_ms - bars[0].open_ms) // M1_MS + 1
    assert minutes - len(bars) == fx.expected["empty_minutes"]  # empty minutes give no bar


def test_boundary_tick_opens_the_new_bar() -> None:
    bars = time_bars([(59_999, 10, 12), (60_000, 20, 22), (119_999, 30, 32)], M1_MS)
    assert [(b.open_ms, b.open, b.close, b.ticks) for b in bars] == [(0, 10, 10, 1), (60_000, 20, 30, 2)]


def test_ask_side_and_spread_fields() -> None:
    bar = time_bars([(0, 100, 103), (10, 101, 109), (20, 99, 100)], M1_MS, side="ask")[0]
    assert (bar.open, bar.high, bar.low, bar.close) == (103, 109, 100, 100)
    assert (bar.spread_first, bar.spread_min, bar.spread_max) == (3, 1, 8)


def test_gt09_h1_bar_opens_are_utc() -> None:
    fx = FIXTURES["GT-09"]
    assert [b.open_ms for b in time_bars(rows(fx), H1_MS)] == fx.expected["utc_h1_bar_opens_ms"]


def test_origin_shifts_the_grid() -> None:
    bars = time_bars([(0, 1, 2), (29_999, 2, 3), (30_000, 3, 4)], M1_MS, origin_ms=30_000)
    assert [b.open_ms for b in bars] == [-30_000, 30_000]


@pytest.mark.parametrize("bad", [{"side": "mid"}, {"frame_ms": 0}])
def test_invalid_arguments_are_rejected(bad: dict[str, Any]) -> None:
    args: dict[str, Any] = {"frame_ms": M1_MS, "side": "bid", **bad}
    with pytest.raises(ValueError):
        time_bars([(0, 1, 2)], args["frame_ms"], side=args["side"])
    with pytest.raises(ValueError):
        TickBarBuilder(args["frame_ms"], side=args["side"])


def test_backward_time_is_rejected() -> None:
    with pytest.raises(ValueError, match="non-decreasing"):
        time_bars([(1000, 1, 2), (999, 1, 2)], M1_MS)
    builder = TickBarBuilder(M1_MS)
    builder.update(1000, 1, 2)
    with pytest.raises(ValueError, match="non-decreasing"):
        builder.update(999, 1, 2)


def test_streaming_builder_equals_batch_on_random_ticks() -> None:
    rng = random.Random(7)
    ts, ticks = 1_700_000_000_000, []
    for _ in range(5000):
        ts += rng.choice([0, 0, 1, 250, 999, 1000, 59_000, 60_000, 200_000])  # ties, boundaries and empty minutes
        bid = 110_000 + rng.randint(-300, 300)
        ticks.append((ts, bid, bid + rng.randint(0, 40)))
    batch = time_bars(ticks, M1_MS)
    builder = TickBarBuilder(M1_MS)
    closed = [b for b in (builder.update(*t) for t in ticks) if b is not None]
    assert closed == batch[:-1] and builder.current == batch[-1]
    ts_a, bid_a, ask_a = (np.array(c, dtype=np.int64) for c in zip(*ticks, strict=True))
    assert mt.bars_np(ts_a, bid_a, ask_a) == batch


def test_builder_closes_a_bar_only_on_the_first_tick_of_a_later_interval() -> None:
    fx = FIXTURES["GT-11"]
    builder = TickBarBuilder(M1_MS)
    closed_at = [i for i, t in enumerate(rows(fx)) if builder.update(*t) is not None]
    assert closed_at == [3, 5, 7, 8]  # 10:01:00.000, 10:04:00.001, 10:05:00.000, 10:06:30


def test_tester_consistency_rule() -> None:
    fx = FIXTURES["GT-11"]
    bars = time_bars(rows(fx), M1_MS)
    assert ticks_consistent_with_bars(rows(fx), bars)
    shifted = [(ts + 1, bid, ask) if ts % M1_MS == 0 and i else (ts, bid, ask) for i, (ts, bid, ask) in enumerate(rows(fx))]
    assert ticks_consistent_with_bars(shifted, bars)  # a 1 ms move inside the same minute changes nothing
    late = [(ts - 1, bid, ask) if ts % M1_MS == 0 and i else (ts, bid, ask) for i, (ts, bid, ask) in enumerate(rows(fx))]
    assert not ticks_consistent_with_bars(late, bars)  # a boundary tick moved 1 ms earlier lands in the previous bar


# ---------------------------------------------------------------- .tk and M1 files

@pytest.mark.parametrize("fid", sorted(FIXTURES))
def test_tk_roundtrip_is_exact(fid: str, tmp_path: Path) -> None:
    fx = FIXTURES[fid]
    ts, bid, ask = arrays(fx)
    info = mt.write_tk(tmp_path / "x.tk", ts, bid, ask, fx.digits)
    assert info["bytes"] == len(fx.ticks) * mt.TK_RECORD_BYTES and info["ticks"] == len(fx.ticks)
    assert info["tick_digest"] == fx.tick_digest()
    back = mt.read_tk(tmp_path / "x.tk", fx.digits)
    assert cx.sequence_digest(list(zip(*(a.tolist() for a in back), strict=True))) == fx.tick_digest()


def test_tk_reports_max_ties(tmp_path: Path) -> None:
    fx = FIXTURES["GT-02"]
    assert mt.write_tk(tmp_path / "t.tk", *arrays(fx), fx.digits)["max_ticks_per_timestamp"] == 50
    fx = FIXTURES["GT-03"]
    assert mt.write_tk(tmp_path / "d.tk", *arrays(fx), fx.digits)["ticks"] == 6  # duplicates are not collapsed


def test_tk_binary_layout_is_little_endian_int64_double_double(tmp_path: Path) -> None:
    import struct

    mt.write_tk(tmp_path / "one.tk", np.array([1_707_213_600_000]), np.array([110_000]), np.array([110_006]), 5)
    assert struct.unpack("<qdd", (tmp_path / "one.tk").read_bytes()) == (1_707_213_600_000, 1.1, 1.10006)


def test_tk_refuses_backward_time_and_bad_input(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="backwards at row 2"):
        mt.write_tk(tmp_path / "b.tk", np.array([1, 5, 4]), np.array([1, 1, 1]), np.array([2, 2, 2]), 5)
    assert not (tmp_path / "b.tk").exists()  # nothing is written when the check fails
    with pytest.raises(ValueError, match="same length"):
        mt.write_tk(tmp_path / "l.tk", np.array([1, 2]), np.array([1]), np.array([2, 2]), 5)
    with pytest.raises(ValueError, match="no ticks"):
        mt.write_tk(tmp_path / "e.tk", np.array([], dtype=np.int64), np.array([], dtype=np.int64), np.array([], dtype=np.int64), 5)
    with pytest.raises(ValueError, match="non-positive"):
        mt.write_tk(tmp_path / "p.tk", np.array([1]), np.array([0]), np.array([2]), 5)


def test_read_tk_refuses_a_truncated_file(tmp_path: Path) -> None:
    (tmp_path / "bad.tk").write_bytes(b"\0" * 25)
    with pytest.raises(ValueError, match="not a multiple"):
        mt.read_tk(tmp_path / "bad.tk", 5)


def test_m1_csv_is_built_from_the_same_ticks(tmp_path: Path) -> None:
    fx = FIXTURES["GT-11"]
    bars = mt.bars_np(*arrays(fx))
    info = mt.write_m1_csv(tmp_path / "x.m1.csv", bars, fx.digits)
    lines = (tmp_path / "x.m1.csv").read_text(encoding="ascii").splitlines()
    assert info["bars"] == len(lines) == 5
    assert lines[0] == f"{fx.ticks[0].ts_ms // 1000},1.10000,1.10050,1.09990,1.09990,3,10,10,10"
    assert ticks_consistent_with_bars(rows(fx), bars)


def test_parquet_to_tk(tmp_path: Path) -> None:
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    fx = FIXTURES["GT-02"]
    ts, bid, ask = arrays(fx)

    def table(seq: list[int]) -> Any:
        t = pa.table({"ts": pa.array(ts, type=pa.timestamp("ms", tz="UTC")), "bid_i": pa.array(bid, type=pa.int32()),
                      "ask_i": pa.array(ask, type=pa.int32()), "seq": pa.array(seq, type=pa.uint32())})
        return t.replace_schema_metadata({"vektorix.price_decimals": "5", "vektorix.ts_precision": "second", "vektorix.pipeline_version": "5"})

    pq.write_table(table(list(range(len(ts)))), tmp_path / "m.parquet")
    entry = mt.parquet_to_tk(tmp_path / "m.parquet", tmp_path / "out", "EX_TEST_2016-01")
    assert entry["tick_digest"] == fx.tick_digest() and entry["ts_precision"] == "second" and entry["m1"]["bars"] == 1
    assert (tmp_path / "out" / "EX_TEST_2016-01.tk").stat().st_size == 59 * 24
    seq = list(range(len(ts)))
    seq[3], seq[4] = seq[4], seq[3]
    pq.write_table(table(seq), tmp_path / "bad.parquet")
    with pytest.raises(ValueError, match="seq order"):
        mt.parquet_to_tk(tmp_path / "bad.parquet", tmp_path / "out", "bad")


# ---------------------------------------------------------------- three-way comparison

def nautilus_like(fx: cx.Fixture, exit_price: int | None = None) -> dict[str, Any]:
    """What an engine that follows the fixture exactly reports (first listed price where several are allowed)."""
    fills = [{"role": f["role"] or "TP", "ts_ms": f["ts_ms"] if f["ts_ms"] is not None else fx.ticks[-2].ts_ms,
              "price": f["prices"][0], "lots": f["lots"]} for f in cmp.expected_fills(fx)]
    if exit_price is not None:
        fills[-1]["price"] = exit_price
    return {"tick_count": len(fx.ticks), "tick_digest": fx.tick_digest(), "fills": fills}


def test_gt12_ny_close_server_time_matches_the_hand_derived_stamps() -> None:
    from vektorix.backtest.tick_bars import D1_MS, H4_MS, ny_close_server_ms

    fx, server = FIXTURES["GT-12"], FIXTURES["GT-12-server"]
    converted = [ny_close_server_ms(t.ts_ms) for t in fx.ticks]
    assert converted == fx.expected["server_ts_ms"] == [t.ts_ms for t in server.ticks]
    assert mt.ny_close_server_ms_np(np.array([t.ts_ms for t in fx.ticks])).tolist() == converted
    assert [[*b.ohlc(), b.ticks] for b in time_bars(rows(server), D1_MS)] == fx.expected["d1_bid_bars"]
    assert [[*b.ohlc(), b.ticks] for b in time_bars(rows(server), H4_MS)] == fx.expected["h4_bid_bars"]
    # on the plain UTC grid the same ticks give different daily bars: the Sunday 21:00 UTC tick becomes a Sunday bar
    assert len(time_bars(rows(fx), D1_MS)) != len(fx.expected["d1_bid_bars"])


def test_ny_close_clock_is_utc_plus_2_in_winter_and_plus_3_in_summer() -> None:
    from vektorix.backtest.tick_bars import ny_close_server_ms

    winter, summer = cx.ms("2024-01-15T12:00:00.250"), cx.ms("2024-07-15T12:00:00.250")
    assert ny_close_server_ms(winter) - winter == 2 * H1_MS and ny_close_server_ms(summer) - summer == 3 * H1_MS


def test_tick_inside_the_repeated_autumn_hour_is_rejected_not_guessed() -> None:
    from vektorix.backtest.tick_bars import ny_close_server_ms

    before, after = cx.ms("2024-11-03T05:30:00"), cx.ms("2024-11-03T06:15:00")  # 01:30 EDT, then 01:15 EST
    stamps = [ny_close_server_ms(before), ny_close_server_ms(after)]
    assert stamps[1] < stamps[0]
    with pytest.raises(ValueError, match="non-decreasing"):
        time_bars([(stamps[0], 1, 2), (stamps[1], 1, 2)], M1_MS)


def write_mt5(out: Path, fx: cx.Fixture, engine: dict[str, Any], ticks: list[tuple[int, int, int]] | None = None) -> None:
    scale = 10**fx.digits
    text = "".join(f"{ts},{b / scale:.{fx.digits}f},{a / scale:.{fx.digits}f}\n" for ts, b, a in (ticks if ticks is not None else rows(fx)))
    (out / f"{fx.id}.readback.csv").write_text(text, encoding="ascii")
    end_ms = fx.expected.get("end_ms")
    delivered = "".join(line + "\n" for line in text.splitlines() if end_ms is None or ticks is not None or int(line.split(",")[0]) <= end_ms)
    (out / f"{fx.id}.ticks.csv").write_text(delivered, encoding="ascii")
    lines = []
    for f in engine["fills"]:
        entry, reason = ("IN", "EXPERT") if f["role"] == "ENTRY" else ("OUT", f["role"])
        lines.append(f"0,{f['ts_ms']},{entry},{reason},{f['price'] / scale:.{fx.digits}f},{f['lots']:.2f},0.00,0.00\n")
    (out / f"{fx.id}.fills.csv").write_text("".join(lines), encoding="ascii")
    for key, suffix in (("m1_bid_bars", "bars"), ("h4_bid_bars", "bars_H4"), ("d1_bid_bars", "bars_D1")):
        if key in fx.expected:
            (out / f"{fx.id}.{suffix}.csv").write_text("".join(
                f"{b[0] // 1000},{b[1] / scale:.5f},{b[2] / scale:.5f},{b[3] / scale:.5f},{b[4] / scale:.5f},{b[5]}\n" for b in fx.expected[key]), encoding="ascii")


def run_all(out: Path) -> tuple[list[cmp.Check], dict[str, Any]]:
    checks: list[cmp.Check] = []
    for fx in FIXTURES.values():
        checks += cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(out, fx))
    return checks, cmp.summarise(checks)


def test_identical_engines_pass(tmp_path: Path) -> None:
    for fx in FIXTURES.values():
        write_mt5(tmp_path, fx, nautilus_like(fx))
    checks, summary = run_all(tmp_path)
    assert summary["gate"] == "PASS" and summary["counts"]["MATCH"] == len(checks) > 40
    assert "PASS" in cmp.to_markdown(checks, summary)


def test_no_mt5_output_is_blocked_not_passed(tmp_path: Path) -> None:
    checks, summary = run_all(tmp_path)
    assert summary["gate"] == "BLOCKED" and summary["counts"]["MISSING"] == len(checks)


def test_partial_mt5_output_fails(tmp_path: Path) -> None:
    fx = FIXTURES["GT-04"]
    write_mt5(tmp_path, fx, nautilus_like(fx))
    assert run_all(tmp_path)[1]["gate"] == "FAIL"


def test_dropped_tick_is_a_data_difference(tmp_path: Path) -> None:
    fx = FIXTURES["GT-02"]
    write_mt5(tmp_path, fx, nautilus_like(fx), ticks=rows(fx)[:10] + rows(fx)[11:])
    checks = cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))
    assert [c.verdict for c in checks] == ["DATA", "DATA"] and "subsequence" in checks[0].note


def test_synthetic_tick_is_a_data_difference(tmp_path: Path) -> None:
    fx = FIXTURES["GT-05"]
    extra = [*rows(fx)[:3], (rows(fx)[2][0] + 1000, 110_000, 110_010), *rows(fx)[3:]]  # a generated tick inside the hole
    write_mt5(tmp_path, fx, nautilus_like(fx), ticks=extra)
    checks = cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))
    assert checks[0].verdict == "DATA" and "not in the source" in checks[0].note


def test_other_documented_stop_convention_is_convention_not_failure(tmp_path: Path) -> None:
    fx = FIXTURES["GT-05"]
    write_mt5(tmp_path, fx, nautilus_like(fx, exit_price=fx.expected["exit_price_candidates"]["at_stop_price"]))
    nautilus = nautilus_like(fx, exit_price=fx.expected["exit_price_candidates"]["market_on_touch"])
    checks = cmp.compare_fixture(fx, nautilus, cmp.load_mt5(tmp_path, fx))
    assert [c.verdict for c in checks if c.name.endswith("price")] == ["MATCH", "CONVENTION"]
    assert cmp.summarise(checks)["gate"] == "PASS"


@pytest.mark.parametrize(("field", "value"), [("price", 109_951), ("ts_ms", 1), ("role", "TP"), ("lots", 0.2)])
def test_any_other_fill_difference_is_unexplained(field: str, value: Any, tmp_path: Path) -> None:
    fx = FIXTURES["GT-06-A"]
    wrong = nautilus_like(fx)
    wrong["fills"][-1][field] = value
    write_mt5(tmp_path, fx, wrong)
    checks = cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))
    assert "UNEXPLAINED" in [c.verdict for c in checks] and cmp.summarise(checks)["gate"] == "FAIL"


def test_missing_exit_fill_is_unexplained(tmp_path: Path) -> None:
    fx = FIXTURES["GT-06-B"]
    short = nautilus_like(fx)
    short["fills"] = short["fills"][:1]
    write_mt5(tmp_path, fx, short)
    checks = cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))
    assert next(c for c in checks if c.name == "fill count").verdict == "UNEXPLAINED"


def test_different_bars_are_unexplained(tmp_path: Path) -> None:
    fx = FIXTURES["GT-11"]
    write_mt5(tmp_path, fx, nautilus_like(fx))
    path = tmp_path / "GT-11.bars.csv"
    lines = path.read_text(encoding="ascii").splitlines()
    path.write_text("\n".join(lines[:-1]) + "\n", encoding="ascii")
    check = cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))[-1]
    assert (check.name, check.verdict) == ("M1 bid bars", "UNEXPLAINED")


def test_orders_spec_for_the_ea_input() -> None:
    assert cx.orders_spec(FIXTURES["GT-05"]) == "1:BUY:0.10:109900:110500"
    assert cx.orders_spec(FIXTURES["GT-07"]) == "0:BUY:0.10:0:0"
    assert cx.orders_spec(FIXTURES["GT-02"]) == ""


def _with_end_close(fx: cx.Fixture, price: int, ts: int | None = None) -> dict[str, Any]:
    engine = nautilus_like(fx)
    engine["fills"] = [*engine["fills"], {"role": "EXIT", "ts_ms": fx.ticks[-1].ts_ms if ts is None else ts, "price": price, "lots": 0.1}]
    return engine


def test_end_of_test_close_at_the_last_bid_is_a_convention(tmp_path: Path) -> None:
    fx = FIXTURES["GT-07"]
    write_mt5(tmp_path, fx, _with_end_close(fx, fx.ticks[-1].bid))
    lines = (tmp_path / "GT-07.fills.csv").read_text(encoding="ascii").replace(",OUT,EXIT,", ",OUT,OTHER,")
    (tmp_path / "GT-07.fills.csv").write_text(lines, encoding="ascii")
    checks = cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))
    assert [c.verdict for c in checks if c.name == "open position at end of test"] == ["CONVENTION"]
    assert cmp.summarise(checks)["gate"] == "PASS"


@pytest.mark.parametrize("kind", ["wrong price", "wrong time"])
def test_any_other_extra_fill_stays_unexplained(kind: str, tmp_path: Path) -> None:
    fx = FIXTURES["GT-07"]
    engine = _with_end_close(fx, fx.ticks[-1].bid + 1) if kind == "wrong price" else _with_end_close(fx, fx.ticks[-1].bid, fx.ticks[-2].ts_ms)
    write_mt5(tmp_path, fx, engine)
    checks = cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))
    assert next(c for c in checks if c.name == "fill count").verdict == "UNEXPLAINED"
    assert cmp.summarise(checks)["gate"] == "FAIL"


def test_wrong_daily_bars_are_unexplained(tmp_path: Path) -> None:
    fx = FIXTURES["GT-12-server"]
    write_mt5(tmp_path, fx, nautilus_like(fx))
    path = tmp_path / "GT-12-server.bars_D1.csv"
    path.write_text(path.read_text(encoding="ascii").replace("1.08002", "1.08003", 1), encoding="ascii")
    verdicts = {c.name: c.verdict for c in cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))}
    assert verdicts["D1 bid bars"] == "UNEXPLAINED" and verdicts["H4 bid bars"] == "MATCH"


def test_ticks_after_the_end_in_the_ea_log_are_a_data_difference(tmp_path: Path) -> None:
    fx = FIXTURES["GT-14"]
    write_mt5(tmp_path, fx, nautilus_like(fx), ticks=rows(fx))  # the EA logged the out-of-range ticks too
    checks = cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))
    assert [c.verdict for c in checks[:2]] == ["MATCH", "DATA"]


def test_fill_after_the_end_is_unexplained(tmp_path: Path) -> None:
    fx = FIXTURES["GT-14"]
    engine = nautilus_like(fx)
    engine["fills"] = [*engine["fills"], {"role": "SL", "ts_ms": fx.ticks[4].ts_ms, "price": 109_800, "lots": 0.1}]
    write_mt5(tmp_path, fx, engine)
    checks = cmp.compare_fixture(fx, nautilus_like(fx), cmp.load_mt5(tmp_path, fx))
    assert next(c for c in checks if c.name == "fill count").verdict == "UNEXPLAINED"
