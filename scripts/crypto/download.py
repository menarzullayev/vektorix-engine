"""Download data.binance.vision zips + .CHECKSUM, verify sha256, log provenance. Only host: data.binance.vision."""

import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

ROOT = Path(r"<PROJECT_ROOT>\data\crypto_binance_um")
RAW = ROOT / "raw"
ok = json.load(open(Path(__file__).parent / "probe_ok.json"))
extra = [
    (
        "kline_1m_daily",
        s,
        f"https://data.binance.vision/data/futures/um/daily/klines/{s}/1m/{s}-1m-2019-12-31.zip",
        200,
        0,
    )
    for s in ("BTCUSDT", "ETHUSDT")
]
items = [tuple(x) for x in ok] + extra
S = requests.Session()
t0 = time.monotonic()
done = 0
log = []


def fetch(it):
    kind, sym, url, *_ = it
    dest = RAW / sym / kind / url.rsplit("/", 1)[1]
    dest.parent.mkdir(parents=True, exist_ok=True)
    rec = {"url": url, "file": str(dest), "kind": kind, "symbol": sym}
    for attempt in range(4):
        try:
            if not dest.exists():
                r = S.get(url, timeout=120)
                r.raise_for_status()
                dest.write_bytes(r.content)
            c = S.get(url + ".CHECKSUM", timeout=60)
            c.raise_for_status()
            want = c.text.split()[0].lower()
            got = hashlib.sha256(dest.read_bytes()).hexdigest()
            rec.update(
                sha256=got, expected=want, checksum_ok=(got == want), bytes=dest.stat().st_size
            )
            if got != want:
                dest.unlink()
                continue
            return rec
        except Exception as e:
            rec["error"] = str(e)
            time.sleep(2 * (attempt + 1))
    rec["checksum_ok"] = False
    return rec


with ThreadPoolExecutor(6) as ex:
    for rec in ex.map(fetch, items):
        log.append(rec)
        done += 1
        if done % 20 == 0 or done == len(items):
            el = time.monotonic() - t0
            print(
                f"Progress: {done}/{len(items)} ({100 * done / len(items):.1f}%) elapsed {el:.0f}s ETA {el / done * (len(items) - done):.0f}s",
                flush=True,
            )
(ROOT / "SOURCE.json").write_text(
    json.dumps(
        {
            "source": "https://data.binance.vision (Binance public data, USDT-M futures)",
            "downloaded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "files": log,
        },
        indent=1,
    )
)
bad = [r for r in log if not r.get("checksum_ok")]
print("files", len(log), "checksum failures", len(bad), bad[:3])
