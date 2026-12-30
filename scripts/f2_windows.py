"""Write the F2 day table (``windows.csv``) for one instrument and a month list.

  f2_windows.py --symbol EURUSD --months 2016-01:2017-03 [--catalog gaps_catalog.json] --out windows.csv

Holiday closures (TQ-4) come from the ``HOLIDAY_CLOSURE`` records of the gaps catalogue; without ``--catalog`` no day
is removed. No tick file is opened. The default guard refuses months outside tier B (2016-01..2017-03); pass
``--allow-any-months`` only when the user has opened a later window.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vektorix.backtest import f2_windows as w
from vektorix.backtest.trials import month_range


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--symbol", required=True)
    ap.add_argument("--months", required=True, help="FIRST:LAST (YYYY-MM:YYYY-MM)")
    ap.add_argument("--catalog", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--allow-any-months", action="store_true")
    a = ap.parse_args()
    first, last = a.months.split(":")
    months = month_range(first, last)
    if not a.allow_any_months:
        w.assert_tier_b(months)
    closures: list[tuple[int, int]] = []
    if a.catalog:
        closures = w.holiday_closures(json.loads(Path(a.catalog).read_text(encoding="utf-8")), a.symbol)
    days = w.build_days(months, closures, a.symbol)
    w.write_csv(days, Path(a.out))
    print(f"{a.symbol}: {len(days)} days -> {a.out}")


if __name__ == "__main__":
    main()
