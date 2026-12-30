"""Three-way Gate 2 comparison: fixture expectation vs Nautilus vs MT5 output files.

Usage: python scripts/gate2_compare_mt5.py MT5_OUT_DIR REPORT.md

MT5_OUT_DIR holds the files written by mql5/Gate2_ImportTicks.mq5 and mql5/Gate2_ScriptedOrders.mq5
(<id>.readback.csv, <id>.ticks.csv, <id>.fills.csv, <id>.bars.csv). Missing files are reported as MISSING and
never count as a pass. Exit code: 0 = PASS, 1 = FAIL, 2 = BLOCKED (no MT5 output at all).
"""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

from vektorix.backtest import cross_engine_compare as cmp
from vektorix.backtest import cross_engine_fixtures as cx
from vektorix.backtest import cross_engine_nautilus as nt


def main() -> int:
    out_dir, report = Path(sys.argv[1]), Path(sys.argv[2])
    checks: list[cmp.Check] = []
    for fx in cx.all_fixtures():
        checks += cmp.compare_fixture(fx, nt.results(fx), cmp.load_mt5(out_dir, fx))
    summary = cmp.summarise(checks)
    report.write_text(cmp.to_markdown(checks, summary), encoding="utf-8")
    report.with_suffix(".json").write_text(json.dumps({"summary": summary, "checks": [asdict(c) for c in checks]}, indent=1), encoding="utf-8")
    print(f"{summary['gate']}: {summary['counts']} ({summary['checks']} checks) -> {report}")
    return {"PASS": 0, "FAIL": 1, "BLOCKED": 2}[summary["gate"]]


if __name__ == "__main__":
    sys.exit(main())
