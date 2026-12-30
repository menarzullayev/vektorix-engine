"""Week-by-week clock-lag scan (-30..+30 s) between Exness and HistData for selected instrument-months.

Positive lag = the same price move appears EARLIER in HistData than in Exness (HistData must be shifted
forward by `lag` seconds to line up). The scan cannot tell which source's clock is off.

Usage: python -I cross_source_lag_drift.py EXNESS_ROOT HISTDATA_DIR OUT.json SYMBOL:YYYY-MM [...]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import cross_source_compare as c  # noqa: E402

WEEK = 7 * 86_400


def scan(symbol: str, month: str, exness_root: Path, hist_dir: Path) -> list[dict]:
    e_ts, e_bid, e_ask, dec = c.load_exness(exness_root / symbol / f"{month}.parquet")
    h_local, h_bid, h_ask = c.load_histdata(hist_dir / f"HISTDATA_{symbol}_T_{month.replace('-', '')}.zip")
    pip = 0.0001 if dec == 5 else 0.1
    e_mid, h_mid = (e_bid + e_ask) / 2, (h_bid + h_ask) / 2
    offset, _ = c.measure_daily_offset(h_local, h_mid, c.minute_last(e_ts, e_mid), pip)
    h_ts = h_local + offset
    sec_e = pd.Series(e_mid, index=e_ts // 1000).groupby(level=0).last()
    sec_h = pd.Series(h_mid, index=h_ts // 1000).groupby(level=0).last()
    rows = []
    for start in range(int(sec_e.index[0]), int(sec_e.index[-1]), WEEK):
        a = sec_e[(sec_e.index >= start) & (sec_e.index < start + WEEK)]
        best: tuple[int, float] | None = None
        zero = None
        for lag in range(-30, 31):
            b = sec_h.copy()
            b.index = b.index + lag
            both = pd.concat([a, b], axis=1, join="inner")
            ok = np.diff(both.index.to_numpy()) == 1
            if ok.sum() < 2000:
                continue
            r = float(np.corrcoef(np.diff(both.iloc[:, 0].to_numpy())[ok], np.diff(both.iloc[:, 1].to_numpy())[ok])[0, 1])
            if lag == 0:
                zero = r
            if best is None or r > best[1]:
                best = (lag, r)
        if best is not None:
            rows.append({"week_start_utc": pd.Timestamp(start, unit="s").strftime("%Y-%m-%d"), "best_lag_s": best[0],
                         "corr_at_best": round(best[1], 3), "corr_at_zero": None if zero is None else round(zero, 3)})
    return rows


def main() -> None:
    exness_root, hist_dir, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    result = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {}
    for raw in sys.argv[4:]:
        spec = raw.strip()
        if spec in result:
            continue
        symbol, month = spec.split(":")
        try:
            result[spec] = scan(symbol, month, exness_root, hist_dir)
        except Exception as exc:  # recorded, not hidden
            result[spec] = [{"error": f"{type(exc).__name__}: {exc}"}]
        out.write_text(json.dumps(result, indent=1), encoding="utf-8")
        print(spec, [(r.get("week_start_utc", "")[5:], r.get("best_lag_s")) for r in result[spec]], flush=True)


if __name__ == "__main__":
    main()
