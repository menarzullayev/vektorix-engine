"""Report for the Stops_Probe expert advisor: which stop-distance rule does the MT5 tester apply?

  stops_probe_report.py PROBE_CSV [--props PROPS_CSV]     analyse a probe run
  stops_probe_report.py --selftest                       generate synthetic data from known rules and check the analysis

Input: ``<name>.probe.csv`` written by ``mql5/Stops_Probe.mq5`` (one row per attempt, methods CHECK / ATTACHED / MODIFY, and
CLOSE bookkeeping rows). An attempt is *accepted* when its retcode is 0 (OrderCheck ok), 10008 or 10009, and *rejected* when it
is 10016 (invalid stops). Any other retcode is counted and printed but never used to fit a rule.

For every stop of a row four distances (integer points, positive = the correct side of the reference) are derived:

  nat    the reference of the probe grid: sell SL from ask, sell TP from bid, buy SL from bid, buy TP from ask
  opp    the other side of the quote
  close  the price a stop is triggered by: ask for a sell, bid for a buy
  open   the price the position is opened at: bid for a sell, ask for a buy

and every candidate rule has the form "a stop is valid when distance >= threshold" (or ``>`` where stated) with the threshold
being a constant c (fitted), the spread, max(stops_level, spread), or m x spread (m fitted); spread is the tick spread or
SYMBOL_SPREAD at that moment. A row is predicted accepted when ALL its stops are valid. The table prints how many rows each
candidate misclassifies; a rule is only reported as fitting when it misclassifies none (fitted parameters come from the same
rows: this is a description of the data, not a validation).
"""

from __future__ import annotations

import argparse
import csv
import io
import random
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

ACCEPT = frozenset({0, 10008, 10009})
INVALID_STOPS = 10016
METHODS = ("CHECK", "ATTACHED", "MODIFY")
FIT_STAGES = frozenset({"GRID", "EXACT", "EXACTQ"})
BASES = ("nat", "opp", "close", "open")
SPREAD_BASES = ("tick", "sym")
SPREAD_KINDS = ("spread", "spread_strict", "maxsl", "maxsl_strict")
M4_VALUES = (2, 4, 6, 8, 10, 12, 16)  # m = m4 / 4: 0.5 .. 4 x spread
LABELS = {("nat", "const", ""): "(a)", ("nat", "spread", "tick"): "(b)", ("opp", "const", ""): "(c)",
          ("nat", "maxsl", "tick"): "(d)"}
HEADER = ("stage,tick_no,time_msc,bid,ask,spread_points,sym_spread,sym_bid,sym_ask,stops_level,side,probed,k,vol,sl,tp,"
          "method,retcode,retcode_text,deal_price,aux")


@dataclass(frozen=True)
class Row:
    stage: str
    tick_no: int
    time_msc: int
    bid: int  # all prices in integer points
    ask: int
    spread: int
    sym_spread: int
    sym_bid: int
    sym_ask: int
    stops_level: int
    side: str
    probed: str
    k: int
    vol: float
    sl: int
    tp: int
    method: str
    retcode: int
    text: str
    aux: str


@dataclass(frozen=True)
class StopD:
    """Distances of one stop, in points, positive = correct side."""

    kind: str
    nat: int
    opp: int
    close: int
    open: int

    def get(self, base: str) -> int:
        return {"nat": self.nat, "opp": self.opp, "close": self.close, "open": self.open}[base]


@dataclass(frozen=True)
class Fit:
    label: str
    name: str
    misclassified: int
    param: str


def _points(text: str) -> tuple[int, int]:
    """(price in integer points, decimals) of a decimal price string."""
    decimals = len(text.split(".")[1]) if "." in text else 0
    return round(float(text) * 10**decimals), decimals


def parse_rows(lines: Iterable[str]) -> list[Row]:
    """Parse probe CSV text; NOTE rows and rows without a method are skipped."""
    rows: list[Row] = []
    for rec in csv.DictReader(lines):
        if rec.get("stage") == "NOTE" or not rec.get("method"):
            continue
        bid, dec = _points(rec["bid"])
        scale = 10**dec

        def pts(key: str, rec: dict[str, str] = rec, scale: int = scale) -> int:
            return round(float(rec[key]) * scale)

        rows.append(Row(
            stage=rec["stage"], tick_no=int(rec["tick_no"]), time_msc=int(rec["time_msc"]), bid=bid, ask=pts("ask"),
            spread=int(rec["spread_points"]), sym_spread=int(rec["sym_spread"]), sym_bid=pts("sym_bid"),
            sym_ask=pts("sym_ask"), stops_level=int(rec["stops_level"]), side=rec["side"], probed=rec["probed"],
            k=int(rec["k"]), vol=float(rec["vol"]), sl=pts("sl"), tp=pts("tp"), method=rec["method"],
            retcode=int(rec["retcode"]), text=rec["retcode_text"], aux=rec["aux"]))
    return rows


