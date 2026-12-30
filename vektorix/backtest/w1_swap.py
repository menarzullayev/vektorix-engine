"""W1 swap of Cost Model v2 (COST_MODEL_V2_DRAFT section 2): an interest-differential model, NOT a historical swap.

Per rollover ``r`` (17:00 New York, Monday..Friday, Wednesday counts three times, ``costs.rollovers``) a position open
across it is charged, in USD,::

    long : nominal * (r_base  - r_quote - m) / DCC * weight
    short: nominal * (r_quote - r_base  - m) / DCC * weight

so ``long + short = -2 * nominal * m / DCC * weight`` (never a profit for ``m >= 0``). ``nominal`` = entry price * lots *
contract size in USD (the quote currency of all three instruments is USD), computed from the RAW fill price in points as
``entry_price_points * steps * step_value`` (``step_value`` = contract * lot_step / 10**digits). ``DCC`` = 360 (USD quote).

* ``r_base`` / ``r_quote`` are the policy rates IN EFFECT on the New York date of the rollover: USD = Fed target midpoint, EUR = ECB
  deposit facility, GBP = BoE Bank Rate, from ``data/reference/policy_rates.csv`` (columns ``bank,announced,effective,lower,upper,
  rate,source_url``; ``rate`` in PERCENT, ``lower`` / ``upper`` used when ``rate`` is empty, the midpoint is taken). Gold:
  ``r_base = 0`` (ASSUMPTION of the draft).
* ``m`` is an ANNUAL FRACTION (0.0092 = 0.92% a year), ``>= 0``, one per instrument, a parameter (``scripts/calibrate_w1.py``).
* It is a model: a calibration from 2026 data does not prove any 2017-2021 swap.

``W1Costs`` is a ``costs.Costs`` whose ``swap_for`` uses this model; everything else (slippage, commission, ``swap_weight``) is
inherited, so the F1..F4 engines only call ``swap_for``. SWAP0 / SWAPCUR / SWAP2X never come here and stay bit-identical.
"""

from __future__ import annotations

import csv
import hashlib
import json
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from vektorix.backtest.costs import Costs, Scenario

DCC = 360
NEW_YORK = ZoneInfo("America/New_York")
BASE_QUOTE: dict[str, tuple[str | None, str]] = {"EURUSD": ("EUR", "USD"), "GBPUSD": ("GBP", "USD"), "XAUUSD": (None, "USD")}
BANK_CURRENCY = {"FED": "USD", "FOMC": "USD", "FRB": "USD", "USD": "USD", "ECB": "EUR", "EUR": "EUR", "BOE": "GBP", "BOE_BANK_RATE": "GBP",
                 "GBP": "GBP"}
SYMBOLS = tuple(BASE_QUOTE)


class RatesError(ValueError):
    """The policy-rate table is unreadable or does not cover a date that is asked for."""


@dataclass(frozen=True)
class PolicyRates:
    """Step functions ``effective date -> rate (fraction)`` per currency, read from the policy-rate CSV."""

    steps: Mapping[str, tuple[tuple[date, float], ...]]
    sha256: str = ""
    path: str = ""

    @classmethod
    def from_rows(cls, rows: list[dict[str, str]], sha256: str = "", path: str = "") -> PolicyRates:
        per: dict[str, dict[date, float]] = {}
        for r in rows:
            cur = BANK_CURRENCY.get(r["bank"].strip().upper().replace(" ", "_"))
            if cur is None:
                continue
            raw = (r.get("rate") or "").strip()
            pct = float(raw) if raw else (float(r["lower"]) + float(r["upper"])) / 2.0  # empty rate: the target-range midpoint
            per.setdefault(cur, {})[date.fromisoformat(r["effective"].strip())] = pct / 100.0
        return cls({c: tuple(sorted(v.items())) for c, v in per.items()}, sha256, path)

    @classmethod
    def from_csv(cls, path: Path) -> PolicyRates:
        data = path.read_bytes()
        reader = csv.DictReader(data.decode("utf-8-sig").splitlines())
        need = {"bank", "effective", "rate", "lower", "upper"}
        if reader.fieldnames is None or not need <= set(reader.fieldnames):
            raise RatesError(f"{path.name}: columns {reader.fieldnames}, need {sorted(need)}")
        return cls.from_rows(list(reader), hashlib.sha256(data).hexdigest(), str(path))

    def rate_on(self, currency: str, day: date) -> float:
        """The rate (fraction a year) in effect on ``day``: the last record whose ``effective`` date is on or before it."""
        series = self.steps.get(currency)
        if not series:
            raise RatesError(f"no policy rate for {currency}")
        i = bisect_right([d for d, _ in series], day)
        if i == 0:
            raise RatesError(f"no {currency} policy rate in effect on {day} (the table starts {series[0][0]})")
        return series[i - 1][1]


