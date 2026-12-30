"""Decision process on the computer with MT5. Only the counting phase exists: decisions are written, nothing after them is read.

    python -m vektorix.adapters.news.decide run DIR TERMINAL_EXE [HOURS] [--calendar]   # follows the news journal over ssh
    python -m vektorix.adapters.news.decide report DIR                     # weekly numbers, without directions

DIR/news is a verified copy of the news journal, DIR/decisions the journal of this process. ``--calendar`` also sends MT5 calendar reports to roompc.
"""

from __future__ import annotations

import queue
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from vektorix.adapters.news.calendar_feed import Health, watch
from vektorix.adapters.news.clock import utc_minus_local
from vektorix.adapters.news.journal import Journal, Mirror, read
from vektorix.adapters.news.rule import (
    ASSETS,
    DECISION_DELAY_S,
    HOLD_MS,
    Prices,
    UpTo,
    decide,
    ineligible,
)
from vektorix.adapters.news.version import version

TRANSPORT_S = 2.0  # for answers written just before the deadline to arrive here
MAX_LATE_S = 60.0
MAX_CLOCK_ERROR_S, MAX_CLOCK_AGE_S = 2.0, 600.0
SIDES = ("agent", "rule")
NEEDED_PER_WEEK = 7.7
FOLLOW = "cd ~/.work/research/news-agent/code && exec ~/.work/shared/envs/news-agent/bin/python -m vektorix.adapters.news.journal follow ../data/collect"


