"""Calibrate the W1 broker margin ``m`` (annual fraction per instrument): B1 demo measurement, nominal fallback, and their merge.

  calibrate_w1.py b1 --account-type "Exness demo, Pro terms" --open OPEN.csv --snapshot SNAP.csv [--snapshot SNAP2.csv ...]
                     --rates policy_rates.csv [--min-weight 5] --out b1.json
  calibrate_w1.py fallback --account-type "Exness demo, Pro terms" [--spec-export SPEC.csv] [--open OPEN.csv] [--ref-price SYMBOL=price ...]
                     --rates policy_rates.csv --out fallback.json
  calibrate_w1.py merge --b1 b1.json --fallback fallback.json --out m.json

``--out`` is mandatory (a calibration never overwrites a default file). The swap-test files are in
``<PROJECT_ROOT>/mt5/terminal/MQL5/Files/swaptest/`` (``open_*.csv``, ``snapshot_*.csv``).

``b1``: reads ONLY the ``mql5/SwapTest.mq5`` outputs given (columns ``server_time,kind,a,b,c,d,e,f``; INFO row = server clock and ``gmt=``
stamp, OPEN rows = fill prices, POSITION rows = open time, volume and the CUMULATIVE ``swap=``). It never reads the account file of the
swap test, a password file or a log with account data. A FINAL ``m`` needs a snapshot with a cumulative rollover weight of at least
``--min-weight`` (5 = Monday + Tuesday + Wednesday x3, the 19 November snapshot); snapshots with fewer rollovers only check consistency;
the x3 night is checked against an ordinary night; a swap-free account gives ``m = null``. Every instrument gets its rounding band
(``m_min``/``m_max``, 0.01 USD swap resolution).
``fallback``: ``m`` from ``costs.NOMINAL_SWAP`` (points per lot per night, 2026-11-15 export) at 2026 reference prices. Precedence of the
reference price: ``--ref-price`` > ``--spec-export`` (the terminal's last quote of the same day as the swap table) > ``--open``.
``merge``: one file for the run: per instrument ``{m, mode, demo_confirmed, reason}``; FINAL only when B1 gave an answer for every
instrument it measured. ``family_trial_run.py --w1-m-file`` reads it directly.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vektorix.backtest import w1_calibration as wc
from vektorix.backtest import w1_swap


def _rates(path: str | None) -> tuple[w1_swap.PolicyRates | None, str | None]:
    if not path or not Path(path).is_file():
        return None, None
    rates = w1_swap.PolicyRates.from_csv(Path(path))
    return rates, rates.sha256


def cmd_b1(a: argparse.Namespace) -> dict[str, object]:
    obs = wc.observations_from_files(Path(a.open), [Path(p) for p in a.snapshot])
    per = wc.m_from_observations(obs, a.min_weight)
    _, sha = _rates(a.rates)
    return wc.build_demo_output(per, obs, a.account_type, sha)


def cmd_fallback(a: argparse.Namespace) -> dict[str, object]:
    prices: dict[str, float] = {}
    sources: dict[str, str] = {}
    if a.open:
        info = wc.parse_swaptest_csv(Path(a.open))
        for sym in sorted({o["symbol"] for o in info["opens"]}):
            quotes = [o["price"] for o in info["opens"] if o["symbol"] == sym]
            prices[sym] = sum(quotes) / len(quotes)
            sources[sym] = f"mean of the fill prices in {Path(a.open).name}"
    if a.spec_export:
        for sym, px in wc.spec_export_prices(Path(a.spec_export)).items():
            prices[sym] = px
            sources[sym] = f"mid of the terminal's last quote in {Path(a.spec_export).name}"
    for sym, val in w1_swap.parse_m_args(a.ref_price or []).items():  # SYMBOL=price has the same shape as SYMBOL=m
        prices[sym] = val
        sources[sym] = "ASSUMPTION: --ref-price given on the command line"
    rates, sha = _rates(a.rates)
    per = wc.m_from_nominal(prices, rates=rates)
    return wc.build_fallback_output(per, a.account_type, sha, sources)


def cmd_merge(a: argparse.Namespace) -> dict[str, object]:
    b1 = json.loads(Path(a.b1).read_text(encoding="utf-8"))
    fb = json.loads(Path(a.fallback).read_text(encoding="utf-8"))
    doc = wc.merge_outputs(b1, fb)
    doc["inputs"] |= {"b1_file": Path(a.b1).name, "b1_sha256": wc.file_sha256(Path(a.b1)), "fallback_file": Path(a.fallback).name,
                      "fallback_sha256": wc.file_sha256(Path(a.fallback))}
    return doc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("b1", "fallback"):
        p = sub.add_parser(name)
        p.add_argument("--account-type", required=True, help="e.g. 'Exness demo, Pro terms' (never an account number)")
        p.add_argument("--rates", default=None)
        p.add_argument("--out", required=True)
        p.add_argument("--open", default=None, required=name == "b1")
    b1 = sub.choices["b1"]
    b1.add_argument("--snapshot", action="append", required=True)
    b1.add_argument("--min-weight", type=int, default=wc.MIN_FINAL_WEIGHT)
    fb = sub.choices["fallback"]
    fb.add_argument("--ref-price", action="append", default=None)
    fb.add_argument("--spec-export", default=None)
    mg = sub.add_parser("merge")
    mg.add_argument("--b1", required=True)
    mg.add_argument("--fallback", required=True)
    mg.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    doc = {"b1": cmd_b1, "fallback": cmd_fallback, "merge": cmd_merge}[a.cmd](a)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    shown = ", ".join(f"{k}={v}" for k, v in sorted(doc["m"].items()))  # type: ignore[attr-defined]
    print(f"{doc['mode']} {doc['status']}: {shown} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
