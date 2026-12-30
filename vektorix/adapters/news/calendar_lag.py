"""Delay of the MT5 calendar, from the files of mql5/News_CalendarLag.mq5.

    python -m vektorix.adapters.news.calendar_lag FOLDER    # calendar_*.csv and schedule_*.csv

The judged sample comes from the MT5 timetable, not from what happened to arrive: every USD, EUR or GBP figure of moderate or
high importance with a forecast and an exact time. A figure enters 120 s after its scheduled time; if it has not come by then
it counts as endlessly late, whatever happens afterwards. The delay runs from the time in the timetable, not from the time in the
arrived row, which MT5 may have moved. A terminal without connection is MT5's failure and makes figures late; only the time in
which the script itself was off is "not measured", and above 10 % of it nothing can pass. The verdict falls when 20 figures from 8 moments have entered for the
first time, and is final (specification, section 3). ``first_rule`` is the older rule on arrived figures; where it became final
before the new one, a failure of either is a failure.
"""

from __future__ import annotations

import csv
import math
import statistics
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

CURRENCIES = ("USD", "EUR", "GBP")
MIN_MOMENTS = 8  # one report brings many figures; added on 2026-12-30 after 3 figures, makes the test stricter
MIN_RELEASES, MAX_MEDIAN_S, MAX_P90_S = 20, 30.0, 120.0
MAX_NOT_MEASURED = 0.10


@dataclass(frozen=True)
class Release:
    value_id: str
    currency: str
    importance: int  # 0 none, 1 low, 2 moderate, 3 high
    name: str
    scheduled: datetime
    delay_s: float


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))


def clock(paths: Iterable[Path]) -> str:
    """Server tick time minus PC clock. Too small by the network delay of the fastest tick."""
    rows = [r for p in paths for r in _rows(p) if r["kind"] == "clock"]
    if not rows:
        return "server clock: not measured"
    ahead = [float(r["actual"]) for r in rows]
    zones = sorted({int(r["event_id"]) for r in rows})
    return f"server clock: zone {zones} s, minus PC median {statistics.median(ahead):+.3f} s, {min(ahead):+.3f} to {max(ahead):+.3f} s ({len(rows)} readings)"


def releases(paths: Iterable[Path]) -> list[Release]:
    out: list[Release] = []
    for path in paths:
        rows = _rows(path)
        start = datetime.fromisoformat(rows[0]["seen_utc"]) if rows else None
        seen: set[str] = set()
        for r in rows:
            if r["kind"] != "value" or not r["actual"] or r["value_id"] in seen or start is None:
                continue
            seen.add(r["value_id"])
            scheduled = datetime.fromisoformat(r["scheduled_utc"])
            if scheduled >= start:
                delay = (datetime.fromisoformat(r["seen_utc"]) - scheduled).total_seconds()
                out.append(Release(r["value_id"], r["currency"], int(r["importance"]), r["name"], scheduled, delay))
    return out


def _judge(delays: list[float]) -> tuple[bool, str]:
    used = sorted(delays)
    median, p90 = statistics.median(used), used[min(len(used) - 1, int(len(used) * 0.9))]
    late = sum(d > MAX_P90_S for d in used)
    return median <= MAX_MEDIAN_S and p90 <= MAX_P90_S, f"median {median:.0f} s, p90 {p90:.0f} s, later than {MAX_P90_S:.0f} s or never: {late}"


def _enough(figures: int, moments: int) -> bool:
    return figures >= MIN_RELEASES and moments >= MIN_MOMENTS


def first_rule(found: list[Release]) -> tuple[datetime | None, bool, str]:
    """(when final, passed, text) on the figures in the order of their arrival."""
    arrived = sorted((r for r in found if r.currency in CURRENCIES and r.importance >= 2), key=lambda r: r.scheduled + timedelta(seconds=r.delay_s))
    moments: set[tuple[datetime, str]] = set()
    for n, r in enumerate(arrived, 1):
        moments.add((r.scheduled, r.currency))
        if _enough(n, len(moments)):
            return (r.scheduled + timedelta(seconds=r.delay_s), *_judge([x.delay_s for x in arrived[:n]]))
    return None, False, f"{len(arrived)} figures at {len(moments)} moments"


@dataclass(frozen=True)
class Expected:
    value_id: str
    currency: str
    scheduled: datetime