def outcome(r: Row) -> bool | None:
    """True accepted, False rejected for invalid stops, None = not usable for fitting."""
    if r.method not in METHODS or r.stage not in FIT_STAGES:
        return None
    if r.aux.startswith(("OPEN_FAILED", "NO_POSITION")):
        return None
    if r.retcode in ACCEPT:
        return True
    if r.retcode == INVALID_STOPS:
        return False
    return None


def stop_distances(r: Row) -> list[StopD]:
    out: list[StopD] = []
    buy = r.side == "BUY"
    for kind, px in (("SL", r.sl), ("TP", r.tp)):
        if px <= 0:
            continue
        sign = (-1 if kind == "SL" else 1) if buy else (1 if kind == "SL" else -1)
        nat_is_ask = (kind == "TP") if buy else (kind == "SL")
        nat_ref, opp_ref = (r.ask, r.bid) if nat_is_ask else (r.bid, r.ask)
        close_ref, open_ref = (r.bid, r.ask) if buy else (r.ask, r.bid)
        out.append(StopD(kind, sign * (px - nat_ref), sign * (px - opp_ref), sign * (px - close_ref),
                         sign * (px - open_ref)))
    return out


@dataclass(frozen=True)
class Item:
    accepted: bool
    stops: tuple[StopD, ...]
    spread: dict[str, int]
    stops_level: int


def items_of(rows: Iterable[Row]) -> list[Item]:
    items: list[Item] = []
    for r in rows:
        o = outcome(r)
        stops = stop_distances(r)
        if o is None or not stops:
            continue
        items.append(Item(o, tuple(stops), {"tick": r.spread, "sym": r.sym_spread}, r.stops_level))
    return items


def _const_fit(items: Sequence[Item], base: str) -> tuple[int, int, int]:
    """(best misclassified, smallest c reaching it, largest c reaching it) for 'distance >= c'."""
    acc = sorted(min(s.get(base) for s in it.stops) for it in items if it.accepted)
    rej = sorted(min(s.get(base) for s in it.stops) for it in items if not it.accepted)
    values = acc + rej
    best, lo, hi = len(items) + 1, 0, 0
    for c in range(min(values), max(values) + 2):
        mis = bisect_left(acc, c) + len(rej) - bisect_left(rej, c)
        if mis < best:
            best, lo, hi = mis, c, c
        elif mis == best:
            hi = c
    return best, lo, hi


def _margin(d: int, sp: int, level: int, kind: str) -> int:
    if kind == "spread":
        return d - sp
    if kind == "spread_strict":
        return d - sp - 1
    if kind == "maxsl":
        return d - max(level, sp)
    return d - max(level, sp) - 1  # maxsl_strict


def _fixed_margin(kind: str) -> Callable[[int, int, int], int]:
    def predict(d: int, sp: int, level: int) -> int:
        return _margin(d, sp, level, kind)

    return predict


def _scaled_margin(m4: int) -> Callable[[int, int, int], int]:
    def predict(d: int, sp: int, level: int) -> int:
        return 4 * d - m4 * sp

    return predict


def _misclassified(items: Sequence[Item], base: str, sb: str, predict: Callable[[int, int, int], int]) -> int:
    bad = 0
    for it in items:
        sp = it.spread[sb]
        ok = min(predict(s.get(base), sp, it.stops_level) for s in it.stops) >= 0
        bad += ok != it.accepted
    return bad


def fit_candidates(items: Sequence[Item]) -> list[Fit]:
    """Misclassified-row count for every candidate rule; sorted best first."""
    fits: list[Fit] = []

    def add(base: str, kind: str, sb: str, mis: int, param: str, text: str) -> None:
        fits.append(Fit(LABELS.get((base, kind, sb), ""), f"{base}: {text}", mis, param))

    for base in BASES:
        mis, lo, hi = _const_fit(items, base)
        add(base, "const", "", mis, f"c={lo}" if lo == hi else f"c in {lo}..{hi}", "distance >= c")
        for sb in SPREAD_BASES:
            for kind in SPREAD_KINDS:
                text = {"spread": f"distance >= {sb}-spread", "spread_strict": f"distance > {sb}-spread",
                        "maxsl": f"distance >= max(stops_level, {sb}-spread)",
                        "maxsl_strict": f"distance > max(stops_level, {sb}-spread)"}[kind]
                bad = _misclassified(items, base, sb, _fixed_margin(kind))
                add(base, kind, sb, bad, "", text)
            scored = [(_misclassified(items, base, sb, _scaled_margin(m4)), m4) for m4 in M4_VALUES]
            best = min(s[0] for s in scored)
            ms = [m4 / 4 for bad, m4 in scored if bad == best]
            add(base, "mspread", sb, best, f"m={ms[0]:g}" if len(ms) == 1 else f"m in {ms[0]:g}..{ms[-1]:g}",
                f"distance >= m x {sb}-spread")
    return sorted(fits, key=lambda f: (f.misclassified, f.name))


