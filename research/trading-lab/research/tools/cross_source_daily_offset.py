"""Per-day measured clock offset (hours to add to HistData to match Exness UTC) for one instrument-month."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from cross_source_compare import MIN_MS, load_exness, load_histdata, minute_last

e_ts, e_bid, e_ask, dec = load_exness(Path(sys.argv[1]))
h_ts, h_bid, h_ask = load_histdata(Path(sys.argv[2]))
pip = 0.0001 if dec == 5 else 0.1
e_min = minute_last(e_ts, (e_bid + e_ask) / 2)
rows = {}
for hours in (3, 4, 5, 6):
    h_min = minute_last(h_ts + hours * 3_600_000, (h_bid + h_ask) / 2)
    j = pd.concat([e_min, h_min], axis=1, join="inner")
    day = j.index.to_numpy() * MIN_MS // 86_400_000
    d = np.abs(j.iloc[:, 0].to_numpy() - j.iloc[:, 1].to_numpy()) / pip
    rows[hours] = pd.Series(d).groupby(day).median()
t = pd.DataFrame(rows)
best = t.idxmin(axis=1)
out = []
for day, b in best.items():
    out.append(f"{pd.Timestamp(day, unit='D').strftime('%m-%d')}:+{b}({t.loc[day, b]:.2f})")
print(Path(sys.argv[1]).parent.name, Path(sys.argv[1]).stem, " ".join(out))
