"""Export the Gate 2 cross-engine fixtures as CSV + JSON for the MT5 side.

Usage: python scripts/gate2_export_fixtures.py OUT_DIR
Copy OUT_DIR/*.csv into <MT5 data folder>/MQL5/Files/gate2/ before running mql5/Gate2_ImportTicks.mq5.
"""

from __future__ import annotations

import sys
from pathlib import Path

from vektorix.backtest import cross_engine_fixtures as cx


def main() -> None:
    out = Path(sys.argv[1])
    files = cx.export(out)
    for path in files:
        print(path.name, sum(1 for _ in path.open(encoding="ascii")), "ticks")
    print(f"{len(files)} fixtures -> {out}")


if __name__ == "__main__":
    main()
