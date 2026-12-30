"""In-sample evaluation of the result files of ``scripts/trial_run.py --mode full`` (IS_EVALUATION_PROTOCOL.md).

  is_evaluate.py dayends  --curated DIR --root RESULTS_ROOT --months FIRST:LAST --window-first YYYY-MM --window-last YYYY-MM
                          --symbols EURUSD,GBPUSD,XAUUSD [--mults 1.0,1.5]
  is_evaluate.py evaluate --root RESULTS_ROOT --registry TRIAL_REGISTRY.json --out OUT_DIR
                          [--n-boot 10000] [--seed-salt SALT] [--allow-incomplete] [--expect-window is]
                          [--trade-from YYYY-MM] [--engine reference]

``dayends`` is the only step that reads tick data: it writes ``RESULTS_ROOT/dayends/<SYMBOL>_x<10*mult>.npz`` (the last
quote of every New-York-17:00 day, spreads widened as the cost scenario does) and refuses any month outside
``--window-first .. --window-last``. ``evaluate`` reads no tick data; it writes ``OUT_DIR/evaluation.json`` (everything,
machine-readable, with the SHA-256 of the code files, the registry and every input file) and ``OUT_DIR/evaluation.md``.
It refuses an incomplete result set unless ``--allow-incomplete`` is given; the report then starts with INCOMPLETE.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from vektorix.backtest import evaluation as ev


def cmd_dayends(a: argparse.Namespace) -> int:
    first, last = a.months.split(":")
    months = ev.month_range(first, last)
    window = (a.window_first, a.window_last)
    mults = [float(x) for x in a.mults.split(",")]
    for symbol in a.symbols.split(","):
        for mult in mults:
            de = ev.build_dayends(Path(a.curated), symbol, mult, months, window)
            path = ev.dayends_path(Path(a.root), symbol, mult)
            ev.save_dayends(path, de)
            print(f"{symbol} x{mult}: {len(de.ts)} day ends over {len(months)} months -> {path.name}")
    return 0


def cmd_evaluate(a: argparse.Namespace) -> int:
    params = ev.Params(n_boot=a.n_boot, seed_salt=a.seed_salt, expect_window=a.expect_window, engine=a.engine,
                       trade_from=a.trade_from, allow_incomplete=a.allow_incomplete)
    code = ev.default_code_files()
    code["scripts/is_evaluate.py"] = Path(__file__).resolve()
    try:
        result = ev.evaluate(Path(a.root), Path(a.registry), params, code)
    except ev.IncompleteResultSet as exc:
        print(f"REFUSED: {exc} (use --allow-incomplete to evaluate anyway)")
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation.json").write_bytes(ev.canonical_json(result).encode("utf-8"))
    (out / "evaluation.md").write_bytes(ev.render_markdown(result).encode("utf-8"))
    jobs = result["jobs"]
    usable = sum(1 for j in jobs.values() if j["usable"])
    print(f"jobs={len(jobs)} passed_g0={usable} incomplete={result['incomplete']} -> {out}")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dayends")
    for name in ("curated", "root", "months", "window-first", "window-last", "symbols"):
        d.add_argument(f"--{name}", required=True)
    d.add_argument("--mults", default="1.0,1.5")
    e = sub.add_parser("evaluate")
    for name in ("root", "registry", "out"):
        e.add_argument(f"--{name}", required=True)
    e.add_argument("--n-boot", type=int, default=ev.N_BOOT_DEFAULT)
    e.add_argument("--seed-salt", default="")
    e.add_argument("--allow-incomplete", action="store_true")
    e.add_argument("--expect-window", default="is")
    e.add_argument("--trade-from", default=None)
    e.add_argument("--engine", default="reference")
    a = ap.parse_args()
    raise SystemExit(cmd_dayends(a) if a.cmd == "dayends" else cmd_evaluate(a))


if __name__ == "__main__":
    main()
