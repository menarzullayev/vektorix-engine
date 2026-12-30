"""Engine-neutral synthetic tick fixtures for cross-engine validation (Gate 2: NautilusTrader vs MT5).

Every fixture is tiny, deterministic and hand-checkable. Prices are integers in *points* (price x 10^digits),
so no float text is involved. The same fixture is fed to both engines:

* Nautilus: ``tests/integration/test_cross_engine_golden.py`` builds QuoteTicks from it.
* MT5:      ``export_csv`` writes ``time_msc,bid,ask`` rows for the MQL5 import script.

``expected`` holds values derived by hand from the stated rules, NOT from either engine. Where the two engines
may legitimately follow different conventions (stop fill on a price gap), both candidates are listed and the
test records which one an engine follows instead of asserting a single answer.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def ms(iso: str) -> int:
    return int(datetime.fromisoformat(iso).replace(tzinfo=UTC).timestamp() * 1000)


@dataclass(frozen=True)
class Tick:
    ts_ms: int
    bid: int  # points
    ask: int  # points


@dataclass(frozen=True)
class Order:
    """Scripted action: at tick index ``at`` (0-based, in delivery order) send a market order."""

    at: int
    side: str  # "BUY" | "SELL"
    lots: float
    sl: int | None = None  # absolute price in points
    tp: int | None = None


@dataclass(frozen=True)
class Fixture:
    id: str
    title: str
    digits: int
    ticks: tuple[Tick, ...]
    orders: tuple[Order, ...] = ()
    expected: dict[str, Any] = field(default_factory=dict)
    contract_size: int = 100_000
    lot_step: float = 0.01

    @property
    def point(self) -> float:
        return 10.0**-self.digits

    def tick_digest(self) -> str:
        """SHA-256 of the canonical tick sequence; an engine must reproduce it from what it delivered."""
        return sequence_digest([(t.ts_ms, t.bid, t.ask) for t in self.ticks])


def sequence_digest(rows: list[tuple[int, int, int]]) -> str:
    text = "\n".join(f"{ts},{bid},{ask}" for ts, bid, ask in rows)
    return hashlib.sha256(text.encode("ascii")).hexdigest()


T0 = ms("2024-02-06T10:00:00")  # a Tuesday, no session boundary nearby


def _walk(start_ms: int, bids: list[int], spread: int = 10, step_ms: int = 250) -> tuple[Tick, ...]:
    return tuple(Tick(start_ms + i * step_ms, b, b + spread) for i, b in enumerate(bids))


def gt01_precision() -> list[Fixture]:
    fx = [110_000, 109_999, 110_001, 100_000, 99_999, 123_456, 110_000]  # trailing zeros, 5-digit boundary
    gold = [2_292_000, 2_291_999, 2_292_010, 2_000_000, 1_999_990]  # integer price 2292.000, 3 digits
    out = []
    for name, digits, bids, spread in (("fx5", 5, fx, 6), ("gold3", 3, gold, 125)):
        ticks = _walk(T0, bids, spread)
        out.append(Fixture(f"GT-01-{name}", f"Bid/Ask precision ({digits} digits)", digits, ticks,
                           expected={"count": len(ticks), "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])}))
    return out


def gt02_ties() -> Fixture:
    ticks: list[Tick] = []
    for group, size in enumerate((1, 2, 5, 50, 1)):
        ts = T0 + group * 1000  # second-resolution stamps, like the 2016 files
        ticks.extend(Tick(ts, 110_500 - k - group * 100, 110_510 - k - group * 100) for k in range(size))  # descending inside a tie
    return Fixture("GT-02", "1-50 ticks sharing one timestamp keep source order", 5, tuple(ticks),
                   expected={"count": 59, "max_ties": 50, "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])})


def gt03_duplicates() -> Fixture:
    a = Tick(T0, 110_000, 110_010)
    ticks = (a, a, a, Tick(T0 + 500, 110_000, 110_010), Tick(T0 + 500, 110_000, 110_010), Tick(T0 + 1000, 110_002, 110_012))
    return Fixture("GT-03", "Exact duplicate rows are delivered, not collapsed", 5, ticks,
                   expected={"count": 6, "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])})


def gt04_spread() -> Fixture:
    spreads = [2, 2, 50, 300, 50, 2, 0, 2]  # widening, a zero-spread tick, back to normal
    ticks = tuple(Tick(T0 + i * 250, 110_000, 110_000 + s) for i, s in enumerate(spreads))
    # BUY at the widest tick, SELL-to-close is not scripted: only the entry price is checked (must be that tick's ask).
    return Fixture("GT-04", "Spread changes; market BUY fills at the ask of its own tick", 5, ticks,
                   orders=(Order(at=3, side="BUY", lots=0.10),),
                   expected={"count": 8, "entry_price": 110_300, "spreads": spreads,
                             "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])})


def gt05_gap() -> Fixture:
    before = _walk(T0, [110_000, 110_005, 110_010])
    hole_ms = 3 * 3_600_000
    after = _walk(T0 + hole_ms, [109_700, 109_690, 109_705])  # reopens 300 points lower, through the SL
    ticks = before + after
    # BUY 0.10 at tick 1 (ask 110_015), SL 109_900: no tick ever trades at 109_900, the first tick after the hole has bid 109_700.
    return Fixture("GT-05", "3 h hole: no synthetic ticks; SL behind the hole fills on the first real tick", 5, ticks,
                   orders=(Order(at=1, side="BUY", lots=0.10, sl=109_900, tp=110_500),),
                   expected={"count": 6, "entry_price": 110_015, "exit_reason": "SL", "exit_ts_ms": after[0].ts_ms,
                             "exit_price_candidates": {"market_on_touch": 109_700, "at_stop_price": 109_900},
                             "ticks_inside_hole": 0, "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])})


def gt06_sl_tp() -> list[Fixture]:
    out = []
    # A: bid touches SL exactly -> both conventions agree
    ticks = _walk(T0, [110_000, 109_990, 109_960, 109_950, 109_940])
    out.append(Fixture("GT-06-A", "Long SL touched exactly on bid", 5, ticks,
                       orders=(Order(0, "BUY", 0.10, sl=109_950, tp=110_200),),
                       expected={"entry_price": 110_010, "exit_reason": "SL", "exit_index": 3, "exit_price": 109_950, "pnl_usd": -6.0}))
    # B: bid touches TP exactly
    ticks = _walk(T0, [110_000, 110_050, 110_100, 110_120])
    out.append(Fixture("GT-06-B", "Long TP touched exactly on bid", 5, ticks,
                       orders=(Order(0, "BUY", 0.10, sl=109_900, tp=110_100),),
                       expected={"entry_price": 110_010, "exit_reason": "TP", "exit_index": 2, "exit_price": 110_100, "pnl_usd": 9.0}))
    # C: short side — SL and TP are triggered by the ASK
    ticks = _walk(T0, [110_000, 110_020, 110_040, 110_050])  # asks 110_010, 110_030, 110_050, 110_060
    out.append(Fixture("GT-06-C", "Short SL triggered by ask, not bid", 5, ticks,
                       orders=(Order(0, "SELL", 0.10, sl=110_050, tp=109_800),),
                       expected={"entry_price": 110_000, "exit_reason": "SL", "exit_index": 2, "exit_price": 110_050, "pnl_usd": -5.0}))
    # D: same timestamp, first tick reaches TP, second reaches SL -> source order decides: TP
    ticks = (Tick(T0, 110_000, 110_010), Tick(T0 + 1000, 110_100, 110_110), Tick(T0 + 1000, 109_900, 109_910), Tick(T0 + 2000, 110_000, 110_010))
    out.append(Fixture("GT-06-D", "TP then SL inside one timestamp: tick order decides (TP)", 5, ticks,
                       orders=(Order(0, "BUY", 0.10, sl=109_900, tp=110_100),),
                       expected={"entry_price": 110_010, "exit_reason": "TP", "exit_index": 1, "exit_price": 110_100, "pnl_usd": 9.0}))
    # E: the mirror image -> SL
    ticks = (ticks[0], ticks[2], ticks[1], ticks[3])
    out.append(Fixture("GT-06-E", "SL then TP inside one timestamp: tick order decides (SL)", 5, ticks,
                       orders=(Order(0, "BUY", 0.10, sl=109_900, tp=110_100),),
                       expected={"entry_price": 110_010, "exit_reason": "SL", "exit_index": 1, "exit_price": 109_900, "pnl_usd": -11.0}))
    return out


def gt07_boundaries() -> Fixture:
    ticks = _walk(T0, [110_000, 110_010, 110_020, 110_030])
    return Fixture("GT-07", "Order on the very first tick; position still open on the last tick", 5, ticks,
                   orders=(Order(0, "BUY", 0.10),),
                   expected={"count": 4, "first": [T0, 110_000, 110_010], "last": [ticks[-1].ts_ms, 110_030, 110_040],
                             "entry_price": 110_010, "open_at_end": True, "unrealized_usd_at_last_bid": 2.0,
                             "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])})


def gt08_costs() -> Fixture:
    ticks = _walk(T0, [110_000, 110_050, 110_100, 110_120])
    # 1.00 lot BUY at ask 110_010, TP 110_100. Gross = 90 points x 1 USD = 90.00 USD.
    return Fixture("GT-08", "Commission and slippage on a 1-lot round trip", 5, ticks,
                   orders=(Order(0, "BUY", 1.00, sl=109_900, tp=110_100),),
                   expected={"entry_price": 110_010, "exit_price": 110_100, "gross_usd": 90.0, "slippage_points": 0,
                             "commission_rule": "engine-specific; must be configured to the same USD per round-turn lot and reported",
                             "net_usd_at_7_usd_per_round_lot": 83.0})


def gt09_utc_dst() -> Fixture:
    stamps = ["2024-03-08T21:59:59.999", "2024-03-10T22:00:00.000",  # weekend spanning the US DST change (Mar 10)
              "2024-03-11T00:59:59.999", "2024-03-11T01:00:00.000",
              "2024-03-29T20:59:59.999", "2024-03-31T21:00:00.000",  # weekend spanning the EU DST change (Mar 31)
              "2024-04-01T00:00:00.000", "2024-04-01T00:59:59.999", "2024-04-01T01:00:00.000"]
    ticks = tuple(Tick(ms(s), 108_000 + i, 108_006 + i) for i, s in enumerate(stamps))
    hours = sorted({t.ts_ms // 3_600_000 * 3_600_000 for t in ticks})
    return Fixture("GT-09", "Timestamps are UTC and unchanged across US/EU DST switches", 5, ticks,
                   expected={"count": 9, "ts_ms": [t.ts_ms for t in ticks], "utc_h1_bar_opens_ms": hours,
                             "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])})


def position_size(equity: float, risk_fraction: float, sl_points: int, usd_per_point_per_lot: float, lot_step: float, min_lot: float) -> float:
    """Lots = floor(risk / (SL distance x value per point) / step) x step; below the minimum lot -> 0 (no trade)."""
    raw = equity * risk_fraction / (sl_points * usd_per_point_per_lot)
    steps = int(raw / lot_step + 1e-9)
    lots = round(steps * lot_step, 8)
    return lots if lots >= min_lot else 0.0


def gt10_sizing() -> Fixture:
    cases = [
        {"equity": 10_000.0, "risk": 0.01, "sl_points": 200, "expect_lots": 0.50},   # 100 / 200
        {"equity": 10_000.0, "risk": 0.01, "sl_points": 270, "expect_lots": 0.37},   # 0.3703 -> floor
        {"equity": 10_000.0, "risk": 0.005, "sl_points": 333, "expect_lots": 0.15},  # 0.15015 -> floor
        {"equity": 500.0, "risk": 0.01, "sl_points": 600, "expect_lots": 0.0},       # 0.0083 < min lot -> no trade
    ]
    for c in cases:
        assert position_size(c["equity"], c["risk"], int(c["sl_points"]), 1.0, 0.01, 0.01) == c["expect_lots"], c
    ticks = _walk(T0, [110_000, 109_900, 109_810, 109_800])  # bid touches the SL exactly
    return Fixture("GT-10", "Risk-based position sizing with lot-step rounding", 5, ticks,
                   orders=(Order(0, "BUY", 0.50, sl=109_810),),  # case 1: SL 200 points below the 110_010 entry
                   expected={"cases": cases, "entry_price": 110_010, "exit_reason": "SL", "exit_price": 109_810,
                             "pnl_usd": -100.0, "pnl_over_equity": -0.01})


def gt11_bars() -> Fixture:
    rows = [("2024-02-06T10:00:00.000", 110_000), ("2024-02-06T10:00:30.000", 110_050), ("2024-02-06T10:00:59.999", 109_990),
            ("2024-02-06T10:01:00.000", 110_020),  # exactly on the boundary: opens the 10:01 bar
            ("2024-02-06T10:01:10.000", 110_030),
            ("2024-02-06T10:04:00.001", 110_100),  # 10:02 and 10:03 have no ticks: no bars
            ("2024-02-06T10:04:59.000", 110_090), ("2024-02-06T10:05:00.000", 110_095),
            ("2024-02-06T10:06:30.000", 110_097)]  # last interval is incomplete
    ticks = tuple(Tick(ms(s), b, b + 10) for s, b in rows)
    m = ms("2024-02-06T10:00:00")
    # hand-derived M1 bid bars: [open_ms, open, high, low, close, tick count]
    bars = [[m, 110_000, 110_050, 109_990, 109_990, 3],
            [m + 60_000, 110_020, 110_030, 110_020, 110_030, 2],
            [m + 240_000, 110_100, 110_100, 110_090, 110_090, 2],
            [m + 300_000, 110_095, 110_095, 110_095, 110_095, 1],
            [m + 360_000, 110_097, 110_097, 110_097, 110_097, 1]]
    return Fixture("GT-11", "M1 bars from ticks: boundary tick opens the new bar, empty minutes give no bar", 5, ticks,
                   expected={"count": 9, "m1_bid_bars": bars, "closed_m1_bid_bars": bars[:-1], "empty_minutes": 2,
                             "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])})


_GT12 = [  # (UTC stamp, hand-derived NY-close server stamp): New York wall clock + 7 h
    ("2024-03-08T21:59:59.999", "2024-03-08T23:59:59.999"),  # Fri 16:59:59.999 EST: last tick of the Friday day
    ("2024-03-10T21:00:00.000", "2024-03-11T00:00:00.000"),  # Sun 17:00 EDT (US DST began that morning): Monday opens
    ("2024-03-11T20:59:59.999", "2024-03-11T23:59:59.999"),
    ("2024-03-11T21:00:00.000", "2024-03-12T00:00:00.000"),  # Mon 17:00 EDT: Tuesday opens
    ("2024-03-12T00:59:59.999", "2024-03-12T03:59:59.999"),
    ("2024-03-12T01:00:00.000", "2024-03-12T04:00:00.000"),  # Mon 21:00 EDT: second H4 bar of Tuesday
    ("2024-11-01T20:59:59.999", "2024-11-01T23:59:59.999"),  # Fri 16:59:59.999 EDT
    ("2024-11-03T22:00:00.000", "2024-11-04T00:00:00.000"),  # Sun 17:00 EST (US DST ended that morning): Monday opens
]


def _gt12_bars(frame: str) -> list[list[int]]:
    b = 108_000  # bid of tick i is b + i
    if frame == "D1":
        rows = [("2024-03-08T00:00:00", b, b, b, b, 1), ("2024-03-11T00:00:00", b + 1, b + 2, b + 1, b + 2, 2),
                ("2024-03-12T00:00:00", b + 3, b + 5, b + 3, b + 5, 3), ("2024-11-01T00:00:00", b + 6, b + 6, b + 6, b + 6, 1),
                ("2024-11-04T00:00:00", b + 7, b + 7, b + 7, b + 7, 1)]
    else:
        rows = [("2024-03-08T20:00:00", b, b, b, b, 1), ("2024-03-11T00:00:00", b + 1, b + 1, b + 1, b + 1, 1),
                ("2024-03-11T20:00:00", b + 2, b + 2, b + 2, b + 2, 1), ("2024-03-12T00:00:00", b + 3, b + 4, b + 3, b + 4, 2),
                ("2024-03-12T04:00:00", b + 5, b + 5, b + 5, b + 5, 1), ("2024-11-01T20:00:00", b + 6, b + 6, b + 6, b + 6, 1),
                ("2024-11-04T00:00:00", b + 7, b + 7, b + 7, b + 7, 1)]
    return [[ms(t), o, h, lo, c, n] for t, o, h, lo, c, n in rows]


def gt12_ny_close() -> list[Fixture]:
    """D1/H4 bars that close at 17:00 New York across both US DST switches (strategy specifications SS-02).

    ``GT-12`` holds the UTC ticks and the hand-derived server stamps; ``GT-12-server`` holds the same ticks already on
    the NY-close server clock, which is what an engine with native calendar bars (MT5) is fed.
    """
    utc = tuple(Tick(ms(u), 108_000 + i, 108_006 + i) for i, (u, _) in enumerate(_GT12))
    server = tuple(Tick(ms(v), 108_000 + i, 108_006 + i) for i, (_, v) in enumerate(_GT12))
    bars = {"d1_bid_bars": _gt12_bars("D1"), "h4_bid_bars": _gt12_bars("H4")}
    return [Fixture("GT-12", "UTC ticks -> NY-close server time across US DST switches", 5, utc,
                    expected={"count": 8, "server_ts_ms": [t.ts_ms for t in server], **bars,
                              "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in utc])}),
            Fixture("GT-12-server", "Native D1/H4 bars on the NY-close server clock", 5, server,
                    expected={"count": 8, **bars, "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in server])})]


def gt13_tp_gap() -> Fixture:
    ticks = _walk(T0, [110_000, 110_050, 110_130, 110_120])  # bid jumps from 110_050 over the TP at 110_100 to 110_130
    # Found on real data (XAUUSD 2016-01): MT5 fills a take-profit at the triggering tick's price when the market jumps
    # over it, Nautilus fills the limit order at its own price. Both are legitimate; the difference is recorded.
    return Fixture("GT-13", "Long TP jumped over: filled at the limit price or at the better tick price", 5, ticks,
                   orders=(Order(0, "BUY", 0.10, sl=109_900, tp=110_100),),
                   expected={"count": 4, "entry_price": 110_010, "exit_reason": "TP", "exit_index": 2,
                             "exit_price_candidates": {"at_limit_price": 110_100, "market_on_touch": 110_130},
                             "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])})


def gt13_tp_gap_sides() -> list[Fixture]:
    """Take-profit jumped over, both sides, each with a tick where only the WRONG price crosses the level first."""
    out = []
    # long: tick 1 has ask 110_105 >= TP but bid 110_095 < TP -> no fill (a long TP is triggered by the bid)
    ticks = _walk(T0, [110_000, 110_095, 110_130, 110_120])
    out.append(Fixture("GT-13-L", "Long TP jumped over; the ask crossing the level first does not trigger it", 5, ticks,
                       orders=(Order(0, "BUY", 0.10, sl=109_900, tp=110_100),),
                       expected={"count": 4, "entry_price": 110_010, "exit_reason": "TP", "exit_index": 2,
                                 "exit_price_candidates": {"at_limit_price": 110_100, "market_on_touch": 110_130},
                                 "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])}))
    # short: tick 1 has bid 109_895 <= TP but ask 109_905 > TP -> no fill (a short TP is triggered by the ask)
    ticks = _walk(T0, [110_000, 109_895, 109_860, 109_870])
    out.append(Fixture("GT-13-S", "Short TP jumped over; the bid crossing the level first does not trigger it", 5, ticks,
                       orders=(Order(0, "SELL", 0.10, sl=110_100, tp=109_900),),
                       expected={"count": 4, "entry_price": 110_000, "exit_reason": "TP", "exit_index": 2,
                                 "exit_price_candidates": {"at_limit_price": 109_900, "market_on_touch": 109_870},
                                 "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in ticks])}))
    return out


def gt14_end_guard() -> Fixture:
    """Ticks after the intended end of the test must not reach the result.

    MT5's tester does not deliver ticks stamped 23:59:59 on the day before ToDate, so the range is run one day longer
    and the EA stops at ``end_ms``. The day-2 ticks here would hit the stop-loss; with the guard the position is
    simply still open at the end, exactly as when an engine is fed the in-range ticks only.
    """
    day1 = [("2024-02-06T23:59:58.000", 110_000), ("2024-02-06T23:59:58.500", 110_010),
            ("2024-02-06T23:59:59.000", 110_020), ("2024-02-06T23:59:59.000", 110_030)]  # the last second, two ticks
    day2 = [("2024-02-07T00:00:00.000", 109_800), ("2024-02-07T00:00:01.000", 109_790)]  # outside the test
    ticks = tuple(Tick(ms(t), b, b + 10) for t, b in day1 + day2)
    inside = ticks[:4]
    return Fixture("GT-14", "End guard: ticks after the test end are ignored", 5, ticks,
                   orders=(Order(0, "BUY", 0.10, sl=109_900),),
                   expected={"count": 4, "all_count": 6, "end_ms": ms("2024-02-06T23:59:59.999"), "entry_price": 110_010,
                             "open_at_end": True, "digest": sequence_digest([(t.ts_ms, t.bid, t.ask) for t in inside])})


def all_fixtures() -> list[Fixture]:
    return [*gt01_precision(), gt02_ties(), gt03_duplicates(), gt04_spread(), gt05_gap(), *gt06_sl_tp(),
            gt07_boundaries(), gt08_costs(), gt09_utc_dst(), gt10_sizing(), gt11_bars(), *gt12_ny_close(), gt13_tp_gap(), *gt13_tp_gap_sides(), gt14_end_guard()]


def orders_spec(fixture: Fixture) -> str:
    """Scripted orders as one EA input string: ``at:SIDE:lots:sl:tp;...`` (prices in points, 0 = none)."""
    return ";".join(f"{o.at}:{o.side}:{o.lots:.2f}:{o.sl or 0}:{o.tp or 0}" for o in fixture.orders)


def export(out_dir: Path) -> list[Path]:
    """Write ``<id>.csv`` (time_msc,bid,ask as decimal prices) and ``<id>.json`` (orders + expected) per fixture."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for fx in all_fixtures():
        csv = out_dir / f"{fx.id}.csv"
        lines = [f"{t.ts_ms},{t.bid / 10**fx.digits:.{fx.digits}f},{t.ask / 10**fx.digits:.{fx.digits}f}" for t in fx.ticks]
        csv.write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")
        meta = {"id": fx.id, "title": fx.title, "digits": fx.digits, "contract_size": fx.contract_size, "lot_step": fx.lot_step,
                "tick_count": len(fx.ticks), "tick_digest": fx.tick_digest(), "ticks": [[t.ts_ms, t.bid, t.ask] for t in fx.ticks],
                "orders": [asdict(o) for o in fx.orders], "orders_spec": orders_spec(fx), "expected": fx.expected}
        (out_dir / f"{fx.id}.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        written.append(csv)
    return written
