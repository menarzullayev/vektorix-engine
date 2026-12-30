"""Turns fresh rows of the MT5 calendar file into news items for the collector on roompc.

Runs next to the decision process (``decide run ... --calendar``), off until the delay measurement has passed (specification,
section 3). All figures of one country released at the same minute become one item: the consumer price report is one story.
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import threading
import time
from collections.abc import Callable, Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

COUNTRIES = {"US": ("US", "USD"), "EU": ("Euro area", "EUR"), "DE": ("Germany", "EUR"), "GB": ("UK", "GBP")}
# MT5 delivers the figures of one report one by one: 10 figures in 44 s, 3 to 5 s apart (measured on 2026-12-30)
QUIET_S, MAX_GATHER_S = 8.0, 60.0
MAX_ROW_AGE_S = 60.0
INBOX = "~/.work/research/news-agent/data/inbox"
_UNITS = {"CALENDAR_UNIT_PERCENT": "%"}
_MULTIPLIERS = {"CALENDAR_MULTIPLIER_THOUSANDS": "K", "CALENDAR_MULTIPLIER_MILLIONS": "M", "CALENDAR_MULTIPLIER_BILLIONS": "B", "CALENDAR_MULTIPLIER_TRILLIONS": "T"}


MAX_SILENCE_S = 420.0  # the script writes a heartbeat every 300 s


class Health:
    """Is the calendar file alive? Read from the heartbeats that the MT5 script writes."""

    def __init__(self) -> None:
        self._beat: float | None = None
        self._connected, self._loaded = False, False

    def row(self, r: dict[str, str]) -> None:
        if r["kind"] == "heartbeat":
            self._beat = datetime.fromisoformat(r["seen_utc"]).timestamp()
            self._connected, self._loaded = r["importance"] == "1", r["actual"] not in ("", "0")

    def problem(self, now: float) -> str:
        if self._beat is None:
            return "NO_HEARTBEAT"
        if now - self._beat > MAX_SILENCE_S:
            return "STOPPED"
        if not self._connected:
            return "NOT_CONNECTED"
        return "" if self._loaded else "NOT_LOADED"


def traded_events() -> frozenset[str]:
    """Fixed list: every event of the four countries that MT5 rated moderate or high on 2026-12-30 and that has an exact time."""
    with (Path(__file__).parent / "calendar_events.csv").open(encoding="utf-8", newline="") as f:
        return frozenset(r["event_id"] for r in csv.DictReader(f))


def _number(text: str, unit: str) -> str:
    kind, _, multiplier = unit.partition("|")
    return f"{float(text):.6f}".rstrip("0").rstrip(".") + _MULTIPLIERS.get(multiplier, "") + _UNITS.get(kind, "")


def _sentence(r: dict[str, str]) -> str:
    text = f"{r['name']} {_number(r['actual'], r['unit'])} (forecast {_number(r['forecast'], r['unit'])}"
    if r["previous"]:
        text += f", previous {_number(r['previous'], r['unit'])}"
    if r["revised"]:
        text += f" revised to {_number(r['revised'], r['unit'])}"
    return text + ")"


class Gatherer:
    """``row`` takes calendar rows as they appear; ``ready`` gives the reports that are complete."""

    def __init__(self, events: Iterable[str]) -> None:
        self._events, self._seen = frozenset(events), set[str]()
        self._open: dict[tuple[str, str], list[dict[str, str]]] = {}
        self._times: dict[tuple[str, str], tuple[float, float]] = {}  # first and latest figure of the report, listed or not

    def row(self, r: dict[str, str], now: float) -> None:
        """A first figure with a forecast of a listed event, seen just now; anything else is ignored."""
        if r["kind"] != "value" or not r["actual"] or r["value_id"] in self._seen:
            return
        self._seen.add(r["value_id"])
        key = (r["scheduled_utc"], r.get("country", ""))
        self._times[key] = (self._times.get(key, (now, now))[0], now)
        age = now - datetime.fromisoformat(r["seen_utc"]).timestamp()
        if r["event_id"] not in self._events or r.get("country") not in COUNTRIES or not r["forecast"] or age > MAX_ROW_AGE_S:
            return
        self._open.setdefault(key, []).append(r)

    def ready(self, now: float) -> list[dict[str, Any]]:
        done = [k for k in self._open if now - self._times[k][1] >= QUIET_S or now - self._times[k][0] >= MAX_GATHER_S]
        out = []
        for key in done:
            scheduled, country = key
            first = self._times.pop(key)[0]
            rows = sorted(self._open.pop(key), key=lambda r: (-int(r["importance"]), r["value_id"]))
            name, currency = COUNTRIES[country]
            out.append({
                "guid": hashlib.sha256("|".join([scheduled, country, *(r["value_id"] for r in rows)]).encode()).hexdigest()[:24],
                "title": f"{name}: " + "; ".join(_sentence(r) for r in rows[:3]), "summary": "; ".join(_sentence(r) for r in rows),
                "published": scheduled, "currency": currency,
                "mt5_delay_s": round(first - datetime.fromisoformat(scheduled).timestamp(), 1), "gather_s": round(now - first, 1),
            })
        return out


def newest_rows(folder: Path, state: dict[str, Any]) -> list[dict[str, str]]:
    """Whole lines added to the newest calendar file since the last call; ``state`` remembers the place."""
    files = sorted(folder.glob("calendar_*.csv"))
    if not files:
        return []
    if state.get("file") != files[-1]:
        state.update(file=files[-1], offset=0, head=None)
    with files[-1].open("rb") as f:
        f.seek(state["offset"])
        data = f.read()
    whole = data[: data.rfind(b"\n") + 1]
    state["offset"] += len(whole)
    lines = whole.decode("utf-8", "replace").splitlines()
    if state["head"] is None and lines:
        state["head"] = lines.pop(0).split("\t")
    return [r for x in lines if len(r := dict(zip(state["head"], x.split("\t"), strict=False))) == len(state["head"])]


def send(item: dict[str, Any], host: str = "roompc") -> None:
    """Written under another name first, so the collector never reads half a file."""
    name = f"{INBOX}/{item['guid']}"
    command = f"mkdir -p {INBOX} && cat > {name}.part && mv {name}.part {name}.json"
    subprocess.run(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", host, command], input=json.dumps(item).encode(), check=True, timeout=30, capture_output=True)


def watch(folder: Path, report: Callable[[str, dict[str, Any]], None], stop: threading.Event, health: Health) -> None:
    """``report(guid, details)`` is called for every item sent or lost."""
    gatherer, state = Gatherer(traded_events()), dict[str, Any]()
    while not stop.wait(0.5):
        now = time.time()
        for r in newest_rows(folder, state):
            health.row(r)
            gatherer.row(r, now)
        for item in gatherer.ready(now):
            details = {k: item[k] for k in ("title", "mt5_delay_s", "gather_s")}
            try:
                send(item)
                report(item["guid"], {**details, "sent": True})
            except (OSError, subprocess.SubprocessError) as e:
                report(item["guid"], {**details, "sent": False, "error": type(e).__name__})