@dataclass(frozen=True)
class W1Config:
    """The rates and the broker margin ``m`` (annual fraction, per instrument) of a W1 run."""

    rates: PolicyRates
    m: Mapping[str, float]
    m_source: Mapping[str, object] = field(default_factory=dict)  # provenance of ``m`` (mode, file, sha) for the run JSON

    def __post_init__(self) -> None:
        for sym, v in self.m.items():
            if sym not in BASE_QUOTE:
                raise ValueError(f"W1: unknown instrument {sym!r}")
            if not v >= 0.0:
                raise ValueError(f"W1: m of {sym} must be >= 0, got {v!r}")


def parse_m_args(items: list[str]) -> dict[str, float]:
    """``["EURUSD=0.0092", ...]`` -> ``{"EURUSD": 0.0092}``."""
    out: dict[str, float] = {}
    for item in items:
        sym, sep, val = item.partition("=")
        if not sep or sym not in BASE_QUOTE:
            raise ValueError(f"--w1-m expects SYMBOL=value with SYMBOL in {SYMBOLS}, got {item!r}")
        out[sym] = float(val)
    return out


def load_m_file(path: Path) -> tuple[dict[str, float], dict[str, object]]:
    """``m`` per instrument from a JSON file: a plain mapping, or the output of ``scripts/calibrate_w1.py`` (key ``m`` and ``mode``)."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    table = raw["m"] if isinstance(raw.get("m"), dict) else raw
    nulls = sorted(k for k, v in table.items() if k in BASE_QUOTE and v is None)
    if nulls:
        raise ValueError(f"{path.name}: m is null for {nulls} (a swap-free or unconfirmed instrument): merge it with a fallback first")
    m = {k: float(v) for k, v in table.items() if k in BASE_QUOTE}
    meta: dict[str, object] = {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    if "mode" in raw:
        meta["mode"] = raw["mode"]
    if "status" in raw:
        meta["status"] = raw["status"]
    details = raw.get("instrument_details")
    if isinstance(details, dict):  # a merged calibration: the source of every instrument's m
        meta["instrument_modes"] = {k: v.get("mode") for k, v in sorted(details.items())}
        meta["demo_confirmed"] = {k: bool(v.get("demo_confirmed")) for k, v in sorted(details.items())}
    return m, meta


def ny_date(ms: int) -> date:
    return datetime.fromtimestamp(ms / 1000, UTC).astimezone(NEW_YORK).date()


class W1Costs(Costs):
    """``Costs`` with the W1 swap. ``symbol`` selects base / quote currency and ``m``."""

    def __init__(self, scenario: Scenario, roll_ms: list[int], roll_w: list[int], cfg: W1Config, symbol: str) -> None:
        super().__init__(scenario, roll_ms, roll_w)
        if symbol not in BASE_QUOTE:
            raise ValueError(f"W1: unknown instrument {symbol!r}")
        if symbol not in cfg.m:
            raise ValueError(f"W1: no m for {symbol}")
        base, quote = BASE_QUOTE[symbol]
        m = cfg.m[symbol]
        self.symbol = symbol
        self._cum_long = [0.0]
        self._cum_short = [0.0]
        for ms, w in zip(roll_ms, roll_w, strict=True):
            day = ny_date(ms)
            r_base = 0.0 if base is None else cfg.rates.rate_on(base, day)
            r_quote = cfg.rates.rate_on(quote, day)
            self._cum_long.append(self._cum_long[-1] + w * (r_base - r_quote - m) / DCC)
            self._cum_short.append(self._cum_short[-1] + w * (r_quote - r_base - m) / DCC)

    def swap_for(self, side: int, open_ms: int, close_ms: int, steps: int, step_value: float, entry_price_points: int) -> tuple[int, float]:
        lo, hi = bisect_right(self.roll_ms, open_ms), bisect_right(self.roll_ms, close_ms)
        weight = self._cum[hi] - self._cum[lo]
        cum = self._cum_long if side > 0 else self._cum_short
        nominal = entry_price_points * steps * step_value  # USD: price * lots * contract
        return weight, nominal * (cum[hi] - cum[lo])
