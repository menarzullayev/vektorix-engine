"""Download HistData.com free tick-quote months (ASCII, "T") for cross-source comparison.

Polite: one request pair per file, a pause between files, never overwrites an existing file.
Usage: python -I histdata_download.py OUT_DIR EURUSD:2016-01 XAUUSD:2021-03 ...
"""

from __future__ import annotations

import hashlib
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "https://www.histdata.com"
UA = "Mozilla/5.0 (research; tick comparison)"


def fetch(url: str, data: bytes | None = None, referer: str | None = None) -> bytes:
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
    if referer:
        req.add_header("Referer", referer)
    with urllib.request.urlopen(req, timeout=180) as resp:  # noqa: S310 - fixed https host
        return resp.read()


def download(out: Path, symbol: str, year: int, month: int) -> str:
    target = out / f"HISTDATA_{symbol}_T_{year}{month:02d}.zip"
    if target.exists():
        return f"exists {target.name}"
    page_url = f"{BASE}/download-free-forex-historical-data/?/ascii/tick-data-quotes/{symbol.lower()}/{year}/{month}"
    page = fetch(page_url).decode("utf-8", "replace")
    token = re.search(r'id="tk" value="([0-9a-f]+)"', page)
    if not token:
        return f"NO_TOKEN {symbol} {year}-{month:02d}"
    form = {"tk": token.group(1), "date": str(year), "datemonth": f"{year}{month:02d}", "platform": "ASCII", "timeframe": "T", "fxpair": symbol}
    body = fetch(f"{BASE}/get.php", urllib.parse.urlencode(form).encode(), referer=page_url)
    if body[:2] != b"PK":
        return f"NOT_ZIP {symbol} {year}-{month:02d} bytes={len(body)}"
    target.write_bytes(body)
    return f"ok {target.name} bytes={len(body)} sha256={hashlib.sha256(body).hexdigest()}"


def main() -> None:
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    log = out / "download_log.tsv"
    for spec in sys.argv[2:]:
        symbol, ym = spec.split(":")
        year, month = (int(x) for x in ym.split("-"))
        try:
            line = download(out, symbol, year, month)
        except Exception as exc:  # network errors are data here, not crashes
            line = f"ERROR {symbol} {ym} {type(exc).__name__}: {exc}"
        print(line, flush=True)
        with log.open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}\t{line}\n")
        if not line.startswith("exists"):
            time.sleep(4)


if __name__ == "__main__":
    main()