def timetable(paths: Iterable[Path]) -> list[Expected]:
    """The last timetable written before a figure was due decides on its time and forecast; the first one if there is none. Once
    the time known so far has passed, a new time changes nothing: a late figure can not be excused by moving it."""
    chosen: dict[str, tuple[datetime, dict[str, str]]] = {}
    for path in sorted(paths):
        for r in _rows(path):
            written = datetime.fromisoformat(r["exported_utc"])
            if r["value_id"] not in chosen or written <= datetime.fromisoformat(chosen[r["value_id"]][1]["scheduled_utc"]):
                chosen[r["value_id"]] = (written, r)
    return [Expected(r["value_id"], r["currency"], datetime.fromisoformat(r["scheduled_utc"])) for _, r in chosen.values()
            if r["currency"] in CURRENCIES and int(r["importance"]) >= 2 and r["forecast"] == "1" and r["time_mode"] == "CALENDAR_TIMEMODE_DATETIME"]


def first_seen(paths: Iterable[Path]) -> dict[str, datetime]:
    """Value id -> when its actual figure was seen for the first time in any file, whatever time the row names."""
    seen: dict[str, datetime] = {}
    for path in paths:
        for r in _rows(path):
            if r["kind"] == "value" and r["actual"]:
                t = datetime.fromisoformat(r["seen_utc"])
                seen[r["value_id"]] = min(t, seen.get(r["value_id"], t))
    return seen


def running(paths: Iterable[Path]) -> list[tuple[datetime, datetime]]:
    """From the first to the last heartbeat of each run of the script, silence and lost connections in between included. Runs of
    the first script version, which could not tell whether the calendar was loaded (no change id), do not count."""
    periods = []
    for path in paths:
        beats = [datetime.fromisoformat(r["seen_utc"]) for r in _rows(path) if r["kind"] == "heartbeat" and r["actual"]]
        if beats:
            periods.append((min(beats), max(beats)))
    return periods


def verdict(expected: list[Expected], seen: dict[str, datetime], periods: list[tuple[datetime, datetime]], older: list[Release]) -> str:
    entry = timedelta(seconds=MAX_P90_S)
    begin, end = min((a for a, _ in periods), default=None), max((b for _, b in periods), default=None)
    due = [] if begin is None or end is None else [e for e in expected if begin <= e.scheduled and e.scheduled + entry <= end]
    sample: list[Expected] = []
    missed = 0
    final: datetime | None = None
    for t in sorted({e.scheduled for e in due}):  # figures due at the same time enter together
        now = [e for e in due if e.scheduled == t]
        if any(a <= t and t + entry <= b for a, b in periods):
            sample += now
        else:
            missed += len(now)
        if _enough(len(sample), len({(e.scheduled, e.currency) for e in sample})):
            final = t + entry
            break
    counts = f"{len(sample)} figures at {len({(e.scheduled, e.currency) for e in sample})} moments, {missed} not measured because the script was off"
    if not sample:
        return f"{counts}; nothing to judge yet"
    delays = [(seen[e.value_id] - e.scheduled).total_seconds() if e.value_id in seen else math.inf for e in sample]
    passed, text = _judge([d if d <= MAX_P90_S else math.inf for d in delays])
    old_final, old_passed, old_text = first_rule(older)
    old = f"older rule: {old_text}" + (f", final {old_final:%Y-%m-%d %H:%M}, {'PASSED' if old_passed else 'FAILED'}" if old_final else "")
    if final is None:
        return f"{counts}; {text}; {MIN_RELEASES} figures at {MIN_MOMENTS} moments needed for a verdict\n{old}"
    if old_final and old_final < final and not old_passed:
        passed = False
    result = "FAILED" if not passed else "PASSED" if missed <= MAX_NOT_MEASURED * (missed + len(sample)) else "NOT ACCEPTED, too much was not measured"
    return f"{counts}; {text}; FINAL {final:%Y-%m-%d %H:%M}: {result}\n{old}"


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    files = sorted(folder.glob("calendar_*.csv"))
    all_releases = releases(files)
    for x in all_releases:
        if x.importance >= 2 and x.currency in CURRENCIES:
            print(f"{x.scheduled:%Y-%m-%d %H:%M} {x.currency} {x.importance} {x.delay_s:7.0f} s  {x.name}")
    print(verdict(timetable(folder.glob("schedule_*.csv")), first_seen(files), running(files), all_releases))
    print(clock(files))
