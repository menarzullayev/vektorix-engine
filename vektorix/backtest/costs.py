"""Cost arithmetic shared by every strategy implementation (COST_MODEL_SPEC v1.0, specification SS-50).

Costs live in each implementation's PRIVATE ledger - never in the engine - so that the reference, NautilusTrader
and the MT5 EA can use one identical formula (the EA has the same functions in ``mql5/VxCosts.mqh``).

What is modelled
* spread: already in the ticks. The stress scenarios widen it BEFORE the replay with ``stress_ticks`` (factor 1.5,
  symmetric about the mid price, integer points), so every implementation is simply fed the widened ticks;
* slippage: every execution (entry and every exit, protective exits included) is booked in the ledger at a price
  moved AGAINST the trade: ``slip = slip_points + round_half_up(slip_spread_mult * spread_of_that_tick)`` points.
  Orders, stop and target levels and the position size are computed from the RAW fill price, so the order flow is
  the same with and without slippage; only the money booked changes;
* commission: ``commission_per_lot * lots`` once per trade, charged when the position is closed;
* swap: ``rate_points * weight * lots * value_of_one_point_per_lot``, accrued over the rollovers the position was
  open across and booked when the position is closed. A rollover is 17:00 New York on Monday..Friday (21:00 UTC in
  summer, 22:00 UTC in winter); Wednesday counts three times. A position is charged for rollover instant ``r`` when
  ``open_ms < r <= close_ms``.

Realised result of a trade, as every ledger must compute it (lots = steps * lot_step):
    gross      = side * (exit_ledger_price - entry_ledger_price) * steps * step_value
    balance   += gross + swap_usd - commission_usd          (swap_usd is negative when it is a cost)
"""

from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

_NEW_YORK = ZoneInfo("America/New_York")
ROLLOVER_HOUR_NY = 17
TRIPLE_WEEKDAY = 2  # Wednesday (Monday = 0)

# nominal swap rates in points per lot per night (long, short), terminal export of 2026-11-15 - NOT historical rates
NOMINAL_SWAP = {"EURUSD": (-5.6, 0.0), "GBPUSD": (-1.3, -1.4), "XAUUSD": (-471.7, 0.0)}
FX_PIP_POINTS = 10  # one pip of a 5-digit FX quote


def round_half_up(x: float) -> int:
    return math.floor(x + 0.5)


@dataclass(frozen=True)
class Scenario:
    """One cost view. ``swap_long`` / ``swap_short`` are points per lot per night (negative = the trader pays)."""

    name: str
    spread_mult: float = 1.0  # applied to the ticks with ``stress_ticks`` before the replay, not inside the ledger
    slip_points: int = 0
    slip_spread_mult: float = 0.0
    commission_per_lot: float = 0.0
    swap_long: float = 0.0
    swap_short: float = 0.0


# Second-wave (F2) cost views, added WITHOUT touching the names above (TQ-6): spread x1.5, no commission, and
# V2S0 no slippage / V2S1 slippage = 0.5 x the spread of the execution tick for every instrument.
V2_COSTS = ("V2S0", "V2S1")


def scenario(cost: str, swap: str, symbol: str, gold_heavy_slippage: bool = False) -> Scenario:
    """``cost``: BASE | SS06A | SS06B | V2S0 | V2S1.  ``swap``: SWAP0 | SWAPCUR | SWAP2X (COST_MODEL_SPEC section 8)."""
    if cost not in ("BASE", "SS06A", "SS06B", *V2_COSTS) or swap not in ("SWAP0", "SWAPCUR", "SWAP2X"):
        raise ValueError(f"unknown scenario {cost}/{swap}")
    gold = symbol == "XAUUSD"
    stress = cost != "BASE"
    long_rate, short_rate = NOMINAL_SWAP[symbol]
    if swap == "SWAP0":
        long_rate = short_rate = 0.0
    elif swap == "SWAP2X":  # twice the size, always against the trader
        long_rate, short_rate = -2.0 * abs(long_rate), -2.0 * abs(short_rate)
    if cost in V2_COSTS:
        if gold_heavy_slippage:
            raise ValueError(f"gold_heavy_slippage does not apply to {cost}")
        return Scenario(
            name=f"{cost}-{swap}", spread_mult=1.5, slip_points=0,
            slip_spread_mult=0.5 if cost == "V2S1" else 0.0, commission_per_lot=0.0,
            swap_long=long_rate, swap_short=short_rate,
        )
    return Scenario(
        name=f"{cost}-{swap}" + ("-GOLDHEAVY" if gold_heavy_slippage else ""),
        spread_mult=1.5 if stress else 1.0,
        slip_points=FX_PIP_POINTS if stress and not gold else 0,
        slip_spread_mult=((1.5 if gold_heavy_slippage else 0.5) if stress and gold else 0.0),
        commission_per_lot=7.0 if cost == "SS06B" else 0.0,
        swap_long=long_rate, swap_short=short_rate,
    )