def verdict(group: str, rows: Sequence[Row], top: int = 8) -> list[str]:
    items = items_of(rows)
    n_acc = sum(1 for i in items if i.accepted)
    n_rej = len(items) - n_acc
    lines = [f"--- {group}: {len(items)} usable rows ({n_acc} accepted, {n_rej} rejected as invalid stops)"]
    if n_acc == 0 or n_rej == 0:
        lines.append("    cannot identify a rule: "
                     + ("no row was rejected, every candidate would fit trivially" if n_rej == 0 else "no row was accepted"))
        return lines
    fits = fit_candidates(items)
    shown = fits[:top] + [f for f in fits[top:] if f.label]
    for f in shown:
        lines.append(f"    {f.label:>3} misclassified {f.misclassified:6d}  {f.name}  {f.param}".rstrip())
    exact = [f for f in fits if f.misclassified == 0]
    if exact:
        lines.append(f"    RULES FITTING ALL {len(items)} ROWS ({len(exact)}): " + "; ".join(f"{f.name} {f.param}".strip() for f in exact[:6]))
        if len(exact) > 1:
            lines.append("    these agree on every probed row: the data cannot tell them apart")
    else:
        lines.append(f"    NO candidate fits all rows (best misclassifies {fits[0].misclassified}: {fits[0].name} "
                     f"{fits[0].param}); no rule is claimed")
    return lines


def threshold_cell(rej: list[int], acc: list[int]) -> str:
    if not rej and not acc:
        return "-"
    if not rej:
        return f"<={min(acc)}"
    if not acc:
        return f">{max(rej)}"
    r, a = max(rej), min(acc)
    if r >= a:
        return f"MIX({r}/{a})"
    return str(a) if a == r + 1 else f"{r + 1}..{a}"


def threshold_tables(rows: Sequence[Row]) -> list[str]:
    """Per method: spread -> smallest k that is accepted from there on (largest rejected k + 1)."""
    lines: list[str] = []
    cols = [("SELL", "SL"), ("SELL", "TP"), ("BUY", "SL"), ("BUY", "TP")]
    for method in METHODS:
        cell: dict[tuple[int, str, str], tuple[list[int], list[int]]] = defaultdict(lambda: ([], []))
        for r in rows:
            o = outcome(r)
            if r.method != method or o is None or r.probed not in ("SL", "TP"):
                continue
            cell[(r.spread, r.side, r.probed)][0 if not o else 1].append(r.k)
        spreads = sorted({key[0] for key in cell})
        lines.append(f"--- {method}: threshold k by tick spread (k = distance of the probed level from its natural "
                     "reference; cell = first k accepted from there on; 'a..b' = rejected below a, accepted from b)")
        if not spreads:
            lines.append("    no rows")
            continue
        lines.append("    spread  " + "  ".join(f"{s + ' ' + p:>12}" for s, p in cols) + "   thr-spread (SELL SL)")
        for sp in spreads:
            cells = [threshold_cell(*cell.get((sp, s, p), ([], []))) for s, p in cols]
            first = cells[0]
            diff = str(int(first) - sp) if first.lstrip("-").isdigit() else "?"
            lines.append(f"    {sp:6d}  " + "  ".join(f"{c:>12}" for c in cells) + f"   {diff:>8}")
    return lines


def compare_methods(rows: Sequence[Row]) -> list[str]:
    """Same attempt (same tick, same levels): does CHECK / ATTACHED / MODIFY give the same answer?"""
    by_key: dict[tuple[str, int, str, str, int, float, int, int], dict[str, bool]] = defaultdict(dict)
    for r in rows:
        o = outcome(r)
        if o is not None:
            by_key[(r.stage, r.tick_no, r.side, r.probed, r.k, r.vol, r.sl, r.tp)][r.method] = o
    lines: list[str] = []
    for a, b in (("CHECK", "ATTACHED"), ("ATTACHED", "MODIFY"), ("CHECK", "MODIFY")):
        both = [(key, m) for key, m in by_key.items() if a in m and b in m]
        diff = [(key, m) for key, m in both if m[a] != m[b]]
        lines.append(f"{a} vs {b}: {len(both)} attempts with both outcomes, {len(diff)} differ")
        for key, m in diff[:4]:
            lines.append(f"    e.g. tick {key[1]} {key[2]} {key[3]} k={key[4]} vol={key[5]:g}: {a}={'ok' if m[a] else 'REJECT'}"
                         f" {b}={'ok' if m[b] else 'REJECT'}")
    return lines


