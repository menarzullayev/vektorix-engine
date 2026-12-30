"""Check an MT5 Strategy Tester journal for real-tick integrity of one or more symbols.

Usage: python scripts/mt5_journal_check.py JOURNAL.log SYMBOL[=EXPECTED_TICKS] [SYMBOL[=EXPECTED_TICKS] ...]

Exit code 0 only when every symbol passes. A pass here is necessary, not sufficient: the tick-count comparison
and the independent replay comparison (gate2_compare_mt5.py) are separate checks.
"""

from __future__ import annotations

import sys
from pathlib import Path

from vektorix.backtest.mt5_journal import check_journal_text, read_journal


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    text = read_journal(Path(sys.argv[1]))
    failed = 0
    for arg in sys.argv[2:]:
        symbol, _, expected = arg.partition("=")
        res = check_journal_text(text, symbol, expected_ticks=int(expected) if expected else None)
        status = "OK" if res.ok else "DATA"
        print(f"{status:<4} {symbol}: lines {res.lines_seen}, ticks {res.ticks_delivered}, bars {res.bars_generated}, real ticks from {res.real_ticks_begin}")
        for p in res.problems:
            print(f"     - {p}")
        failed += not res.ok
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
