"""Extend the F9 release calendar from 2017-04..2021-12 to 2016-10..2026-10. Reads saved official pages, no prices.

``--is-csv``  events_is.csv of ``research/tools/f9_build_calendar.py`` (2017-04..2021-12, taken as it is)
``--raw``     folder with bls.json (``{"NFP": [dates], "CPI": [dates]}`` from the archive file names on bls.gov), boe.json
              (``[dates]``), ecb_<year>.html, fomc/monetary<YYYYMMDD>a.htm, bea/<product>_<page>.html
Adds two things the first calendar lacks: the GDP vintage (GDP_ADV = first release, GDP_REV) and ``next_comm_utc``, the
press conference of the same authority.
"""

from __future__ import annotations

import argparse
import csv
import html
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

FIRST, LAST = date(2016, 10, 1), date(2026, 10, 31)
IS_FIRST, IS_LAST = date(2017, 4, 1), date(2021, 12, 31)
NY, FRA, LON = "America/New_York", "Europe/Berlin", "Europe/London"
# Exceptions found on 2026-12-30 by reading every BEA and ECB release page and counting ticks around every tier-1 release.
# BoE times other than noon, each from a Bank of England statement; None = not confirmed by the Bank, so never traded.
BOE_TIMES = {
    "2020-05-07": None,  # press and ticks say 07:00, no statement of the Bank found
    "2020-08-06": "07:00",  # statement of 2020-07-07
    "2020-11-05": "07:00",  # statement of 2020-11-04
    "2025-05-08": "12:02",  # statement of 2025-05-06 (VE Day silence)
}
# BEA: the embargo line of the release page wins over the time stamp of the news archive. (event, archive date) -> corrected
BEA_FIXES: dict[tuple[str, str], tuple[str, str, str, bool]] = {
    ("GDP_ADV", "2018-10-25"): ("GDP_ADV", "2018-10-26", "08:30", True),
    ("PCE", "2019-02-19"): ("PCE", "2019-03-01", "08:30", True),
    ("PCE_10", "2018-03-29"): ("PCE", "2018-03-29", "08:30", True),
    ("PCE_10", "2018-04-30"): ("PCE", "2018-04-30", "08:30", True),
    ("PCE_10", "2021-11-24"): ("PCE_10", "2021-11-24", "10:00", False),  # page 08:30, archive 10:00
}
ECB_NEW_TIMES = date(
    2022, 7, 21
)  # 13:45 / 14:30 before, 14:15 / 14:45 from this date (ECB press release 2022-06-27)
FIELDS = ("event", "local_date", "local_time", "tz", "utc", "next_comm_utc", "scheduled", "source")


def utc(d: date, hhmm: str, tz: str) -> str:
    t = datetime.fromisoformat(f"{d}T{hhmm}:00").replace(tzinfo=ZoneInfo(tz))
    return t.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def next_comm(event: str, d: date) -> str:
    """Press conference: FOMC only with projections until 2018, ECB always, BoE in the months of the quarterly report."""
    if event == "FOMC" and (d.year >= 2019 or d.month in (3, 6, 9, 12)):
        return utc(d, "14:30", NY)
    if event == "ECB":
        return utc(d, "14:45" if d >= ECB_NEW_TIMES else "14:30", FRA)
    if event == "BOE" and d.month in ((2, 4, 7, 11) if d.year >= 2026 else (1, 2, 5, 8, 11)):
        return utc(d, "12:30", LON)  # 2020-01-30 was the first report meeting of 2020
    return ""


def fixed(r: dict[str, str]) -> dict[str, str]:
    """The row with the exceptions above applied."""
    d, scheduled = r["local_date"], r["scheduled"] == "1"
    if r["event"] == "BOE" and d in BOE_TIMES:
        hhmm = BOE_TIMES[d]
        out = row("BOE", date.fromisoformat(d), hhmm or "07:00", LON, r["source"], hhmm is not None)
        if hhmm != "12:02":  # 07:00: the press conference came hours later, after the longest hold
            out["next_comm_utc"] = ""
        return out
    if (r["event"], d) in BEA_FIXES:
        ev, day, hhmm, scheduled = BEA_FIXES[r["event"], d]
        return row(ev, date.fromisoformat(day), hhmm, NY, r["source"], scheduled)
    return r


def row(
    event: str, d: date, hhmm: str, tz: str, source: str, scheduled: bool = True
) -> dict[str, str]:
    return dict(
        zip(
            FIELDS,
            (
                event,
                str(d),
                hhmm,
                tz,
                utc(d, hhmm, tz),
                next_comm(event, d),
                str(int(scheduled)),
                source,
            ),
            strict=True,
        )
    )


def gdp_name(text: str) -> str:
    return "GDP_ADV" if re.search(r"advance|initial", text, re.I) else "GDP_REV"


