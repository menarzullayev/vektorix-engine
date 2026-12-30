"""Run the nine frozen trials. DO NOT run on real data before the auditor's go-ahead (see docs/crypto/CRYPTO_VOL_BREAKOUT_PREREG.md).

  python scripts/crypto/run_trials.py --phase is  --out <dir> [--jobs 4]
  python scripts/crypto/run_trials.py --phase oos --trials A,B --is-dir <IS dir> --out <dir2> [--jobs 4]

``is``: all 9 trials on the in-sample window as ONE continuous account, cost x1.0, {BTCUSDT, ETHUSDT} x {$50, $100} x
{capped, flagged}; ranks by the pre-registered rule (8a.2) and prints the two finalists.
``oos``: only the named trials; the gate runs are ONE continuous account over the whole OOS window (a 20 % halt fails the
trial); the seven blocks are diagnostics (per-block PF of the continuous trades, plus a fresh-start-per-block run that never
decides anything). Only IS finalists are accepted, Sharpes come from the IS folder (sha256-checked); each (trial, data period) opens OOS ONCE (``oos_opened.json`` in ``RESULTS_ROOT``). Writes ``results.json``
(full trade journal at cost x1.0) and ``report.md`` (the mandatory $50 / $100 table). Progress and ETA are printed per run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from vektorix.backtest.crypto_breakout import (
    IS_WINDOW,
    OOS_BLOCKS,
    TRIALS,
    SymbolData,
    evaluate_trials,
    load_symbol,
    sharpe_of,
    summary,
)
from vektorix.backtest.walk_forward import Block, by_period, demo_gate

PARQUET = os.environ.get(
    "CRYPTO_PARQUET", r"<PROJECT_ROOT>\data\crypto_binance_um\parquet"
)
RESULTS_ROOT = Path(
    os.environ.get("CRYPTO_RESULTS", r"<PROJECT_ROOT>\data\crypto_binance_um\results")
)
SYMBOLS = ("BTCUSDT", "ETHUSDT")
BALANCES = (50.0, 100.0)
VIEWS = ("capped", "flagged")
SENS = {
    "base": {},
    "taker0.04": {"taker_fee": 0.0004, "maker_fee": 0.00016},
    "taker0.06": {"taker_fee": 0.0006, "maker_fee": 0.00024},
    "slip1bps": {"slip_bps": 1.0},
    "slip4bps": {"slip_bps": 4.0},
}
_DATA: dict[str, SymbolData] = {}


def _init() -> None:
    for s in SYMBOLS:
        _DATA[s] = load_symbol(s, PARQUET)


def _pf_by_block(result, kind: str) -> list[tuple[str, int, float | None, float]]:
    """Diagnostic only: the continuous OOS run cut into the seven registered blocks (``walk_forward.by_period``)."""
    if kind != "continuous":
        return []
    blocks = [Block(*b) for b in OOS_BLOCKS]
    return [(p.label, p.trades, p.profit_factor, p.max_dd) for p in by_period(result.base, blocks)]


def _job(spec: dict) -> dict:
    p = next(t for t in TRIALS if t.name == spec["trial"])
    blocks = [Block(*b) for b in spec["blocks"]]
    res, _ = evaluate_trials(
        [_DATA[s] for s in spec["symbols"]],
        [p],
        blocks,
        start_balance=spec["balance"],
        view=spec["view"],
        cost_mults=tuple(spec["cost_mults"]),
        cost_kw=spec["cost_kw"],
        trial_sharpes=spec.get("trial_sharpes"),
    )
    r = res[p.name]
    out = {
        "spec": spec,
        "by_cost": {},
        "sharpe_daily": sharpe_of(r),
        "dsr": r.dsr,
        "halted": r.base.halted,
        "gate": demo_gate(r) if spec.get("trial_sharpes") else None,
    }
    for c, cr in r.by_cost.items():
        out["by_cost"][str(c)] = summary(cr.trades, cr.daily_returns, spec["balance"], cr.max_dd)
    out["daily_returns"] = list(r.base.daily_returns)
    out["trades"] = [dict(t) for t in r.base.trades]  # full journal at cost x1.0
    out["pf_by_block"] = _pf_by_block(r, spec["kind"])
    return out


def _run(jobs: list[dict], n_workers: int, out: Path) -> list[dict]:
    t0, done, results = time.monotonic(), 0, []
    with ProcessPoolExecutor(n_workers, initializer=_init) as ex:
        futs = [ex.submit(_job, j) for j in jobs]
        for f in as_completed(futs):
            results.append(f.result())
            done += 1
            el = time.monotonic() - t0
            eta = el / done * (len(jobs) - done)
            print(
                f"Progress: {done}/{len(jobs)} ({100 * done / len(jobs):.1f}%) elapsed {el:.0f}s ETA {eta:.0f}s",
                flush=True,
            )
    (out / "results.json").write_text(json.dumps(results, indent=1, default=str))
    return results


ROWS = (
    ("Net Profit (USD)", "net_usd", "{:.2f}"),
    ("Net Profit (%)", "net_pct", "{:.1f}"),
    ("Daily return avg (%)", "daily_avg_pct", "{:.3f}"),
    ("Weekly (from daily avg, compounded, %)", "weekly_pct", "{:.2f}"),
    ("Monthly (from daily avg, compounded, %)", "monthly_pct", "{:.2f}"),
    ("Win Rate (%)", "win_rate_pct", "{:.1f}"),
    ("Profit Factor", "profit_factor", "{:.2f}"),
    ("Max Drawdown (%)", "max_dd_pct", "{:.1f}"),
    ("Sharpe (annual)", "sharpe_annual", "{:.2f}"),
    ("Recovery Factor", "recovery_factor", "{:.2f}"),
    ("Expectancy (USD)", "expectancy_usd", "{:.3f}"),
    ("Total Trades", "trades", "{:d}"),
    ("Avg Trade Duration (h)", "avg_duration_h", "{:.1f}"),
    ("Commission (USD)", "fees_usd", "{:.2f}"),
    ("Slippage (USD)", "slippage_usd", "{:.2f}"),
    ("Funding paid (USD)", "funding_usd", "{:.2f}"),
)


def _fmt(v: object, f: str) -> str:
    return "n/a" if v is None else f.format(v)


def _report(results: list[dict]) -> str:
    """Mandatory $50 / $100 table per (trial, symbol, view) from the CONTINUOUS OOS account."""
    lines = ["# OOS report (one continuous account per column; cost x1.0 unless stated)\n"]
    cont = [r for r in results if r["spec"]["kind"] == "continuous" and r["spec"]["sens"] == "base"]
    for n in sorted({r["spec"]["trial"] for r in cont}):
        for sym in SYMBOLS:
            for v in VIEWS:
                col = {
                    r["spec"]["balance"]: r
                    for r in cont
                    if r["spec"]["trial"] == n
                    and r["spec"]["symbols"] == [sym]
                    and r["spec"]["view"] == v
                }
                lines += [
                    f"## {n} | {sym} | view {v}\n",
                    "| Ko'rsatkich | $50 depozit | $100 depozit |",
                    "| :--- | :--- | :--- |",
                ]
                for label, key, f in ROWS:
                    cells = " | ".join(_fmt(col[b]["by_cost"]["1.0"][key], f) for b in BALANCES)
                    lines.append(f"| {label} | {cells} |")
                for b in BALANCES:
                    r = col[b]
                    x = r["by_cost"]["1.25"]
                    lines.append(
                        f"\n${b:.0f}: halted={r['halted']}, DSR={_fmt(r['dsr'], '{:.3f}')}, "
                        f"net at cost x1.25={x['net_usd']:.2f} USD, gate={r['gate']}"
                    )
                    blocks = ", ".join(
                        f"{lb}: {_fmt(pf, '{:.2f}')} ({k})" for lb, k, pf, _dd in r["pf_by_block"]
                    )
                    lines.append(f"PF by block (diagnostic; trades): {blocks}")
                lines.append("")
    return "\n".join(lines)


def _rank_is(results: list[dict], names: list[str]) -> tuple[dict, list[str], list[float]]:
    rank, sharpes = {}, []
    for n in names:
        rows = [
            r
            for r in results
            if r["spec"]["trial"] == n
            and r["spec"]["balance"] == 100.0
            and r["spec"]["view"] == "capped"
        ]
        pct = [r["by_cost"]["1.0"]["net_pct"] for r in rows]
        trades = [t for r in rows for t in r["trades"]]
        win = sum(t["net_usd"] for t in trades if t["net_usd"] > 0)
        loss = -sum(t["net_usd"] for t in trades if t["net_usd"] < 0)
        rank[n] = {"mean_net_pct": sum(pct) / len(pct), "pooled_pf": win / loss if loss else None}
        sharpes.append(sum(r["sharpe_daily"] for r in rows) / len(rows))
    elig = sorted(
        (n for n in names if (rank[n]["pooled_pf"] or 0) >= 1.0),
        key=lambda n: -rank[n]["mean_net_pct"],
    )
    return rank, elig[:2], sharpes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=("is", "oos"), required=True)
    ap.add_argument("--trials", default="")
    ap.add_argument("--is-dir", default="", help="output folder of the IS phase (required for oos)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.phase == "is":
        names = [t.name for t in TRIALS]
        one = [["IS", *IS_WINDOW]]
        jobs = [
            {
                "trial": n,
                "symbols": [s],
                "balance": b,
                "view": v,
                "cost_mults": [1.0],
                "cost_kw": {},
                "blocks": one,
                "kind": "is",
            }
            for n in names
            for s in SYMBOLS
            for b in BALANCES
            for v in VIEWS
        ]
    else:
        names = [n for n in a.trials.split(",") if n]
        if not a.is_dir:
            sys.exit("--is-dir is required for the oos phase")
        isd = Path(a.is_dir)
        rank = json.loads((isd / "is_rank.json").read_text())
        tracked = json.loads(
            (Path(__file__).parents[2] / "docs" / "crypto" / "IS_HASHES.json").read_text()
        )["files"]
        for fn in (
            "is_rank.json",
            "is_sharpes.json",
        ):  # the hashes committed to git bind the OOS to this exact IS result
            if hashlib.sha256((isd / fn).read_bytes()).hexdigest() != tracked[fn]:
                sys.exit(f"{fn} does not match docs/crypto/IS_HASHES.json: refused")
        sharpes_file = isd / "is_sharpes.json"
        if hashlib.sha256(sharpes_file.read_bytes()).hexdigest() != rank["is_sharpes_sha256"]:
            sys.exit("is_sharpes.json does not match the sha256 recorded by the IS phase: refused")
        if not names or not set(names) <= set(rank["finalists"]):
            sys.exit(f"--trials must be finalists chosen by the IS phase: {rank['finalists']}")
        sh = json.loads(sharpes_file.read_text())  # the nine IS Sharpes
        period = f"{OOS_BLOCKS[0][1]}..{OOS_BLOCKS[-1][2]}"
        lock = RESULTS_ROOT / "oos_opened.json"  # keyed by (trial, data period), not by folder
        opened = json.loads(lock.read_text()) if lock.exists() else []
        keys = [f"{n}|{period}" for n in names]
        if set(keys) & set(opened):
            sys.exit(
                f"OOS already opened for {sorted(set(keys) & set(opened))}: refused (pre-registration: once per trial)"
            )
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(json.dumps(opened + keys))
        whole = [["OOS", OOS_BLOCKS[0][1], OOS_BLOCKS[-1][2]]]  # ONE continuous account: the gate
        jobs = [
            {
                "trial": n,
                "symbols": [s],
                "balance": b,
                "view": v,
                "cost_mults": [1.0, 1.25, 1.5] if k == "base" else [1.0],
                "cost_kw": kw,
                "blocks": whole,
                "trial_sharpes": sh,
                "sens": k,
                "kind": "continuous",
            }
            for n in names
            for s in SYMBOLS
            for b in BALANCES
            for v in VIEWS
            for k, kw in SENS.items()
        ]
        jobs += [  # diagnostics: every block restarts from the start balance; never decides
            {
                "trial": n,
                "symbols": [s],
                "balance": b,
                "view": v,
                "cost_mults": [1.0],
                "cost_kw": {},
                "blocks": [list(x) for x in OOS_BLOCKS],
                "sens": "base",
                "kind": "fresh_blocks_diagnostic",
            }
            for n in names
            for s in SYMBOLS
            for b in BALANCES
            for v in VIEWS
        ]
    results = _run(jobs, a.jobs, out)
    if a.phase == "is":
        rank, finalists, sharpes = _rank_is(results, names)
        sf = out / "is_sharpes.json"
        sf.write_text(json.dumps(sharpes))
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, cwd=Path(__file__).parent
        ).stdout.strip()
        meta = {
            "rank": rank,
            "finalists": finalists,
            "is_sharpes_sha256": hashlib.sha256(sf.read_bytes()).hexdigest(),
            "commit": commit,
        }
        (out / "is_rank.json").write_text(json.dumps(meta, indent=1))
        print("finalists:", finalists)
    else:
        (out / "report.md").write_text(_report(results), encoding="utf-8")


if __name__ == "__main__":
    main()