def exact_section(rows: Sequence[Row]) -> list[str]:
    ex = [r for r in rows if r.stage == "EXACT" and r.method in METHODS]
    if not ex:
        return ["no EXACT rows: the failing quote was not reached in this run"]
    r0 = ex[0]
    lines = [f"exact stage ran on time_msc {r0.time_msc}, bid {r0.bid}, ask {r0.ask} (points), spread {r0.spread}, "
             f"SYMBOL_SPREAD {r0.sym_spread}, stops_level {r0.stops_level}"]
    for vol in sorted({r.vol for r in ex}):
        for method in METHODS:
            sel = sorted((r for r in ex if r.vol == vol and r.method == method), key=lambda r: r.k)
            if not sel:
                continue
            cells = " ".join(f"{r.k}:{'ok' if r.retcode in ACCEPT else r.retcode}" for r in sel)
            lines.append(f"    vol {vol:g} {method:8s} SL offset k from ask -> {cells}")
    return lines


def quality_section(rows: Sequence[Row]) -> list[str]:
    lines = [f"rows {len(rows)}: stages {dict(Counter(r.stage for r in rows))}"]
    for method in (*METHODS, "CLOSE"):
        codes = Counter((r.retcode, r.text) for r in rows if r.method == method)
        if codes:
            lines.append(f"  {method}: " + "; ".join(f"{c} '{t}' x{n}" for (c, t), n in sorted(codes.items())))
    odd = Counter(r.retcode for r in rows if r.method in METHODS and outcome(r) is None and not r.aux.startswith("OPEN_FAILED"))
    if odd:
        lines.append(f"  WARNING rows with other retcodes (excluded from fitting): {dict(odd)}")
    seen = {r.spread for r in rows if r.stage == "GRID"}
    if seen:
        lines.append(f"  grid spreads covered: {len(seen)} values, {min(seen)}..{max(seen)} points; "
                     f"stops_level {sorted({r.stops_level for r in rows})}")
    qd = sum(1 for r in rows if (r.sym_bid, r.sym_ask) != (r.bid, r.ask))
    sd = sum(1 for r in rows if r.sym_spread != r.spread)
    lines.append(f"  rows where SYMBOL_BID/ASK differ from the tick: {qd}; where SYMBOL_SPREAD differs from the tick spread: {sd}")
    return lines


def analyse(rows: Sequence[Row]) -> list[str]:
    out = ["== data quality", *quality_section(rows), "", "== exact failing quote", *exact_section(rows), "",
           "== outcome of the same attempt by method", *compare_methods(rows), "", "== threshold tables",
           *threshold_tables(rows), "", "== candidate rules (misclassified rows; 'ALL' pools the three methods)"]
    groups: list[tuple[str, list[Row]]] = [("ALL methods", [r for r in rows if r.method in METHODS])]
    groups += [(m, [r for r in rows if r.method == m]) for m in METHODS]
    for name, grp in groups:
        out += verdict(name, grp)
    return out


# ----------------------------------------------------------------------------------------------------------------- self-test
RULES: dict[str, Callable[[int, int, int, int], bool]] = {
    # name -> valid(nat, opp, spread, stops_level) for ONE stop
    "nat >= 4 points": lambda nat, opp, sp, lv: nat >= 4,
    "nat >= spread": lambda nat, opp, sp, lv: nat >= sp,
    "opp >= 21 points": lambda nat, opp, sp, lv: opp >= 21,
    "nat >= max(stops_level, spread)": lambda nat, opp, sp, lv: nat >= max(lv, sp),
}


