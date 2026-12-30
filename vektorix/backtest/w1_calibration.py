"""Calibration of the W1 broker margin ``m`` (annual fraction, per instrument) - pure functions; the CLI is ``scripts/calibrate_w1.py``.

Three steps, each its own file so that the source of every number stays visible:

``b1`` (demo measurement, COST_MODEL_V2_DRAFT section 2). Long and short positions of the same size were opened on a demo account
(``mql5/SwapTest.mq5``) and never closed between snapshots, so the swap of every snapshot is CUMULATIVE. With
``swap_long = N_l (r_b - r_q - m) W / 360`` and ``swap_short = N_s (r_q - r_b - m) W / 360`` (``W`` = rollover weight crossed since the
opening, ``N`` = entry price * lots * contract) and ``N_l ~ N_s`` (they differ by the spread) the rates cancel::

    m = -(swap_long + swap_short) * 360 / ((N_l + N_s) * W)

Rules (D-114, PREFREEZE_AUDIT M-1 / H-2):

* the platform rounds every swap to 0.01 USD, so the sum is known to +-0.01 USD and ``m`` to ``+-0.01 * 360 / ((N_l + N_s) * W)``;
  that band (``m_min`` .. ``m_max``) is written for every snapshot and every instrument. A W = 1 snapshot of 0.01 lot is wide (about
  +-18% of m for EURUSD), a W = 5 one narrow (about +-3.6%);
* a FINAL ``m`` comes only from the latest snapshot with a cumulative weight ``W >= 5`` (``--min-weight``; Monday + Tuesday + Wednesday x3
  = 5); snapshots with fewer rollovers are NOT averaged in, they only check consistency (their band must overlap the final band);
* the increments between consecutive snapshots give ``m`` per night: an ordinary night (``dW = 1``) and a Wednesday (``dW = 3``) must
  agree within their bands (the x3 weight is a check, not an assumption);
* if every swap is exactly 0 after a rollover the instrument is swap-free on this account: ``m = None``, ``swap_free_observed`` true
  (a FACT about that account and date only) - ``merge`` then takes the nominal fallback for it;
* a negative raw ``m`` inside the rounding band is clamped to 0 (flag ``m_negative_raw``); one that is negative beyond the band is not
  confirmed.

``nominal_fallback``: ``costs.NOMINAL_SWAP`` = swap rates in POINTS PER LOT PER NIGHT (long, short) of the terminal export of 2026-11-15,
a point being ``10**-digits`` of price. ``rate = points / (10**digits * price)`` per night, ``m = -(l + s) * 360 / (2 * 10**digits *
price)`` at a 2026 reference price (the terminal's last quote in the spec export of the same day, else the entry prices of the demo test,
else an explicit ``--ref-price``; the source is written per instrument). The policy rates serve only as a plausibility diagnostic.

``merge``: one file for the run. Per instrument ``{m, mode (demo_b1 | nominal_fallback), demo_confirmed, reason, ...}``; ``status`` is
FINAL only when B1 gave an answer (a confirmed ``m`` or an observed swap-free account) for EVERY instrument it measured.

None of this proves any 2017-2021 swap: the number is a 2026 fact about one demo account (or a 2026 nominal table) applied to history as
an ASSUMPTION. ``validate_output`` refuses a document without the fields that say so.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from vektorix.backtest import costs as cost_model
from vektorix.backtest import w1_swap

SCHEMA = "w1_calibration/2"
DCC = w1_swap.DCC
DIGITS = {"EURUSD": 5, "GBPUSD": 5, "XAUUSD": 3}
CONTRACT = {"EURUSD": 100_000.0, "GBPUSD": 100_000.0, "XAUUSD": 100.0}
SWAP_RESOLUTION_USD = 0.01
MIN_FINAL_WEIGHT = 5
NOT_HISTORICAL = ("2017-2021 tarixiy swapni isbotlamaydi: m 2026 yilgi o'lchov/jadvalning bitta hisobi va sanasi uchun FACT, "
                  "tarixga qo'llash ASSUMPTION (ustama o'zgarmagan).")
REQUIRED = ("schema", "mode", "status", "account_type", "instruments", "directions", "measured_at_utc", "rates_csv_sha256", "m", "m_unit",
            "note_not_historical")
MODES = ("demo_b1", "nominal_fallback", "merged")
INSTRUMENT_MODES = ("demo_b1", "nominal_fallback")
OPEN_OK_RETCODE = "10009"


class CalibrationError(ValueError):
    """The input of the calibration is incomplete or inconsistent."""


@dataclass(frozen=True)
class Observation:
    symbol: str
    direction: str  # "long" | "short"
    volume_lots: float
    entry_price: float
    open_ms: int  # UTC
    measured_ms: int  # UTC
    swap_usd: float  # as the terminal shows it, cumulative since the opening (negative = a cost)


def utc_iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _server_to_ms(text: str) -> int:
    return int(datetime.strptime(text.strip(), "%Y.%m.%d %H:%M:%S").replace(tzinfo=UTC).timestamp()) * 1000


def parse_swaptest_csv(path: Path) -> dict[str, Any]:
    """Read one ``SwapTest.mq5`` output (``server_time,kind,a,b,c,d,e,f``): INFO (server clock and GMT), OPEN and POSITION rows.

    Times of POSITION rows are shifted from server time to UTC with the offset read from the INFO row of the SAME file (server time minus
    its ``gmt=`` stamp). An OPEN row counts only with ``retcode 10009``, ``sent`` and a positive price. No other file is read.
    """
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].startswith("server_time,kind"):
        raise CalibrationError(f"{path.name}: not a SwapTest output (header)")
    info = next((ln.split(",") for ln in lines[1:] if ln.split(",")[1:2] == ["INFO"]), None)
    if info is None:
        raise CalibrationError(f"{path.name}: no INFO row")
    gmt = next((c[4:] for c in info if c.startswith("gmt=")), None)
    if gmt is None or len(gmt) != 15 or gmt[8] != "_" or not (gmt[:8] + gmt[9:]).isdigit():
        raise CalibrationError(f"{path.name}: the INFO row has no gmt stamp")
    gmt_ms = int(datetime.strptime(gmt, "%Y%m%d_%H%M%S").replace(tzinfo=UTC).timestamp()) * 1000
    offset = _server_to_ms(info[0]) - gmt_ms
    opens: list[dict[str, Any]] = []
    positions: list[dict[str, Any]] = []
    for ln in lines[1:]:
        c = ln.split(",")
        if len(c) < 8:
            continue
        if c[1] == "OPEN":
            if c[6].strip() != OPEN_OK_RETCODE or c[7].strip() != "sent" or not float(c[5]) > 0.0:
                raise CalibrationError(f"{path.name}: an OPEN row is not a filled order (retcode {c[6]}, {c[7]}, price {c[5]}): {ln}")
            opens.append({"symbol": c[2], "direction": "long" if c[3] == "ORDER_TYPE_BUY" else "short", "volume": float(c[4]), "price": float(c[5])})
        elif c[1] == "POSITION":
            sw = next((x for x in c[6:] if x.startswith("swap=")), None)
            if sw is None:
                raise CalibrationError(f"{path.name}: a POSITION row without swap=")
            positions.append({"symbol": c[2], "direction": "long" if c[3] == "POSITION_TYPE_BUY" else "short", "volume": float(c[4]),
                              "open_ms": _server_to_ms(c[5]) - offset, "swap": float(sw[5:])})
    return {"offset_ms": offset, "gmt_ms": gmt_ms, "opens": opens, "positions": positions}


def observations_from_files(open_csv: Path, snapshot_csvs: list[Path]) -> list[Observation]:
    """Join the entry prices of an ``open`` output with the positions (and their swap) of one or more ``snapshot`` outputs."""
    opened = parse_swaptest_csv(open_csv)
    price = {(o["symbol"], o["direction"]): o["price"] for o in opened["opens"]}
    out: list[Observation] = []
    for snap in snapshot_csvs:
        s = parse_swaptest_csv(snap)
        for p in s["positions"]:
            key = (p["symbol"], p["direction"])
            if key not in price:
                raise CalibrationError(f"{snap.name}: position {key} has no OPEN row in {open_csv.name}")
            out.append(Observation(p["symbol"], p["direction"], p["volume"], price[key], p["open_ms"], s["gmt_ms"], p["swap"]))
    return out


def weight_crossed(open_ms: int, measured_ms: int) -> int:
    """Rollover weight in ``(open_ms, measured_ms]`` (17:00 New York, Monday..Friday; Wednesday counts 3)."""
    times, weights = cost_model.rollovers(open_ms, measured_ms)
    return sum(w for t, w in zip(times, weights, strict=True) if open_ms < t <= measured_ms)


def nominal_usd(o: Observation) -> float:
    return o.entry_price * o.volume_lots * CONTRACT[o.symbol]


def night_kind(weight: int) -> str:
    return {0: "no_rollover", 1: "ordinary", 3: "wednesday_x3"}.get(weight, f"weight_{weight}")


def _m_of(swap_sum: float, nominal_sum: float, weight: int) -> float:
    return -swap_sum * DCC / (nominal_sum * weight)


def _band(error_usd: float, nominal_sum: float, weight: int) -> float:
    return error_usd * DCC / (nominal_sum * weight)


def _pairs(obs: list[Observation], sym: str) -> list[dict[str, Any]]:
    by_time: dict[int, dict[str, Observation]] = {}
    for o in obs:
        if o.symbol == sym:
            by_time.setdefault(o.measured_ms, {})[o.direction] = o
    out: list[dict[str, Any]] = []
    for measured, pair in sorted(by_time.items()):
        if set(pair) != {"long", "short"}:
            continue
        lo, sh = pair["long"], pair["short"]
        out.append({"measured_ms": measured, "weight": weight_crossed(min(lo.open_ms, sh.open_ms), measured), "swap_long": lo.swap_usd,
                    "swap_short": sh.swap_usd, "nominal": nominal_usd(lo) + nominal_usd(sh), "lots": lo.volume_lots})
    return out


def _agree(a: float, band_a: float, b: float, band_b: float) -> bool:
    return abs(a - b) <= band_a + band_b


def _pooled(incs: list[dict[str, Any]]) -> tuple[float, float] | None:
    if not incs:
        return None
    denom = sum(i["nominal"] * i["dw"] for i in incs)
    return -sum(i["dsum"] for i in incs) * DCC / denom, sum(i["err"] for i in incs) * DCC / denom


def m_from_observations(obs: list[Observation], min_weight: int = MIN_FINAL_WEIGHT) -> dict[str, Any]:
    """``m`` per instrument from cumulative long / short snapshots (rules in the module docstring). Raises when NO instrument crossed a rollover."""
    result: dict[str, Any] = {}
    for sym in sorted({o.symbol for o in obs}):
        snaps = _pairs(obs, sym)
        rows: list[dict[str, Any]] = []
        for p in snaps:
            row = {"measured_at_utc": utc_iso(p["measured_ms"]), "weight": p["weight"], "night": night_kind(p["weight"]), "swap_long_usd": p["swap_long"],
                   "swap_short_usd": p["swap_short"], "nominal_usd": p["nominal"], "lots_each": p["lots"], "m": None, "m_min": None, "m_max": None}
            if p["weight"] > 0:
                m = _m_of(p["swap_long"] + p["swap_short"], p["nominal"], p["weight"])
                band = _band(SWAP_RESOLUTION_USD, p["nominal"], p["weight"])
                row |= {"m": m, "m_min": m - band, "m_max": m + band}
            rows.append(row)
        used = [(p, r) for p, r in zip(snaps, rows, strict=True) if p["weight"] > 0]
        entry: dict[str, Any] = {"snapshots": rows, "swap_resolution_usd": SWAP_RESOLUTION_USD, "min_weight_for_final": min_weight}
        if not used:
            entry |= {"status": "no_rollover", "swap_free_observed": False, "demo_confirmed": False, "m": None,
                      "reason": "no long+short pair crossed a rollover yet"}
            result[sym] = entry
            continue
        if all(p["swap_long"] == 0.0 and p["swap_short"] == 0.0 for p, _ in used):
            entry |= {"status": "swap_free", "swap_free_observed": True, "demo_confirmed": False, "m": None,
                      "reason": "every swap is exactly 0 after a rollover: swap-free on this demo account (a FACT about that account and date only)"}
            result[sym] = entry
            continue
        entry["swap_free_observed"] = False
        eligible = [(p, r) for p, r in used if p["weight"] >= min_weight]
        final_p, final_r = max(eligible, key=lambda pr: (pr[0]["weight"], pr[0]["measured_ms"])) if eligible else max(used, key=lambda pr: pr[0]["weight"])
        # consistency: every other snapshot with a crossed rollover must overlap the final band
        checks = []
        for p, r in used:
            if r is final_r:
                continue
            checks.append({"measured_at_utc": r["measured_at_utc"], "weight": p["weight"], "m": r["m"], "diff_to_final": r["m"] - final_r["m"],
                           "ok": _agree(r["m"], r["m"] - r["m_min"], final_r["m"], final_r["m"] - final_r["m_min"])})
        # increments between consecutive snapshots (the first starts from the opening: nothing was booked yet)
        incs: list[dict[str, Any]] = []
        prev_w, prev_sum, first = 0, 0.0, True
        for p in snaps:
            dw = p["weight"] - prev_w
            cur = p["swap_long"] + p["swap_short"]
            if dw > 0:
                incs.append({"dw": dw, "dsum": cur - prev_sum, "nominal": p["nominal"], "err": SWAP_RESOLUTION_USD * (1 if first else 2)})
                prev_w, prev_sum, first = p["weight"], cur, False
        ordinary, wednesday = _pooled([i for i in incs if i["dw"] == 1]), _pooled([i for i in incs if i["dw"] == 3])
        w3: dict[str, Any] = {"checkable": ordinary is not None and wednesday is not None}
        if ordinary:
            w3["m_ordinary_night"], w3["band_ordinary"] = ordinary
        if wednesday:
            w3["m_wednesday_x3"], w3["band_wednesday"] = wednesday
        w3["ok"] = True
        if ordinary and wednesday:
            w3["diff"] = wednesday[0] - ordinary[0]
            w3["ok"] = _agree(ordinary[0], ordinary[1], wednesday[0], wednesday[1])
        m_final = final_r["m"]
        clamped = m_final < 0.0
        reasons: list[str] = []
        if final_p["weight"] < min_weight:
            reasons.append(f"the latest snapshot has a cumulative weight {final_p['weight']} < {min_weight}: too wide a rounding band for a FINAL m")
        if not all(c["ok"] for c in checks):
            reasons.append("a snapshot with fewer rollovers is not consistent with the final one beyond the rounding bands")
        if not w3["ok"]:
            reasons.append("the Wednesday x3 night does not agree with an ordinary night beyond the rounding bands")
        if final_r["m_max"] < 0.0:
            reasons.append("m is negative beyond the rounding band (the broker pays more carry than the model)")
        entry |= {"status": "measured", "m_candidate": max(0.0, m_final), "m_raw": m_final, "m_negative_raw": clamped, "m_min": final_r["m_min"],
                  "m_max": final_r["m_max"], "weight_used": final_p["weight"], "measured_at_utc": final_r["measured_at_utc"],
                  "consistency_checks": checks, "weight3_check": w3, "nights": sorted({r["night"] for _, r in used}),
                  "demo_confirmed": not reasons, "reason": "; ".join(reasons) if reasons else f"W >= {min_weight} snapshot, consistent, within bands"}
        entry["m"] = entry["m_candidate"] if not reasons else None
        result[sym] = entry
    if all(v["status"] == "no_rollover" for v in result.values()):
        raise CalibrationError("no long+short pair crossed a rollover; there is nothing to calibrate from yet")
    return result


def m_from_nominal(ref_prices: dict[str, float], nominal: dict[str, tuple[float, float]] | None = None,
                   rates: w1_swap.PolicyRates | None = None, rates_day: str = "2026-11-15") -> dict[str, Any]:
    """The fallback: ``m`` from ``costs.NOMINAL_SWAP`` (points per lot per night, long / short) at a 2026 reference price."""
    table = nominal or cost_model.NOMINAL_SWAP
    out: dict[str, Any] = {}
    for sym, (long_pts, short_pts) in sorted(table.items()):
        if sym not in ref_prices:
            raise CalibrationError(f"{sym}: no reference price")
        scale, price = 10 ** DIGITS[sym], ref_prices[sym]
        rate_long, rate_short = long_pts * DCC / (scale * price), short_pts * DCC / (scale * price)  # annual fractions
        m = -(long_pts + short_pts) * DCC / (2 * scale * price)
        entry: dict[str, Any] = {"m": max(0.0, m), "m_raw": m, "annual_rate_long": rate_long, "annual_rate_short": rate_short,
                                 "ref_price": price, "nominal_swap_points_per_lot_night": [long_pts, short_pts]}
        if rates is not None:
            base, quote = w1_swap.BASE_QUOTE[sym]
            day = date.fromisoformat(rates_day)
            rb = 0.0 if base is None else rates.rate_on(base, day)
            rq = rates.rate_on(quote, day)
            entry |= {"r_base": rb, "r_quote": rq, "implied_m_long": (rb - rq) - rate_long, "implied_m_short": (rq - rb) - rate_short}
        out[sym] = entry
    return out


def spec_export_prices(path: Path) -> dict[str, float]:
    """Mid of the terminal's last quote per symbol from a ``broker_spec`` export (``retrieved_utc,server,company,scope,name,property,value``)."""
    import csv

    bid: dict[str, float] = {}
    ask: dict[str, float] = {}
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row["scope"] == "symbol" and row["property"] == "last_tick_bid":
                bid[row["name"]] = float(row["value"])
            elif row["scope"] == "symbol" and row["property"] == "last_tick_ask":
                ask[row["name"]] = float(row["value"])
    both = sorted(set(bid) & set(ask))
    if not both:
        raise CalibrationError(f"{path.name}: no last_tick_bid / last_tick_ask rows")
    return {s: (bid[s] + ask[s]) / 2.0 for s in both}


