"""Polite, resumable downloader for the Exness Standard tick mirror (D-019/D-020).

Phase 1 (--manifest): HEAD every month 2016-01 .. 2026-10 for XAUUSD/EURUSD/GBPUSD -> manifest.csv
Phase 2 (--download): fetch missing/short files with low concurrency, back off on 429/503, stop if blocked.
Never extracts or executes anything. Records SHA-256 per file.
"""
import argparse
import csv
import hashlib
import shutil
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BASE = "https://ticks.ex2archive.com/ticks"
SYMBOLS = ("XAUUSD", "EURUSD", "GBPUSD")
UA = {"User-Agent": "Mozilla/5.0"}
MIN_FREE_GB = 15


def months():
    for y in range(2016, 2027):
        for m in range(1, 13):
            if (y, m) <= (2026, 10):
                yield y, m


def url(sym, y, m):
    return f"{BASE}/{sym}/{y}/{m:02d}/Exness_{sym}_{y}_{m:02d}.zip"


def head(u):
    req = urllib.request.Request(u, headers=UA, method="HEAD")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, int(r.headers.get("Content-Length", 0))
    except urllib.error.HTTPError as e:
        return e.code, 0
    except Exception:
        return 0, 0


def manifest(out: Path):
    rows = []
    items = [(s, y, m) for s in SYMBOLS for y, m in months()]
    with ThreadPoolExecutor(max_workers=4) as ex:
        for (s, y, m), (code, size) in zip(items, ex.map(lambda t: head(url(*t)), items)):
            rows.append({"symbol": s, "year": y, "month": m, "status": code, "bytes": size, "url": url(s, y, m)})
    with open(out / "manifest.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    ok = [r for r in rows if r["status"] == 200]
    print(f"manifest: {len(rows)} so'rov, 200={len(ok)}, boshqa={len(rows) - len(ok)}, jami={sum(r['bytes'] for r in ok) / 1e9:.2f} GB")
    for r in rows:
        if r["status"] != 200:
            print("  YO'Q/XATO:", r["symbol"], r["year"], r["month"], r["status"])


def fetch(row, dest: Path):
    f = dest / Path(row["url"]).name
    want = int(row["bytes"])
    if f.exists() and f.stat().st_size == want:
        return row, "skip"
    for attempt in range(5):
        try:
            req = urllib.request.Request(row["url"], headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r, open(f, "wb") as o:
                shutil.copyfileobj(r, o, 1 << 20)
            if f.stat().st_size == want:
                return row, "ok"
            return row, f"size_mismatch {f.stat().st_size}/{want}"
        except urllib.error.HTTPError as e:
            if e.code in (429, 503):
                time.sleep(30 * (attempt + 1))
                continue
            return row, f"http_{e.code}"
        except Exception as e:  # noqa: BLE001
            time.sleep(5 * (attempt + 1))
            last = str(e)[:60]
    return row, f"failed {locals().get('last', '')}"


def download(out: Path):
    rows = [r for r in csv.DictReader(open(out / "manifest.csv", encoding="utf-8")) if r["status"] == "200"]
    need = sum(int(r["bytes"]) for r in rows)
    free = shutil.disk_usage(out).free / 1e9
    print(f"kerak ~{need / 1e9:.2f} GB, bo'sh {free:.1f} GB")
    if free - need / 1e9 < MIN_FREE_GB:
        print("TO'XTADI: 15 GB bo'sh joy qoidasi buziladi")
        return 2
    done = blocked = 0
    log = open(out / "download_log.tsv", "a", encoding="utf-8")
    with ThreadPoolExecutor(max_workers=2) as ex:
        for row, res in ex.map(lambda r: fetch(r, out), rows):
            log.write(f"{row['symbol']}\t{row['year']}\t{row['month']}\t{res}\n")
            log.flush()
            done += 1
            blocked = blocked + 1 if res.startswith(("http_429", "http_503", "failed")) else 0
            if done % 20 == 0:
                print(f"{done}/{len(rows)} (oxirgi: {row['symbol']} {row['year']}-{row['month']} {res})", flush=True)
            if blocked >= 5:
                print("TO'XTADI: ketma-ket 5 xato (bloklangan bo'lishi mumkin)")
                return 3
    with open(out / "SHA256SUMS_full.txt", "w", encoding="utf-8") as f:
        for z in sorted(out.glob("*.zip")):
            f.write(f"{hashlib.sha256(z.read_bytes()).hexdigest()}  {z.name}\n")
    print("tugadi:", done, "fayl")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--manifest", action="store_true")
    ap.add_argument("--download", action="store_true")
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.manifest:
        manifest(a.out)
    if a.download:
        sys.exit(download(a.out))
