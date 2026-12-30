"""Gaps catalogue v3 (D-104): split ``SOURCE_TRUNCATION`` out of ``WEEKEND``. A pure transformation of a parsed catalogue.

Catalogue v2 (``scripts/exness_gaps.py``) calls every gap from a Friday to the weekend reopening ``WEEKEND``. In tier B
some of those Friday gaps start up to two hours BEFORE the broker's weekly close while the other instruments of the
same source keep ticking (F2_DATA_DEFECT_FORENSICS): the monthly file of ONE instrument was cut. v3 renames such a
record ``SOURCE_TRUNCATION``; nothing else changes (same records, same bounds, same order).

Rule (fixed before any IS record was looked at). A record ``g`` of symbol ``S`` becomes ``SOURCE_TRUNCATION`` iff

1. ``g.kind == "WEEKEND"`` and ``g.start_ms < until_ms`` (records at or after ``until_ms`` are copied untouched and
   never examined: the OOS / hold-out guard);
2. the UTC date of ``g.start_ms`` is a Friday and ``close - g.start_ms > margin_ms`` (30 minutes), ``close`` being the
   scheduled close of ``S`` that Friday (``f2_windows.scheduled_close_ms``: broker schedule + US early-close calendar);
3. at least one OTHER symbol of the catalogue was still trading at ``p = g.start_ms + margin_ms``: no record of that
   symbol (any kind) has ``start_ms < p < end_ms``, and that symbol's data cover ``p`` (``first_ms <= p <= last_ms``).

When 1 and 2 hold but 3 does not (every instrument stopped early together) the record stays ``WEEKEND`` and is listed
as ``early_friday_all_symbols`` in the audit: that is evidence about the historical broker schedule, not a truncation.

``data_policy`` treats ``SOURCE_TRUNCATION`` exactly like ``SOURCE_GAP``. With a v2 catalogue there is no such record,
so every earlier result is reproduced unchanged.
"""

from __future__ import annotations

import copy
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from typing import Any

KIND_WEEKEND = "WEEKEND"
KIND_SOURCE_TRUNCATION = "SOURCE_TRUNCATION"
MARGIN_MS = 30 * 60_000
CATALOG_VERSION = 3
CATALOG_MINOR = 1  # v3.1 (D-105): Good Friday / year-end calendar via scheduled_close, manual overrides below

#: D-105 manual reclassifications, each with its evidence. ``(symbol, Friday)`` -> new kind. Applied only to a WEEKEND
#: record that starts on that UTC Friday before ``until_ms``.
MANUAL_OVERRIDES: dict[tuple[str, str], tuple[str, str]] = {
    (sym, "2018-10-26"): ("SOURCE_GAP", "IS census: all three instruments stopped 18:35-19:02 UTC, 2 hours before the "
                                         "weekly close; no scheduled closure in the calendar")
    for sym in ("EURUSD", "GBPUSD", "XAUUSD")
}


def _utc_date(ms: int) -> date:
    return datetime.fromtimestamp(ms / 1000, tz=UTC).date()


class _Coverage:
    """Per-symbol gap intervals sorted by start, for 'was this symbol trading at instant p' queries."""

    def __init__(self, gaps: list[Mapping[str, Any]], span: Mapping[str, tuple[int, int]]) -> None:
        by: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for g in gaps:
            by[g["symbol"]].append((int(g["start_ms"]), int(g["end_ms"])))
        self.starts = {s: [a for a, _ in sorted(v)] for s, v in by.items()}
        self.ends = {s: [b for _, b in sorted(v)] for s, v in by.items()}
        self.span = dict(span)

    def trading_at(self, symbol: str, p: int) -> bool:
        first, last = self.span.get(symbol, (1, 0))
        if not first <= p <= last:
            return False
        starts, ends = self.starts.get(symbol, []), self.ends.get(symbol, [])
        i = bisect_left(starts, p) - 1  # the last record starting strictly before p
        # records do not overlap within one symbol (consecutive ticks), so only record i can contain p
        return not (i >= 0 and ends[i] > p)