def _base_doc(mode: str, status: str, account_type: str, per: dict[str, Any], directions: list[str], measured: list[str],
              rates_sha256: str | None, m: dict[str, float | None]) -> dict[str, Any]:
    return {"schema": SCHEMA, "mode": mode, "status": status, "account_type": account_type, "instruments": sorted(per), "directions": directions,
            "measured_at_utc": measured, "rates_csv_sha256": rates_sha256, "m_unit": "annual fraction (0.0092 = 0.92% a year), >= 0", "m": m,
            "note_not_historical": NOT_HISTORICAL}


def build_demo_output(per_symbol: dict[str, Any], observations: list[Observation], account_type: str, rates_sha256: str | None) -> dict[str, Any]:
    doc = _base_doc("demo_b1", "PRELIMINARY_UNTIL_MERGE", account_type, per_symbol, sorted({o.direction for o in observations}),
                    sorted({utc_iso(o.measured_ms) for o in observations}), rates_sha256, {s: v["m"] for s, v in per_symbol.items()})
    doc["detail"] = per_symbol
    validate_output(doc)
    return doc


def build_fallback_output(per_symbol: dict[str, Any], account_type: str, rates_sha256: str | None, ref_sources: dict[str, str],
                          nominal_source_date: str = "2026-11-15") -> dict[str, Any]:
    doc = _base_doc("nominal_fallback", "PRELIMINARY_NOT_FINAL", account_type, per_symbol, ["long", "short"], [nominal_source_date], rates_sha256,
                    {s: v["m"] for s, v in per_symbol.items()})
    doc |= {"measured_at_note": "date of the terminal swap export behind costs.NOMINAL_SWAP; not a measurement of this run",
            "rates_csv_missing": rates_sha256 is None, "reference_price_sources": ref_sources, "detail": per_symbol}
    validate_output(doc)
    return doc


