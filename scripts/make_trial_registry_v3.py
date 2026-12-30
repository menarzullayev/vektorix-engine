"""Write the DRAFT registry of the second wave: 36 trials = F1..F4 x 3 variants x EURUSD / GBPUSD / XAUUSD.

  make_trial_registry_v3.py [--out FILE.json] [--created YYYY-MM-DD]

The default output is ``<PROJECT_ROOT>/data/reports/TRIAL_REGISTRY_v3.draft.json`` (never ``research/``). The
file is deterministic: the same arguments give the same bytes. It is a DRAFT: it freezes nothing and carries no result.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from vektorix.backtest import family_trials as ft

DEFAULT_OUT = Path("<PROJECT_ROOT>/data/reports/TRIAL_REGISTRY_v3.draft.json")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--created", default="2026-11-16")
    a = ap.parse_args(argv)
    reg = ft.build_registry(a.created)
    text = json.dumps(reg, indent=1, ensure_ascii=True) + "\n"
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8", newline="\n")
    print(f"{reg['trial_count']} trials -> {out} sha256 {hashlib.sha256(text.encode()).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
