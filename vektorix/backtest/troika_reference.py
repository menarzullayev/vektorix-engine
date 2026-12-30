"""Engine-neutral reference for Troika (STRATEGY_SPECIFICATIONS section 2, four registered variants).

PARITY TOOL, NOT A BACKTEST. It replays ticks once and writes the decision log both engines (Nautilus, MT5) must
reproduce: every closed H1 bar with its ADR and signal, every order decision with its reason, every fill, every
break-even move. No performance figure is computed or returned; the private balance exists only because the
position size depends on it (SS-04). Costs (SS-50, ``costs.py``) live in that private ledger only: every execution is
BOOKED at ``costs.exec_price(raw, buy, spread_of_the_tick)``, a closed position adds swap and commission, and
everything else (logged prices, levels, sizing distance, margin) keeps the RAW prices. ``costs=None`` is ``costs.ZERO``.

Rules (decision numbers refer to the specification):
* H1 bars from BID ticks on the ``bar_ts`` clock (UTC grid), identified by open time, closed by the first tick of a
  later interval (SS-01, SS-02); D1 bars (ADR source) from BID ticks on the ``day_ts`` clock, i.e. the New York 17:00
  day (SS-02): the caller passes ``ny_close_server_ms_np(ts_ms)`` and a day is ``day_ts // 86_400_000``;
* colours: green = C > O, red = C < O, a doji is neither (SS-18). With ``t`` the bar that has just closed:
  BUY  = green(t) and green(t-1) and green(t-2) and not green(t-3); SELL = the same with red (3 candles, 4th candle
  must not repeat the colour: ``onlyFirstTroika``);
* ADR (SS-15), a plain mean in points, evaluated at the first tick of ``t+1`` after BOTH the D1 bar and the H1 bar
  that end at that tick are closed (D1 bars close first, so a day that ends exactly there is included):
    - method ``D1``: ADR = mean(H-L) over the last 8 COMPLETED D1 bars (the 8 most recent bars of the D1 series,
      D-1 .. D-8; the day that contains ``t+1`` is never used);
    - method ``H1``: ADR = mean(H-L) over the last 192 closed H1 bars (t .. t-191) times 24.
  Both are written as ``S / 8`` where ``S`` is an INTEGER sum of integer ranges (8 D1 ranges, or 192 H1 ranges
  with ``S * 24 / 192 == S / 8``), so the value is exact in a double and every implementation gets the same number;
* levels (SS-16, SS-10, SS-38): from the REAL fill (long ask, short bid), integer points, nearest tick = 1 point:
    ``step = round_half_up(ADR / 3)``, ``tp_distance = round_half_up(k * ADR)`` with ``k = 1`` (exit TP1) or ``3``
    (exit TP3); long: TP = fill + tp_distance, break-even level = fill + step, SL = min(L[t-2..t]) - buffer;
    short mirrored with max(H[t-2..t]) + buffer. ``buffer`` = ``round_half_up(spec.sl_buffer * 10**digits)``
    points (2 pip: 0.0002 for EURUSD/GBPUSD, 0.20 for XAUUSD);
* order of events inside one tick (SS-11, section 7.5 correction 1): D1 bar close, H1 bar close and evaluation of
  the signal -> protective block (break-even, then SL, then TP) -> entry. The protective block is not run on the
  tick that opens the position (it starts with the next tick);
* protective block, long (short mirrored with ask): if break-even is not yet done and ``bid >= fill + step``:
  SL := fill, ``MODIFY`` event (once per trade); then ``bid <= SL`` -> exit at the tick bid (reason ``SL``);
  else ``bid >= TP`` -> exit AT THE TP LEVEL (SS-38, reason ``TP``); a gap over the level still fills at the level;
* single signal (SS-42, fixed): the signal is formed only when no position is open at the moment bar ``t`` closes
  (step 1, i.e. BEFORE this tick's protective block); replacement by a reverse signal does not exist; no partial
  close (SS-19); no trailing stop, no time exit (section 7.5 correction 6);
* the entry is attempted at the first tick of ``t+1`` only; if it is not executed the signal is dropped (SS-35);
* size = 1% of the realised private balance over ``|fill - SL|``, floored to the lot step (SS-04, SS-05);
* warm-up (SS-07, section 7.5 correction 4): a signal needs ADR available AND ``warm_h1`` closed H1 bars, where
  ``warm_h1 = 4`` for method D1 (8 completed D1 bars + the 4 bars of the pattern) and ``196 = 192 + 4`` for method
  H1. Incomplete warm-up silences the signal in ``Log.bars`` and writes no event;
* an open position is closed on the last tick (SS-33).

Skip reasons (event kind ``SKIP``), checked in this order at the entry tick:
``WARMUP_DATA`` (tick index < ``trade_from``), ``LAST_TICK``, ``SKIPPED_BLOCKED:gap`` (``in_gap`` TRUE for the
tick pair that ends at the entry tick, SS-35), ``SKIPPED_BLOCKED:P1`` .. ``:P3`` (data policy, section 7.6: the
per-tick array ``blocked`` is non-zero on the entry tick; it concerns only the new entry, so break-even, SL, TP and
the end-of-test close are never affected; the refused signal is dropped, SS-35; the decision does not depend on the
variant), ``SKIPPED_CONTIGUITY`` (NEW, SS-17 / section 7.5 correction 5: a
blocking gap lies inside bars t-3 .. t: inside bar t-3, or before/inside bars t-2, t-1, t; a gap before bar t-3
does not count), ``SKIPPED_BEYOND_LEVEL`` (SS-34: ``|fill - SL|`` <= 0, or the TP distance or the break-even
step rounds to <= 0; SS-49: the stop is already reached on the entry tick, long ``bid <= SL``, short ``ask >= SL``,
because the exit side of the quote is what triggers a stop order), ``SKIPPED_SIZE`` (below the minimum lot), ``SKIPPED_MARGIN`` (SS-37). There are no
``PENDING`` / ``CANCEL`` events: Troika has no virtual orders.

Arithmetic contract (so that three implementations can agree exactly): prices are integers in points; ADR is the
float ``S / 8``; ``round_half_up(x) = floor(x + 0.5)``; lots are counted in whole lot steps as
``floor(risk * balance / (distance_points * value_of_one_point_per_step) + 1e-9)``. There is no recursive
indicator, so the order of floating-point operations is: integer sum, one exact division by 8 (ADR), then
``adr * k`` (exact, k integer) or ``adr / 3.0`` (one rounded division) followed by ``floor(x + 0.5)``.

``Log.bars`` tuple: ``(open_ms, O, H, L, C, adr, pattern, signal)``: ``adr`` = the variant's ADR in points as
known when this bar closed (NaN while fewer than 8 D1 bars / 192 H1 bars exist); ``pattern`` = "", "L" or "S"
(colours only, needs 4 closed bars); ``signal`` = ``pattern`` when warm-up is complete and no position is open,
else "". Every non-empty ``signal`` produces exactly one ``ENTRY`` or ``SKIP`` event at the tick that closed the
bar.

``Log.events`` tuple: ``(tick index, ts_ms, kind, side, price, stop, steps, reason, tp)`` with kind in ENTRY, EXIT,
SKIP, MODIFY. ``price``: the fill (ENTRY), the exit price (EXIT; the TP level for ``TP``), the would-be fill (SKIP),
the triggering bid/ask (MODIFY). ``stop``: the initial SL (ENTRY), the SL in force (EXIT, MODIFY: the new SL),
the candidate SL for SKIP when it was computed (BEYOND_LEVEL, SIZE, MARGIN) else 0. ``tp``: the take-profit level
of the trade (0 when not computed). Reasons: ENTRY ``SIGNAL``; EXIT ``SL`` | ``TP`` | ``END_OF_TEST``; MODIFY
``BREAKEVEN``.

``Log.costs`` tuple, one per closed position (SS-50): ``(exit tick index, entry_slip_points, exit_slip_points,
swap_weight, swap_usd, commission_usd)``; the slips are ``|booked - raw|``. Ledger update of a closed position, in this
order: ``balance += side * (exit_booked - entry_booked) * steps * step_value + swap - commission``; the swap weight
counts the rollovers ``r`` with ``entry_ts_ms < r <= exit_ts_ms``. The break-even MODIFY is not an execution and
costs nothing; a break-even exit is an ordinary stop exit at the tick price and is booked with slippage.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from vektorix.backtest.costs import ZERO, Costs
from vektorix.backtest.data_policy import BLOCK_REASON

H1_MS = 3_600_000
D1_MS = 86_400_000
ADR_D1_DAYS = 8
ADR_H1_BARS = 192
ADR_H1_DAYS_FACTOR = 24
PATTERN_BARS = 4  # three candles plus the fourth that must not repeat the colour
STEP_DIV = 3.0
CHUNK_TICKS = 1_000_000  # ticks turned into Python lists at a time: the lists never cover the whole run

SKIP_REASONS = ("WARMUP_DATA", "LAST_TICK", "SKIPPED_BLOCKED:gap", "SKIPPED_BLOCKED:P1", "SKIPPED_BLOCKED:P2",
                "SKIPPED_BLOCKED:P3", "SKIPPED_CONTIGUITY", "SKIPPED_BEYOND_LEVEL", "SKIPPED_SIZE", "SKIPPED_MARGIN")


@dataclass(frozen=True)
class Spec:
    digits: int
    contract_size: float  # units of the base asset in one lot
    lot_step: float = 0.01
    lot_min: float = 0.01
    lot_max: float = 200.0
    leverage: float = 100.0
    start_balance: float = 10_000.0
    risk: float = 0.01
    sl_buffer: float = 0.0002  # price units: 2 pip (EURUSD, GBPUSD 0.0002; XAUUSD 0.20)


@dataclass(frozen=True)
class Variant:
    """One registered trial (section 7.2): ADR method x exit target. Nothing else is tunable (SS-42)."""

    adr_method: str  # "D1" (completed New-York-day bars) | "H1" (192 H1 bars x 24)
    exit_tp: int  # 1 (TP1 = 1 x ADR) | 3 (TP3 = 3 x ADR)

    def __post_init__(self) -> None:
        if self.adr_method not in ("D1", "H1"):
            raise ValueError(f"adr_method must be 'D1' or 'H1', got {self.adr_method!r}")
        if self.exit_tp not in (1, 3):
            raise ValueError(f"exit_tp must be 1 or 3, got {self.exit_tp!r}")


VARIANTS = tuple(Variant(m, k) for m in ("D1", "H1") for k in (1, 3))


@dataclass
class Log:
    bars: list[tuple[int, int, int, int, int, float, str, str]] = field(default_factory=list)
    events: list[tuple[int, int, str, str, int, int, int, str, int]] = field(default_factory=list)
    costs: list[tuple[int, int, int, int, float, float]] = field(default_factory=list)
    # bars:   open_ms, O, H, L, C, adr (points, NaN until available), pattern ("", "L", "S"), signal ("", "L", "S")
    # events: tick index, ts_ms, kind (ENTRY | EXIT | SKIP | MODIFY), side (L | S), price, stop, lot steps, reason, tp
    # costs:  exit tick index, entry slip (points), exit slip (points), swap weight, swap_usd, commission_usd


def round_half_up(x: float) -> int:
    return math.floor(x + 0.5)


def run(bar_ts: np.ndarray, ts_ms: np.ndarray, bid: np.ndarray, ask: np.ndarray, day_ts: np.ndarray, variant: Variant,
        spec: Spec, trade_from: int = 0, in_gap: Callable[[int, int], bool] | None = None,
        costs: Costs | None = None, blocked: np.ndarray | None = None) -> Log:
    """Replay. ``bar_ts``: clock of the H1 grid (UTC); ``day_ts``: clock of the D1 bars (New York 17:00 day);
    ``ts_ms``: UTC time (logs, gap check).

    ``trade_from`` is the first tick index on which an entry may be sent: earlier ticks only build bars (warm-up
    months). ``in_gap(ts_prev_ms, ts_ms)`` is the data-policy gap test; ``None`` means no gaps.
    ``costs`` (SS-50): the private-ledger cost functions; ``None`` is ``costs.ZERO``.
    ``blocked``: the per-tick data-policy array (uint8; ``None`` = P0, 0 allowed, 1/2/3 refused with
    ``SKIPPED_BLOCKED:P<n>``); it is read as ``int(blocked[i])`` only on a tick where an entry would be sent, right
    after the gap check.
    """
    cst = ZERO if costs is None else costs
    log = Log()
    scale = 10**spec.digits
    step_value = spec.contract_size * spec.lot_step / scale  # account currency per point for one lot step
    buffer = round_half_up(spec.sl_buffer * scale)
    warm_h1 = PATTERN_BARS if variant.adr_method == "D1" else ADR_H1_BARS + PATTERN_BARS
    opens: list[int] = []
    highs: list[int] = []
    lows: list[int] = []
    closes: list[int] = []
    h1_ranges: list[int] = []
    h1_sum = 0  # integer sum of the last ADR_H1_BARS ranges
    gap_in: list[bool] = []  # per closed H1 bar: a blocking gap between its last-bar-before tick and its first tick
    gap_mid: list[bool] = []  # per closed H1 bar: a blocking gap between two of its own ticks
    d1_ranges: list[int] = []
    d1_sum = 0  # integer sum of the last ADR_D1_DAYS ranges
    balance = spec.start_balance
    pos = 0  # +1 long, -1 short, 0 flat
    entry_px = stop = steps = tp = be_level = 0
    entry_booked = entry_ms = 0  # ledger price and UTC time of the entry execution
    be_done = False
    cur: list[int] | None = None  # open_ms, o, h, l, c
    cur_gap_in = cur_gap_mid = False
    cur_day: int | None = None
    d_hi = d_lo = 0
    n_ticks = len(ts_ms)
    last = n_ticks - 1
    prev_ts = 0  # UTC ms of tick i - 1 (the chunk lists do not reach back over a chunk boundary)

    def close_position(i: int, t: int, spread: int, price: int, reason: str) -> None:
        nonlocal pos, balance
        exit_booked = cst.exec_price(price, pos < 0, spread)  # a short closes by buying
        weight = cst.swap_weight(entry_ms, t)
        swap = cst.swap_usd(pos, weight, steps, step_value)
        commission = cst.commission_usd(steps, spec.lot_step)
        balance += pos * (exit_booked - entry_booked) * steps * step_value + swap - commission
        log.costs.append((i, abs(entry_booked - entry_px), abs(exit_booked - price), weight, swap, commission))
        log.events.append((i, t, "EXIT", "L" if pos > 0 else "S", price, stop, steps, reason, tp))
        pos = 0

    for base in range(0, n_ticks, CHUNK_TICKS):
        end = min(base + CHUNK_TICKS, n_ticks)
        ts_c = ts_ms[base:end].tolist()
        bar_c = ts_c if bar_ts is ts_ms else bar_ts[base:end].tolist()  # Troika: both clocks are one array
        chunk = zip(ts_c, bid[base:end].tolist(), ask[base:end].tolist(), bar_c, day_ts[base:end].tolist(), strict=True)
        for i, (t, b, a, bar_t, day_t) in enumerate(chunk, base):
            open_ms = bar_t // H1_MS * H1_MS
            day = day_t // D1_MS
            gap_here = in_gap is not None and i > 0 and in_gap(prev_ts, t)
            want_open = 0
            contiguous = True
            adr = math.nan

            # SS-11 step 1a: a D1 bar ends at the first tick of a later day; it is completed BEFORE the H1 evaluation
            if cur_day is not None and day != cur_day:
                rng_d = d_hi - d_lo
                d1_ranges.append(rng_d)
                d1_sum += rng_d
                if len(d1_ranges) > ADR_D1_DAYS:
                    d1_sum -= d1_ranges[-ADR_D1_DAYS - 1]
            if cur_day is None or day != cur_day:
                cur_day, d_hi, d_lo = day, b, b
            else:
                d_hi, d_lo = max(d_hi, b), min(d_lo, b)

            new_bar = cur is None or cur[0] != open_ms
            if new_bar and cur is not None:  # SS-11 step 1b: bar `cur` has just closed: evaluate it
                _, o, h, lo, c = cur
                opens.append(o)
                highs.append(h)
                lows.append(lo)
                closes.append(c)
                gap_in.append(cur_gap_in)
                gap_mid.append(cur_gap_mid)
                n = len(closes)
                h1_ranges.append(h - lo)
                h1_sum += h - lo
                if n > ADR_H1_BARS:
                    h1_sum -= h1_ranges[-ADR_H1_BARS - 1]
                have_adr = len(d1_ranges) >= ADR_D1_DAYS if variant.adr_method == "D1" else n >= ADR_H1_BARS
                if have_adr:
                    adr = (d1_sum if variant.adr_method == "D1" else h1_sum) / 8
                pattern = ""
                if n >= PATTERN_BARS:
                    green = [closes[n - 1 - k] > opens[n - 1 - k] for k in range(PATTERN_BARS)]
                    red = [closes[n - 1 - k] < opens[n - 1 - k] for k in range(PATTERN_BARS)]
                    if green[0] and green[1] and green[2] and not green[3]:
                        pattern = "L"
                    elif red[0] and red[1] and red[2] and not red[3]:
                        pattern = "S"
                signal = pattern if (have_adr and n >= warm_h1 and pos == 0) else ""
                if signal:
                    want_open = 1 if signal == "L" else -1
                    contiguous = not gap_mid[n - 4] and not any(gap_in[k] or gap_mid[k] for k in range(n - 3, n))
                log.bars.append((cur[0], o, h, lo, c, adr, pattern, signal))
            if new_bar:
                cur, cur_gap_in, cur_gap_mid = [open_ms, b, b, b, b], gap_here, False
            else:
                assert cur is not None
                cur[2], cur[3], cur[4] = max(cur[2], b), min(cur[3], b), b
                cur_gap_mid = cur_gap_mid or gap_here

            # SS-11 step 2: protective block of the open position, with this tick: break-even, then SL, then TP
            if pos > 0:
                if not be_done and b >= be_level:
                    stop, be_done = entry_px, True
                    log.events.append((i, t, "MODIFY", "L", b, stop, steps, "BREAKEVEN", tp))
                if b <= stop:
                    close_position(i, t, a - b, b, "SL")
                elif b >= tp:
                    close_position(i, t, a - b, tp, "TP")  # SS-38: the limit level, not the tick price
            elif pos < 0:
                if not be_done and a <= be_level:
                    stop, be_done = entry_px, True
                    log.events.append((i, t, "MODIFY", "S", a, stop, steps, "BREAKEVEN", tp))
                if a >= stop:
                    close_position(i, t, a - b, a, "SL")
                elif a <= tp:
                    close_position(i, t, a - b, tp, "TP")
            # SS-11 step 3: entry
            if want_open and pos == 0:
                side = "L" if want_open > 0 else "S"
                fill = a if want_open > 0 else b
                reason = ""
                if i < trade_from:
                    reason = "WARMUP_DATA"
                elif i == last:
                    reason = "LAST_TICK"
                elif gap_here:
                    reason = "SKIPPED_BLOCKED:gap"
                elif blocked is not None and int(blocked[i]) != 0:  # data policy (SS-35): the signal is dropped
                    reason = "SKIPPED_BLOCKED:" + BLOCK_REASON[int(blocked[i])]
                elif not contiguous:
                    reason = "SKIPPED_CONTIGUITY"
                if reason:
                    log.events.append((i, t, "SKIP", side, fill, 0, 0, reason, 0))
                else:
                    n = len(closes)
                    tp_dist = round_half_up(variant.exit_tp * adr)
                    step_dist = round_half_up(adr / STEP_DIV)
                    if want_open > 0:
                        sl = min(lows[n - 3:n]) - buffer
                        distance = fill - sl
                        tp_level, be_lvl = fill + tp_dist, fill + step_dist
                    else:
                        sl = max(highs[n - 3:n]) + buffer
                        distance = sl - fill
                        tp_level, be_lvl = fill - tp_dist, fill - step_dist
                    # SS-34 (fill beyond a level) and SS-49 (the stop is already reached by the exit side of the quote)
                    stop_reached = b <= sl if want_open > 0 else a >= sl
                    if distance <= 0 or tp_dist <= 0 or step_dist <= 0 or stop_reached:
                        log.events.append((i, t, "SKIP", side, fill, sl, 0, "SKIPPED_BEYOND_LEVEL", tp_level))
                    else:
                        n_steps = math.floor(spec.risk * balance / (distance * step_value) + 1e-9)
                        n_steps = min(n_steps, round_half_up(spec.lot_max / spec.lot_step))
                        margin = n_steps * spec.lot_step * spec.contract_size * fill / scale / spec.leverage
                        if n_steps < round_half_up(spec.lot_min / spec.lot_step):
                            log.events.append((i, t, "SKIP", side, fill, sl, n_steps, "SKIPPED_SIZE", tp_level))
                        elif margin > balance:
                            log.events.append((i, t, "SKIP", side, fill, sl, n_steps, "SKIPPED_MARGIN", tp_level))
                        else:
                            pos, entry_px, stop, steps, tp, be_level, be_done = want_open, fill, sl, n_steps, tp_level, be_lvl, False
                            entry_booked, entry_ms = cst.exec_price(fill, want_open > 0, a - b), t
                            log.events.append((i, t, "ENTRY", side, fill, sl, n_steps, "SIGNAL", tp_level))
            if i == last and pos != 0:  # SS-33
                close_position(i, t, a - b, b if pos > 0 else a, "END_OF_TEST")
            prev_ts = t
        del chunk, ts_c, bar_c  # free this chunk's lists before the next one is built
    return log
