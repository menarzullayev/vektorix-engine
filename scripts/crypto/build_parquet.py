"""Unzip -> validate -> Parquet + audit report. Timestamps are UTC (Binance); normalised to ms -> datetime64[ms, UTC]."""

import io
import json
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(r"<PROJECT_ROOT>\data\crypto_binance_um")
OUT = ROOT / "parquet"
OUT.mkdir(exist_ok=True)
KC = [
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "count",
    "taker_buy_volume",
    "taker_buy_quote_volume",
    "ignore",
]


def read_zip(p, header_probe):
    with zipfile.ZipFile(p) as z:
        raw = z.read(z.namelist()[0])
    first = raw[:60].decode()
    hdr = 0 if first[0].isalpha() else None
    return pd.read_csv(io.BytesIO(raw), header=hdr), hdr is not None


def to_ms(s):
    # ms ~1.6e12, us ~1.6e15; detect by magnitude
    s = s.astype("int64")
    return s.where(s < 10**14, s // 1000)


audit = {}
for sym in ("BTCUSDT", "ETHUSDT"):
    frames, unit_us, headers = [], 0, 0
    files = sorted((ROOT / "raw" / sym / "kline_1m_monthly").glob("*.zip")) + sorted(
        (ROOT / "raw" / sym / "kline_1m_daily").glob("*.zip")
    )
    for p in files:
        df, h = read_zip(p, None)
        headers += h
        df.columns = KC
        if df.open_time.iloc[0] > 10**14:
            unit_us += 1
        df["open_time"] = to_ms(df.open_time)
        df["close_time"] = to_ms(df.close_time)
        frames.append(df)
    k = pd.concat(frames, ignore_index=True)
    n_raw = len(k)
    dups = int(k.open_time.duplicated().sum())
    k = k.drop_duplicates("open_time").sort_values("open_time").reset_index(drop=True)
    k["ts"] = pd.to_datetime(k.open_time, unit="ms", utc=True)
    step = k.open_time.diff().dropna()
    gap_idx = step[step != 60000].index
    gaps = [{"after": str(k.ts[i - 1]), "missing_min": int(step[i] // 60000 - 1)} for i in gap_idx]
    bad_ohlc = int(
        (
            (k.high < k[["open", "close", "low"]].max(axis=1))
            | (k.low > k[["open", "close", "high"]].min(axis=1))
            | (k[["open", "high", "low", "close"]] <= 0).any(axis=1)
        ).sum()
    )
    misaligned = int((k.open_time % 60000 != 0).sum())
    cols = [
        "ts",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "quote_volume",
        "count",
        "taker_buy_volume",
        "taker_buy_quote_volume",
    ]
    k[cols].to_parquet(OUT / f"{sym}_1m.parquet", index=False)

    ff = []
    for p in sorted((ROOT / "raw" / sym / "funding_monthly").glob("*.zip")):
        df, _ = read_zip(p, None)
        df.columns = ["calc_time", "funding_interval_hours", "last_funding_rate"]
        ff.append(df)
    f = pd.concat(ff, ignore_index=True)
    f["calc_time"] = to_ms(f.calc_time)
    fd = int(f.calc_time.duplicated().sum())
    f = f.drop_duplicates("calc_time").sort_values("calc_time").reset_index(drop=True)
    f["ts"] = pd.to_datetime(f.calc_time, unit="ms", utc=True)
    f[["ts", "funding_interval_hours", "last_funding_rate"]].to_parquet(
        OUT / f"{sym}_funding.parquet", index=False
    )
    fstep = f.ts.diff().dropna().dt.total_seconds() / 3600
    audit[sym] = {
        "kline_rows_raw": n_raw,
        "kline_rows": len(k),
        "duplicates_dropped": dups,
        "first": str(k.ts.iloc[0]),
        "last": str(k.ts.iloc[-1]),
        "files_with_header": headers,
        "files_in_microseconds": unit_us,
        "gap_count": len(gaps),
        "missing_minutes_total": sum(g["missing_min"] for g in gaps),
        "largest_gaps": sorted(gaps, key=lambda g: -g["missing_min"])[:10],
        "bad_ohlc_rows": bad_ohlc,
        "non_minute_aligned": misaligned,
        "zero_volume_rows": int((k.volume == 0).sum()),
        "funding_rows": len(f),
        "funding_dups": fd,
        "funding_first": str(f.ts.iloc[0]),
        "funding_last": str(f.ts.iloc[-1]),
        "funding_interval_hours_values": sorted(f.funding_interval_hours.unique().tolist()),
        "funding_step_hours_counts": fstep.round(2).value_counts().head(6).to_dict(),
        "funding_rate_min": float(f.last_funding_rate.min()),
        "funding_rate_max": float(f.last_funding_rate.max()),
    }
(ROOT / "AUDIT.json").write_text(json.dumps(audit, indent=1, default=str))
print(json.dumps(audit, indent=1, default=str))