def pce_name(hhmm: str) -> str:
    return "PCE" if hhmm == "08:30" else "PCE_10"


def from_is(path: Path, titles: dict[str, str]) -> list[dict[str, str]]:
    out = []
    for r in csv.DictReader(path.open(encoding="utf-8")):
        ev, url = r["event"], r["source"].removeprefix("bea.gov ")
        if ev == "GDP":
            ev = gdp_name(titles.get(url, "") + url)
        elif ev == "PCE":
            ev = pce_name(r["local_time"])
        out.append(
            row(
                ev,
                date.fromisoformat(r["local_date"]),
                r["local_time"],
                r["tz"],
                r["source"],
                r["scheduled"] == "1",
            )
        )
    return out


def new_rows(raw: Path, bea: list[tuple[str, str, str, datetime]]) -> list[dict[str, str]]:
    out = []
    for ev, days in json.loads((raw / "bls.json").read_text(encoding="utf-8")).items():
        out += [
            row(ev, date.fromisoformat(s), "08:30", NY, "bls.gov archive file name") for s in days
        ]
    for s in json.loads((raw / "boe.json").read_text(encoding="utf-8")):
        out.append(row("BOE", date.fromisoformat(s), "12:00", LON, "bankofengland.co.uk MPC dates"))
    for f in sorted(raw.glob("ecb_20*.html")):
        for k in sorted(
            set(
                re.findall(
                    r"/(?:pr|ecb\.mp)(\d{6})[.~]", f.read_text(encoding="utf-8", errors="replace")
                )
            )
        ):
            d = datetime.strptime(k, "%y%m%d").date()
            out.append(
                row("ECB", d, "14:15" if d >= ECB_NEW_TIMES else "13:45", FRA, f"ecb.europa.eu {k}")
            )
    for f in sorted((raw / "fomc").glob("monetary*a.htm")):
        text = f.read_text(encoding="utf-8", errors="replace")
        m = re.search(r"For release at 2:00 p\.m\.", text)
        if "FOMC statement" in text and m:
            out.append(
                row(
                    "FOMC",
                    datetime.strptime(f.stem[8:16], "%Y%m%d").date(),
                    "14:00",
                    NY,
                    f"federalreserve.gov {f.stem}",
                )
            )
    for product, url, title, ts in bea:
        t = (ts + timedelta(seconds=60)) if ts.second >= 30 else ts
        hhmm = t.strftime("%H:%M")
        hhmm = "08:30" if hhmm == "08:31" else hhmm
        name = gdp_name(title) if product == "451" else pce_name(hhmm)
        out.append(row(name, t.date(), hhmm, NY, "bea.gov " + url, hhmm in ("08:30", "10:00")))
    return out


def bea_rows(raw: Path) -> list[tuple[str, str, str, datetime]]:
    rx = re.compile(
        r'(?s)<tr class="release-row">.*?href="([^"]+)"[^>]*>(.*?)</a>.*?datetime="([^"]+)"'
    )
    found = set()
    for f in sorted((raw / "bea").glob("*.html")):
        for u, t, ts in rx.findall(f.read_text(encoding="utf-8")):
            found.add((f.stem[:3], u, html.unescape(t).strip(), datetime.fromisoformat(ts)))
    return sorted(found, key=lambda r: r[3])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--is-csv", type=Path, required=True)
    ap.add_argument("--raw", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    bea = bea_rows(a.raw)
    fresh = [
        r for r in new_rows(a.raw, bea) if FIRST <= date.fromisoformat(r["local_date"]) <= LAST
    ]
    rows = from_is(a.is_csv, {u: t for _, u, t, _ in bea})
    old = {(r["event"], r["local_date"]) for r in rows}
    check = {
        (r["event"], r["local_date"])
        for r in fresh
        if IS_FIRST <= date.fromisoformat(r["local_date"]) <= IS_LAST
    }
    for ev in (
        "NFP",
        "CPI",
        "GDP_ADV",
        "GDP_REV",
        "PCE",
        "PCE_10",
    ):  # both calendars cover these in the overlap
        diff = {x for x in old ^ check if x[0] == ev}
        if diff:
            print("overlap differs:", sorted(diff))
    rows += [r for r in fresh if not IS_FIRST <= date.fromisoformat(r["local_date"]) <= IS_LAST]
    rows = [fixed(r) for r in rows]
    rows.sort(key=lambda r: (r["utc"], r["event"]))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with a.out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    years = sorted({r["local_date"][:4] for r in rows})
    print("event    " + " ".join(years))
    for ev in sorted({r["event"] for r in rows}):
        print(
            f"{ev:8s} "
            + " ".join(
                f"{sum(r['event'] == ev and r['local_date'][:4] == y and r['scheduled'] == '1' for r in rows):4d}"
                for y in years
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
