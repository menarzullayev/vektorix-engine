"""Convert curated instrument-months to MT5 hand-over files (.tk ticks + .m1.csv bars) and verify the round trip.

Usage: python scripts/gate2_parquet_to_tk.py CURATED_ROOT OUT_DIR SYMBOL:YYYY-MM [SYMBOL:YYYY-MM ...]

For each month: writes OUT_DIR/EX_<SYMBOL>_<YYYY-MM>.tk and .m1.csv, reads the .tk back and checks that the tick
digest is unchanged, and appends the entry to OUT_DIR/manifest.json. The Parquet files are only read.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from vektorix.backtest import mt5_ticks as mt


def main() -> int:
    root, out_dir = Path(sys.argv[1]), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    failed = 0
    for spec in sys.argv[3:]:
        symbol, month = spec.strip().split(":")
        name = f"EX_{symbol}_{month}"
        entry = mt.parquet_to_tk(root / symbol / f"{month}.parquet", out_dir, name)
        back = mt.read_tk(out_dir / f"{name}.tk", entry["digits"])
        entry["roundtrip_ok"] = mt.digest_arrays(*back) == entry["tick_digest"]
        failed += not entry["roundtrip_ok"]
        manifest[name] = entry
        manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        print(f"{name}: {entry['ticks']} ticks, {entry['bytes'] / 1e6:.1f} MB, {entry['m1']['bars']} M1 bars, "
              f"max ties {entry['max_ticks_per_timestamp']}, roundtrip {'OK' if entry['roundtrip_ok'] else 'DIFFERS'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