def symbol_spans(catalog: Mapping[str, Any]) -> dict[str, tuple[int, int]]:
    """``(first_ms, last_ms)`` per symbol, from the catalogue's ``spans`` block or, failing that, its records."""
    if "spans" in catalog:
        return {s: (int(v[0]), int(v[1])) for s, v in catalog["spans"].items()}
    out: dict[str, tuple[int, int]] = {}
    for g in catalog["gaps"]:
        a, b = int(g["start_ms"]), int(g["end_ms"])
        lo, hi = out.get(g["symbol"], (a, b))
        out[g["symbol"]] = (min(lo, a), max(hi, b))
    return out


def reclassify(catalog: Mapping[str, Any], until_ms: int, scheduled_close: Callable[[date, str], int | None],
               margin_ms: int = MARGIN_MS) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(catalog_v3, audit)``; the input is not modified."""
    gaps = catalog["gaps"]
    cov = _Coverage(gaps, symbol_spans(catalog))
    symbols = sorted({g["symbol"] for g in gaps})
    out = copy.deepcopy(dict(catalog))
    changed: list[dict[str, Any]] = []
    all_early: list[dict[str, Any]] = []
    overridden: list[dict[str, Any]] = []
    examined = 0
    for i, g in enumerate(gaps):
        start = int(g["start_ms"])
        if start >= until_ms:
            continue
        examined += 1
        if g["kind"] != KIND_WEEKEND:
            continue
        d = _utc_date(start)
        if d.weekday() != 4:
            continue
        manual = MANUAL_OVERRIDES.get((g["symbol"], d.isoformat()))
        if manual is not None:
            out["gaps"][i] = {**g, "kind": manual[0]}
            overridden.append({"symbol": g["symbol"], "friday": d.isoformat(), "start_ms": start, "end_ms": int(g["end_ms"]),
                               "kind": manual[0], "evidence": manual[1]})
            continue
        close = scheduled_close(d, g["symbol"])
        if close is None or close - start <= margin_ms:
            continue
        p = start + margin_ms
        others = [s for s in symbols if s != g["symbol"] and cov.trading_at(s, p)]
        row = {"symbol": g["symbol"], "friday": d.isoformat(), "start_ms": start, "end_ms": int(g["end_ms"]),
               "minutes_before_close": round((close - start) / 60_000, 1)}
        if others:
            out["gaps"][i] = {**g, "kind": KIND_SOURCE_TRUNCATION}
            changed.append({**row, "trading_elsewhere": others})
        else:
            all_early.append(row)
    by_kind = Counter(g["kind"] for g in out["gaps"])
    by_symbol_kind: dict[str, Counter[str]] = defaultdict(Counter)
    for g in out["gaps"]:
        by_symbol_kind[g["symbol"]][g["kind"]] += 1
    out.update({
        "catalog_version": CATALOG_VERSION,
        "catalog_minor": CATALOG_MINOR,
        "catalog_note": ("v3 (D-104) renames WEEKEND records that start more than 30 minutes before the scheduled Friday "
                         "close while another instrument keeps trading to SOURCE_TRUNCATION; records at or after "
                         f"until_ms={until_ms} are copied from v2 unexamined"),
        "derived_from_version": catalog.get("catalog_version"),
        "truncation_until_ms": until_ms,
        "by_kind": dict(by_kind),
        "by_symbol_kind": {s: dict(c) for s, c in by_symbol_kind.items()},
        "gaps_total": len(out["gaps"]),
    })
    audit = {"records_total": len(gaps), "records_examined": examined, "renamed": changed,
             "early_friday_all_symbols": all_early, "manual_overrides": overridden,
             "renamed_by_symbol": dict(Counter(r["symbol"] for r in changed))}
    return out, audit