def synth_csv(rule: Callable[[int, int, int, int], bool], stops_level: int = 0, spreads: Sequence[int] = tuple(range(6, 31)),
              modify_permissive: bool = True, seed: int = 7) -> str:
    """CSV text in the EA's format, outcomes taken from ``rule`` (CHECK = ATTACHED; MODIFY always ok when permissive)."""
    rng = random.Random(seed)
    out = io.StringIO()
    out.write(HEADER + "\n")
    tick = 0
    for sp in spreads:
        for side in ("SELL", "BUY"):
            for probed in ("SL", "TP"):
                for k in [*range(-2, 2 * sp + 6), 100, 250, 499]:
                    tick += 1
                    bid = 113000 + rng.randrange(0, 400)
                    ask = bid + sp
                    far = 500
                    if side == "SELL":
                        sl = ask + (k if probed == "SL" else far)
                        tp = bid - (k if probed == "TP" else far)
                    else:
                        sl = bid - (k if probed == "SL" else far)
                        tp = ask + (k if probed == "TP" else far)
                    valid = True
                    for kind, px in (("SL", sl), ("TP", tp)):
                        sign = (-1 if kind == "SL" else 1) if side == "BUY" else (1 if kind == "SL" else -1)
                        nat_is_ask = (kind == "TP") if side == "BUY" else (kind == "SL")
                        nat_ref, opp_ref = (ask, bid) if nat_is_ask else (bid, ask)
                        valid = valid and rule(sign * (px - nat_ref), sign * (px - opp_ref), sp, stops_level)
                    for method in METHODS:
                        ok = valid or (method == "MODIFY" and modify_permissive)
                        code, text = (0 if method == "CHECK" else 10009, "Done") if ok else (10016, "Invalid stops")
                        out.write(f"GRID,{tick},{1549860000000 + tick},{bid / 1e5:.5f},{ask / 1e5:.5f},{sp},{sp},{bid / 1e5:.5f},"
                                  f"{ask / 1e5:.5f},{stops_level},{side},{probed},{k},0.01,{sl / 1e5:.5f},{tp / 1e5:.5f},"
                                  f"{method},{code},{text},0.00000,x\n")
    return out.getvalue()


def selftest() -> int:
    failures = 0
    for name, rule in RULES.items():
        lv = 10 if "stops_level" in name else 0
        rows = parse_rows(synth_csv(rule, stops_level=lv).splitlines())
        att = [r for r in rows if r.method == "ATTACHED"]
        fits = fit_candidates(items_of(att))
        exact = [f for f in fits if f.misclassified == 0]
        wrong = [f for f in fits if f.misclassified == 0 and not _is_truth(name, f)]
        print(f"rule '{name}': {len(att)} ATTACHED rows, zero-misclassification candidates:")
        for f in exact:
            print(f"    {f.label:>3} {f.name} {f.param}")
        truth = [f for f in exact if _is_truth(name, f)]
        ok = bool(truth) and not wrong
        print(f"    recovered the true rule: {bool(truth)}; accepted a rule that is not equivalent on these rows: {bool(wrong)}"
              f" -> {'PASS' if ok else 'FAIL'}")
        failures += not ok
    return failures


def _is_truth(rule_name: str, f: Fit) -> bool:
    """Candidates that are the planted rule (or the same rule written with another threshold form)."""
    table = {
        "nat >= 4 points": ("nat: distance >= c",),
        "nat >= spread": ("nat: distance >= tick-spread", "nat: distance >= sym-spread", "nat: distance >= m x tick-spread",
                          "nat: distance >= m x sym-spread", "nat: distance >= max(stops_level, tick-spread)",
                          "nat: distance >= max(stops_level, sym-spread)"),
        "opp >= 21 points": ("opp: distance >= c",),
        "nat >= max(stops_level, spread)": ("nat: distance >= max(stops_level, tick-spread)",
                                            "nat: distance >= max(stops_level, sym-spread)"),
    }
    if f.name in table[rule_name]:
        return True
    # opp = nat + spread for every stop, so "opp >= 2 x spread" is the same rule as "nat >= spread" (not a wrong answer)
    return rule_name == "nat >= spread" and f.name.startswith("opp: distance >= m x") and f.param == "m=2"


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", nargs="?", type=Path, help="<name>.probe.csv written by Stops_Probe")
    ap.add_argument("--props", type=Path, help="<name>.probe.props.csv (default: next to the csv)")
    ap.add_argument("--selftest", action="store_true", help="check the analysis on synthetic data from known rules")
    args = ap.parse_args(argv)
    if args.selftest:
        return 1 if selftest() else 0
    if args.csv is None:
        ap.error("PROBE_CSV is required (or --selftest)")
    props = args.props or args.csv.with_name(args.csv.name.replace(".probe.csv", ".probe.props.csv"))
    if props.exists():
        print("== symbol / account properties (" + props.name + ")")
        for line in props.read_text(encoding="ascii", errors="replace").splitlines()[1:]:
            print("   ", line.replace(",", " = ", 1))
        print()
    rows = parse_rows(args.csv.read_text(encoding="ascii", errors="replace").splitlines())
    print("\n".join(analyse(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