class Decider:
    """No network and no threads: ``receive`` takes journal lines, ``step`` writes the decisions that are due."""

    def __init__(self, folder: Path, now: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self.now = now
        self.mirror, self.journal = Mirror(folder / "news"), Journal(folder / "decisions")
        self.version = version()
        self.news_clock: tuple[datetime, float | None] | None = None
        self.news_version: str | None = None
        self.local_clock: tuple[datetime, float | None] | None = None
        self.server: tuple[datetime, Any, Prices] | None = None  # when measured, ServerClock, prices that use it
        self.waiting: dict[int, dict[str, Any]] = {}
        self.busy: dict[tuple[str, str], int] = {}
        done = {r["data"]["item"] for r in self.journal.records if r["type"] == "decision"}
        for r in self.journal.records:
            if r["type"] == "decision":
                self._occupy(r["data"])
        first_run = not self.journal.records
        for r in self.mirror.records:
            self._take(r)
        self.waiting = {k: v for k, v in self.waiting.items() if k not in done and not first_run}
        self.mirror.records.clear()
        self.journal.append("start", {"version": self.version, "count_only": True, "news_seq": self.mirror.seq, "news_head": self.mirror.head})
        self._skip_before = self.now().timestamp() if first_run else None  # nothing older than the very first start is a missed item

    def receive(self, line: bytes) -> None:
        self._take(self.mirror.add(line))

    def _take(self, r: dict[str, Any]) -> None:
        d, kind = r["data"], r["type"]
        if kind in ("start", "heartbeat"):
            self.news_clock = (datetime.fromisoformat(r["ts"]), d.get("utc_minus_local_s"))
            if kind == "start":
                self.news_version = d.get("version") if d.get("ai") else None
        elif kind == "item" and not ineligible(d):
            self.waiting[r["seq"]] = {"item": d, "due": datetime.fromisoformat(d["first_seen"]).timestamp() + DECISION_DELAY_S}
        elif kind in ("triage", "analysis", "ai_error") and d["item"] in self.waiting:
            w = self.waiting[d["item"]]
            if kind != "ai_error" and datetime.fromisoformat(r["ts"]).timestamp() <= w["due"]:
                w[kind] = d["answer"]

    def step(self) -> int:
        """Writes every decision whose time has come. Returns how many."""
        due = [k for k, w in self.waiting.items() if self.now().timestamp() >= w["due"] + TRANSPORT_S]
        written = 0
        for seq in due:
            w = self.waiting.pop(seq)
            if self._skip_before is not None and w["due"] < self._skip_before:
                continue
            self._decide(seq, w)
            written += 1
        return written

    def _decide(self, seq: int, w: dict[str, Any]) -> None:
        at = self.now()
        late = at.timestamp() - w["due"]
        skip, clocks = self._clocks(at)
        if self.news_version != self.version:
            skip = "VERSION"
        elif late > MAX_LATE_S:
            skip = "MISSED"
        elif "triage" not in w or (w["triage"]["relevant"] and "analysis" not in w):
            skip = "NO_AI_ANSWER"
        data: dict[str, Any] = {"item": seq, "version": self.version, "count_only": True, "at_ms": int(at.timestamp() * 1000), "clocks": clocks, "skip": skip}
        if not skip:
            assert self.server is not None
            prices = UpTo(self.server[2], data["at_ms"])
            data["assets"] = decide(w["item"], w["triage"], w.get("analysis"), prices, self.busy)
        self.journal.append("decision", data)
        self._occupy(data)

    def _occupy(self, decision: dict[str, Any]) -> None:
        """Without results a stop is not known, so a position counts as open for the full 4 hours."""
        for asset, a in decision.get("assets", {}).items():
            for side in SIDES:
                if a[side]["side"]:
                    self.busy[side, asset] = decision["at_ms"] + HOLD_MS

    def _clocks(self, at: datetime) -> tuple[str, dict[str, float | None]]:
        server = self.server and (self.server[0], self.server[1].ahead_ms / 1000)
        found: dict[str, float | None] = {}
        for name, reading in (("news", self.news_clock), ("local", self.local_clock), ("server", server)):
            fresh = reading is not None and (at - reading[0]).total_seconds() <= MAX_CLOCK_AGE_S
            found[name] = reading[1] if reading is not None and fresh else None
        return ("" if all(v is not None and abs(v) <= MAX_CLOCK_ERROR_S for v in found.values()) else "CLOCK"), found


def _listen(lines: queue.Queue[bytes], after: Callable[[], int], host: str = "roompc") -> None:
    """Reads the news journal over ssh for ever; after a broken connection it asks again from the last record it has."""
    while True:
        command = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15", host, f"{FOLLOW} {after()}"]
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as p:
            assert p.stdout is not None
            for line in p.stdout:
                if line.endswith(b"\n"):  # not the half of a line that a broken connection leaves
                    lines.put(line)
        lines.put(b"")  # the reader empties the queue before the next connection asks for its position
        lines.join()
        time.sleep(10)


def run(folder: Path, terminal: str, hours: float | None, calendar: bool = False) -> int:
    import MetaTrader5 as mt5

    from vektorix.adapters.mt5.news_prices import Mt5Prices, measure_clock

    d = Decider(folder)
    begin, lines, next_beat = time.monotonic(), queue.Queue[bytes](), 0.0
    threading.Thread(target=_listen, args=(lines, lambda: d.mirror.seq), daemon=True).start()
    feed, health = None, Health()
    if calendar:
        files = Path(terminal).parent / "MQL5" / "Files" / "news"
        note = lambda guid, details: d.journal.append("calendar", {"guid": guid, **details})  # noqa: E731
        feed = threading.Thread(target=watch, args=(files, note, threading.Event(), health), daemon=True)
        feed.start()
    while hours is None or time.monotonic() - begin < hours * 3600:
        if time.monotonic() >= next_beat:
            d.local_clock = (d.now(), utc_minus_local())
            if mt5.initialize(terminal, portable=True, timeout=15_000) and all(mt5.symbol_select(a, True) for a in ASSETS):
                clock = measure_clock(mt5, 5.0)
                if clock:
                    d.server = (d.now(), clock, Mt5Prices(mt5, clock))
            shown = d.server and {"zone_s": d.server[1].zone_ms / 1000, "ahead_s": d.server[1].ahead_ms / 1000, "at": d.server[0].isoformat(timespec="seconds")}
            state = "off" if feed is None else "FEED_DIED" if not feed.is_alive() else health.problem(time.time()) or "ok"
            d.journal.append("heartbeat", {"calendar": state, "news_seq": d.mirror.seq, "news_head": d.mirror.head, "utc_minus_local_s": d.local_clock[1], "server_clock": shown, "waiting": len(d.waiting)})
            print(f"{d.now():%Y-%m-%d %H:%M:%S} up {(time.monotonic() - begin) / 60:.0f} min, news record {d.mirror.seq}, waiting {len(d.waiting)}, calendar {state}, server clock {shown}", flush=True)
            next_beat = time.monotonic() + 240
        try:
            line = lines.get(timeout=0.25)
        except queue.Empty:
            pass
        else:
            if line:
                d.receive(line)
            lines.task_done()
        d.step()
    d.journal.append("stop", {"reason": "time is up"})
    mt5.shutdown()
    return 0


def report(folder: Path) -> str:
    """Counts only. Directions stay in the journal and are not shown while counting."""
    weeks: dict[str, Counter[str]] = defaultdict(Counter)
    reasons: dict[str, Counter[str]] = {s: Counter() for s in SIDES}
    skips: Counter[str] = Counter()
    feed: Counter[str] = Counter()
    sent: dict[str, bool] = {}
    delays: dict[str, list[float]] = {"mt5_delay_s": [], "gather_s": []}
    first = last = None
    for r in read(folder / "decisions"):
        when = datetime.fromisoformat(r["ts"])
        first, last = first or when, when
        if r["type"] == "heartbeat":
            feed[r["data"].get("calendar", "off")] += 1
        elif r["type"] == "calendar":
            sent[r["data"]["guid"]] = r["data"]["sent"]
            for name, values in delays.items():
                values.append(r["data"][name])
        if r["type"] != "decision":
            continue
        skips[r["data"]["skip"] or "decided"] += 1
        for asset, a in r["data"].get("assets", {}).items():
            for side in SIDES:
                reasons[side][a[side]["reason"] or "TRADE"] += 1
                if a[side]["side"]:
                    weeks[f"{when:%G-W%V}"][f"{side} {asset}"] += 1
                    weeks[f"{when:%G-W%V}"][side] += 1
    if first is None or last is None:
        return "no records"
    spent, errors, arrived = 0.0, Counter[str](), set[str]()
    for r in read(folder / "news"):
        spent += r["data"].get("cost_usd", 0.0)
        if r["type"] == "item" and r["data"]["source"] == "mt5_calendar":
            arrived.add(r["data"]["guid"])
        if r["type"] == "ai_error":
            errors[f"{r['data']['step']}: {r['data']['error']}"] += 1
    length = max((last - first).total_seconds() / 604_800, 1e-9)
    trades = sum(w["agent"] for w in weeks.values())
    lines = [f"{length * 7:.1f} days, news items: {dict(skips)}"]
    lines += [f"{week}  " + "  ".join(f"{k} {n}" for k, n in sorted(c.items())) for week, c in sorted(weeks.items())]
    lines += [f"{side}: {dict(c.most_common())}" for side, c in reasons.items()]
    lines.append(f"agent trades per week: {trades / length:.1f}, needed {NEEDED_PER_WEEK}" + ("" if length >= 2 else " (two full weeks needed for a verdict)"))
    beats, on = sum(feed.values()), {k: n for k, n in feed.items() if k != "off"}
    if on:
        bad = {k: f"{n / beats:.0%}" for k, n in on.items() if k != "ok"}
        lines.append(f"calendar: working {on.get('ok', 0) / beats:.0%} of the time, problems {bad or 'none'}, "
                     f"reports {len(sent)}, not sent {sum(not ok for ok in sent.values())}, sent but not arrived {len({g for g, ok in sent.items() if ok} - arrived)}")
    if sent:
        shown = [f"{label} median {statistics.median(v):.0f} s, worst {max(v):.0f} s" for label, v in (("MT5", delays["mt5_delay_s"]), ("gathering", delays["gather_s"]))]
        lines.append(f"calendar delay: {'; '.join(shown)}")
    lines.append(f"AI: ${spent:.2f}, errors {dict(errors)}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    calendar = "--calendar" in argv
    argv = [a for a in argv if a != "--calendar"]
    if len(argv) in (3, 4) and argv[0] == "run":
        return run(Path(argv[1]), argv[2], float(argv[3]) if len(argv) == 4 else None, calendar)
    if len(argv) == 2 and argv[0] == "report":
        print(report(Path(argv[1])))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