STRESS_BLOCK = 4_000_000  # ticks per block: the temporaries of the widening never cover the whole run


def stress_ticks(bid: np.ndarray, ask: np.ndarray, mult: float, inplace: bool = False) -> tuple[np.ndarray, np.ndarray]:
    """Widen every spread to ``round_half_up(mult * spread)`` points, symmetric about the mid; the odd point goes to the ask.

    Done block by block (identical arithmetic per element, so identical values). ``inplace=True`` overwrites ``bid`` and
    ``ask`` (int64 only) and returns them; the default returns new arrays and leaves the inputs untouched.
    """
    if mult == 1.0:
        return bid, ask
    if inplace:
        if bid.dtype != np.int64 or ask.dtype != np.int64:
            raise ValueError("stress_ticks(inplace=True) needs int64 arrays")
        out_bid, out_ask = bid, ask
    else:
        out_bid = np.empty(bid.shape, dtype=np.result_type(bid.dtype, np.int64))
        out_ask = np.empty(ask.shape, dtype=np.result_type(ask.dtype, np.int64))
    for s in range(0, len(bid), STRESS_BLOCK):
        b, a = bid[s:s + STRESS_BLOCK], ask[s:s + STRESS_BLOCK]
        spread = (a - b).astype(np.int64)
        extra = np.floor(mult * spread + 0.5).astype(np.int64) - spread
        down = extra // 2
        out_bid[s:s + STRESS_BLOCK] = b - down
        out_ask[s:s + STRESS_BLOCK] = a + (extra - down)
    return out_bid, out_ask


def rollovers(first_ms: int, last_ms: int) -> tuple[list[int], list[int]]:
    """UTC milliseconds and weights (1, or 3 on Wednesday) of every swap rollover in ``[first_ms, last_ms]``."""
    day = datetime.fromtimestamp(first_ms / 1000, UTC).astimezone(_NEW_YORK).date() - timedelta(days=1)
    end = datetime.fromtimestamp(last_ms / 1000, UTC).astimezone(_NEW_YORK).date() + timedelta(days=1)
    times: list[int] = []
    weights: list[int] = []
    while day <= end:
        if day.weekday() < 5:
            at = datetime(day.year, day.month, day.day, ROLLOVER_HOUR_NY, tzinfo=_NEW_YORK)
            ms = int(at.astimezone(UTC).timestamp()) * 1000
            if first_ms <= ms <= last_ms:
                times.append(ms)
                weights.append(3 if day.weekday() == TRIPLE_WEEKDAY else 1)
        day += timedelta(days=1)
    return times, weights


@dataclass
class Costs:
    """The cost functions an implementation calls. ``roll_ms`` / ``roll_w``: rollover instants (UTC ms) and weights."""

    scenario: Scenario
    roll_ms: list[int] = field(default_factory=list)
    roll_w: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
        total = 0
        self._cum = [0]
        for w in self.roll_w:
            total += w
            self._cum.append(total)

    def slip(self, spread: int) -> int:
        return self.scenario.slip_points + round_half_up(self.scenario.slip_spread_mult * spread)

    def exec_price(self, raw: int, buy: bool, spread: int) -> int:
        """Ledger price of an execution: a buy is booked higher, a sell lower, by the slippage."""
        return raw + self.slip(spread) if buy else raw - self.slip(spread)

    def swap_weight(self, open_ms: int, close_ms: int) -> int:
        """Sum of the weights of the rollovers ``r`` with ``open_ms < r <= close_ms``."""
        return self._cum[bisect_right(self.roll_ms, close_ms)] - self._cum[bisect_right(self.roll_ms, open_ms)]

    def swap_usd(self, side: int, weight: int, steps: int, step_value: float) -> float:
        rate = self.scenario.swap_long if side > 0 else self.scenario.swap_short
        return rate * weight * steps * step_value

    def swap_for(self, side: int, open_ms: int, close_ms: int, steps: int, step_value: float, entry_price_points: int) -> tuple[int, float]:
        """``(swap weight, swap USD)`` of one closed position: the single call the second-wave engines make.

        Here (SWAP0 / SWAPCUR / SWAP2X) it is exactly ``swap_weight`` followed by ``swap_usd``, bit for bit, and
        ``entry_price_points`` (the RAW fill price in points) is not used. ``w1_swap.W1Costs`` overrides it with the
        interest-differential model, which needs the entry price for the nominal (``price * lots * contract``).
        """
        weight = self.swap_weight(open_ms, close_ms)
        return weight, self.swap_usd(side, weight, steps, step_value)

    def commission_usd(self, steps: int, lot_step: float) -> float:
        return self.scenario.commission_per_lot * steps * lot_step


ZERO = Costs(Scenario("ZERO"))
