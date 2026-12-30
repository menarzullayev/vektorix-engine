"""Probe data.binance.vision: which files exist and total size (HEAD only, no download)."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import requests

BASE = "https://data.binance.vision/data/futures/um"
SYMS = ["BTCUSDT", "ETHUSDT"]
S = requests.Session()


def months(start=(2019, 9), end=(2026, 11)):
    y, m = start
    while (y, m) <= end:
        yield f"{y}-{m:02d}"
        m += 1
        if m == 13:
            y, m = y + 1, 1


def urls():
    for s in SYMS:
        for mo in months():
            yield "kline_1m_monthly", s, f"{BASE}/monthly/klines/{s}/1m/{s}-1m-{mo}.zip"
            yield "funding_monthly", s, f"{BASE}/monthly/fundingRate/{s}/{s}-fundingRate-{mo}.zip"
        d = date(2026, 12, 1)
        while d <= date(2026, 12, 29):
            yield "kline_1m_daily", s, f"{BASE}/daily/klines/{s}/1m/{s}-1m-{d}.zip"
            d += timedelta(days=1)


def head(t):
    kind, s, u = t
    for _ in range(3):
        try:
            r = S.head(u, timeout=30)
            return kind, s, u, r.status_code, int(r.headers.get("Content-Length", 0))
        except Exception as e:
            err = str(e)
    return kind, s, u, -1, 0


with ThreadPoolExecutor(8) as ex:
    res = list(ex.map(head, urls()))
ok = [r for r in res if r[3] == 200]
out = {}
for k, s, u, c, n in ok:
    d = out.setdefault(f"{s}/{k}", {"n": 0, "bytes": 0, "first": u, "last": u})
    d["n"] += 1
    d["bytes"] += n
    d["last"] = u
print(json.dumps(out, indent=1))
print(
    "total MB",
    sum(r[4] for r in ok) / 1e6,
    "errors",
    [r for r in res if r[3] not in (200, 404)][:5],
)
json.dump([r for r in ok], open("probe_ok.json", "w"))