def merge_outputs(b1: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    """One ``m`` file: B1 where it is CONFIRMED, the nominal fallback elsewhere, with the mode and the reason PER INSTRUMENT."""
    if b1["mode"] != "demo_b1" or fallback["mode"] != "nominal_fallback":
        raise CalibrationError("merge needs a demo_b1 document and a nominal_fallback document")
    if b1["account_type"] != fallback["account_type"]:
        raise CalibrationError(f"account types differ: {b1['account_type']!r} vs {fallback['account_type']!r}")
    details: dict[str, Any] = {}
    m: dict[str, float | None] = {}
    not_final: list[str] = []
    for sym in sorted(fallback["m"]):
        demo = b1["detail"].get(sym)
        fb = fallback["detail"][sym]
        if demo is not None and demo["demo_confirmed"]:
            m[sym] = demo["m"]
            details[sym] = {"m": demo["m"], "mode": "demo_b1", "demo_confirmed": True, "swap_free_observed": False, "reason": demo["reason"],
                            "m_min": demo["m_min"], "m_max": demo["m_max"], "weight_used": demo["weight_used"],
                            "measured_at_utc": demo["measured_at_utc"], "detail": demo}
            continue
        m[sym] = fb["m"]
        if demo is None:
            reason, swap_free = "not measured on the demo account (the instrument was not in the B1 test)", False
        else:
            reason, swap_free = demo["reason"], bool(demo["swap_free_observed"])
            if not swap_free:
                not_final.append(f"{sym}: B1 measured it but it is not confirmed ({reason})")
        details[sym] = {"m": fb["m"], "mode": "nominal_fallback", "demo_confirmed": False, "swap_free_observed": swap_free, "reason": reason,
                        "ref_price": fb["ref_price"], "ref_price_source": fallback.get("reference_price_sources", {}).get(sym), "detail": fb}
    confirmed = [s for s, d in details.items() if d["demo_confirmed"]]
    swap_free_syms = [s for s, d in details.items() if d["swap_free_observed"]]
    if not confirmed and not swap_free_syms:
        not_final.append("B1 confirmed no instrument and observed no swap-free instrument")
    if b1["rates_csv_sha256"] is None or fallback["rates_csv_sha256"] is None:
        not_final.append("the policy-rate table hash is missing in an input")
    elif b1["rates_csv_sha256"] != fallback["rates_csv_sha256"]:
        not_final.append("b1 and fallback were made with different policy-rate tables")
    doc = _base_doc("merged", "FINAL" if not not_final else "PRELIMINARY_NOT_FINAL", b1["account_type"], details,
                    sorted(set(b1["directions"]) | set(fallback["directions"])),
                    sorted(set(b1["measured_at_utc"]) | set(fallback["measured_at_utc"])), b1["rates_csv_sha256"], m)
    doc |= {"instrument_details": details, "not_final_reasons": not_final,
            "inputs": {"b1_status": b1["status"], "fallback_status": fallback["status"], "fallback_rates_csv_sha256": fallback["rates_csv_sha256"]}}
    validate_output(doc)
    return doc


def validate_output(doc: dict[str, Any]) -> None:
    """Refuse a document without account type, instruments, directions, measurement times, rates-hash key or the note; a merged one also
    needs ``mode`` and ``demo_confirmed`` PER INSTRUMENT, and a FINAL one a rates hash."""
    missing = [k for k in REQUIRED if k not in doc]
    empty = [k for k in ("account_type", "instruments", "directions", "measured_at_utc", "note_not_historical", "mode") if k in doc and not doc[k]]
    if missing or empty:
        raise CalibrationError(f"calibration output is incomplete: missing {missing}, empty {empty}")
    if doc["mode"] not in MODES:
        raise CalibrationError(f"unknown mode {doc['mode']!r}")
    if set(doc["m"]) != set(doc["instruments"]):
        raise CalibrationError("m and instruments differ")
    for sym, v in doc["m"].items():
        if v is not None and not v >= 0.0:
            raise CalibrationError(f"m of {sym} is negative")
    if doc["mode"] == "merged":
        det = doc.get("instrument_details") or {}
        bad = [s for s in doc["instruments"] if s not in det or det[s].get("mode") not in INSTRUMENT_MODES or "demo_confirmed" not in det[s]
               or not det[s].get("reason") or det[s].get("m") is None or det[s]["m"] != doc["m"][s]]
        if bad:
            raise CalibrationError(f"merged output: instruments without mode / demo_confirmed / reason / m: {bad}")
        if doc["status"] == "FINAL" and not doc["rates_csv_sha256"]:
            raise CalibrationError("a FINAL m needs the policy-rate table hash")
        if doc["status"] == "FINAL" and doc.get("not_final_reasons"):
            raise CalibrationError("a FINAL m cannot carry not_final_reasons")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
