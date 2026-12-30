"""News collector: polls the sources, drops repeats, writes every new item with the time it was first seen.

    python -m vektorix.adapters.news.collect run DIR [MINUTES] [--ai]   # one process per folder; without MINUTES until stopped
    python -m vektorix.adapters.news.collect report DIR          # items and publication delay per source
"""

from __future__ import annotations

import http.client
import json
import statistics
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from vektorix.adapters.news.analyst import Analyst
from vektorix.adapters.news.clock import utc_minus_local
from vektorix.adapters.news.feeds import (
    MAX_BYTES,
    SOURCES,
    SUMMARY_CHARS,
    TITLE_CHARS,
    Item,
    Source,
    clean,
    parse,
    same_story,
    words,
)
from vektorix.adapters.news.journal import Journal, read
from vektorix.adapters.news.key import load
from vektorix.adapters.news.rule import CURRENCY_ASSETS
from vektorix.adapters.news.version import version

USER_AGENT = "news-research-collector/0.1"
HEARTBEAT_S = 300
MAX_BACKOFF_S = 3600
SOCKET_TIMEOUT_S, ANSWER_DEADLINE_S = 20.0, 45.0  # silence on the line; the whole answer
STORY_WINDOW = timedelta(hours=24)


class Store:
    """Decides what is new and journals it. The journal is the only state, so a restart forgets nothing."""

    def __init__(self, journal: Journal) -> None:
        self.journal = journal
        self._lock = threading.Lock()
        self.on_item: Callable[[dict[str, Any]], None] = lambda _record: None
        self._known: set[tuple[str, str]] = set()
        self._stories: deque[tuple[datetime, int, frozenset[str], str]] = deque()
        for r in journal.records:
            if r["type"] == "item":
                self._remember(r)

    def _remember(self, record: dict[str, Any]) -> None:
        d = record["data"]
        self._known.add((d["source"], d["guid"]))
        if d["dup_of"] is None:
            self._stories.append((datetime.fromisoformat(d["first_seen"]), record["seq"], words(d["title"]), d["title"]))

    def add(self, source: str, items: list[Item], seen: datetime, backlog: bool, currency: str | None = None) -> int:
        """``backlog``: the first answer since the start. What was already in the feed then has no known first-seen time."""
        new = 0
        with self._lock:
            while self._stories and seen - self._stories[0][0] > STORY_WINDOW:
                self._stories.popleft()
            for item in items:
                if (source, item.guid) in self._known:
                    continue
                w = words(item.title)
                # calendar reports of different countries read alike, and each comes only once
                dup = None if currency else next((seq for _, seq, other, _ in self._stories if same_story(w, other)), None)
                lag = None if item.published is None else round((seen - item.published).total_seconds(), 1)
                record = self.journal.append("item", {
                    "source": source, "guid": item.guid, "title": item.title, "summary": item.summary, "link": item.link,
                    "published": item.published and item.published.isoformat(), "first_seen": seen.isoformat(timespec="milliseconds"),
                    "lag_s": lag, "backlog": backlog, "dup_of": dup, **({"currency": currency} if currency else {}),
                })
                self._remember(record)
                self.on_item(record)
                new += 1
        return new

    def recent_titles(self, now: datetime) -> list[str]:
        """Titles of the last 24 hours without repeats, oldest first."""
        with self._lock:
            return [title for when, _, _, title in self._stories if timedelta(0) <= now - when <= STORY_WINDOW]


def _body(answer: http.client.HTTPResponse, deadline: float) -> bytes:
    """The whole answer. A server that sends a few bytes at a time never trips the socket time-out, so the total is limited too."""
    parts, size = [], 0
    while size <= MAX_BYTES:
        if time.monotonic() > deadline:
            raise TimeoutError("answer took too long")
        part = answer.read1(65536)
        if not part:
            break
        parts.append(part)
        size += len(part)
    expected = answer.headers["Content-Length"]
    if size <= MAX_BYTES and expected is not None and size < int(expected):
        raise http.client.IncompleteRead(b"", int(expected) - size)
    return b"".join(parts)


class Watcher(threading.Thread):
    def __init__(self, source: Source, store: Store, stop: threading.Event) -> None:
        super().__init__(name=source.name, daemon=True)
        self.source, self.store, self.stop_event = source, store, stop
        self.validators: dict[str, str] = {}
        self.first, self.failures = True, 0
        self.status: dict[str, Any] = {"ok": 0, "unchanged": 0, "failed": 0, "new": 0, "last_ok": None, "error": None}

    def poll(self) -> float:
        """One request. Returns the seconds to wait before the next one."""
        request = urllib.request.Request(self.source.url, headers={"User-Agent": USER_AGENT, **self.validators})
        retry_after = 0.0
        try:
            deadline = time.monotonic() + ANSWER_DEADLINE_S
            with urllib.request.urlopen(request, timeout=SOCKET_TIMEOUT_S) as answer:
                body = _body(answer, deadline)
                seen = datetime.now(UTC)
                items = parse(body)
                headers = answer.headers
            self.status["new"] += self.store.add(self.source.name, items, seen, self.first)
            self.validators = {k: headers[h] for k, h in (("If-None-Match", "ETag"), ("If-Modified-Since", "Last-Modified")) if headers[h]}
            self.status["ok"] += 1
        except urllib.error.HTTPError as e:
            if e.code != 304:
                value = e.headers.get("Retry-After") or ""
                retry_after = float(value) if value.isdigit() else 0.0
                return self._failed(f"HTTP {e.code}", retry_after)
            self.status["unchanged"] += 1
        except (OSError, http.client.HTTPException, ValueError) as e:  # network, time-out, cut-off answer, not a feed
            return self._failed(f"{type(e).__name__}: {e}"[:200], retry_after)
        self.first, self.failures = False, 0
        self.status.update(last_ok=datetime.now(UTC).isoformat(timespec="seconds"), error=None)
        return self.source.every_s

    def _failed(self, error: str, retry_after: float) -> float:
        self.failures += 1
        self.status["failed"] += 1
        self.status["error"] = error
        return max(retry_after, min(MAX_BACKOFF_S, self.source.every_s * 2.0**self.failures))

    def run(self) -> None:
        while not self.stop_event.wait(self.poll()):
            pass


def take_inbox(inbox: Path, store: Store) -> int:
    """Calendar reports that dev-pc leaves as files (``calendar_feed.py``). A file that is not one is set aside as ``.bad``."""
    new = 0
    for path in sorted(inbox.glob("*.json")):
        try:
            d = json.loads(path.read_text("utf-8"))
            if d["currency"] not in CURRENCY_ASSETS:
                raise ValueError("currency")
            published = datetime.fromisoformat(d["published"]).astimezone(UTC)
            item = Item(str(d["guid"])[:100], clean(str(d["title"]), TITLE_CHARS), clean(str(d["summary"]), SUMMARY_CHARS), "", published)
        except (OSError, ValueError, KeyError, TypeError):
            path.replace(path.with_suffix(".bad"))
            continue
        new += store.add("mt5_calendar", [item], datetime.now(UTC), backlog=False, currency=d["currency"])
        path.unlink()
    return new


def _watch_inbox(inbox: Path, store: Store, stop: threading.Event) -> None:
    while not stop.wait(0.5):
        take_inbox(inbox, store)


def run(folder: Path, minutes: float | None = None, client: Any = None) -> int:
    """``client``: Anthropic client; without it news is only collected."""
    journal = Journal(folder)
    store, stop, begin = Store(journal), threading.Event(), time.monotonic()
    analyst = Analyst(journal, client, store.recent_titles) if client else None
    if analyst:
        store.on_item = analyst.submit
    journal.append("start", {"version": version(), "ai": client is not None, "sources": [s.name for s in SOURCES], "user_agent": USER_AGENT, "utc_minus_local_s": utc_minus_local()})
    watchers = [Watcher(s, store, stop) for s in SOURCES]
    for w in watchers:
        w.start()
    inbox = threading.Thread(target=_watch_inbox, args=(folder.parent / "inbox", store, stop), name="inbox", daemon=True)
    inbox.start()
    reason = "time is up"
    try:
        while minutes is None or time.monotonic() - begin < minutes * 60:
            time.sleep(HEARTBEAT_S if minutes is None else min(HEARTBEAT_S, max(0.0, minutes * 60 - (time.monotonic() - begin))))
            dead = [t.name for t in (*watchers, inbox) if not t.is_alive()]
            journal.append("heartbeat", {"sources": {w.name: w.status for w in watchers}, "dead": dead, "utc_minus_local_s": utc_minus_local()})
            print(f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S} up {(time.monotonic() - begin) / 60:.0f} min, new items "
                  f"{sum(w.status['new'] for w in watchers)}, failing: {[w.name for w in watchers if w.failures] or 'none'}", flush=True)
            if dead:
                reason = f"watcher died: {dead}"
                break
    except KeyboardInterrupt:
        reason = "interrupted"
    stop.set()
    if analyst:
        analyst.close()
    journal.append("stop", {"reason": reason})
    return int(reason.startswith("watcher"))


def report(folder: Path) -> str:
    rows: dict[str, list[dict[str, Any]]] = {s.name: [] for s in SOURCES}
    for r in read(folder):
        if r["type"] == "item":
            rows.setdefault(r["data"]["source"], []).append(r["data"])
    lines = ["source         items  live  repeats  delay median  p90 (s, live items)"]
    for name, items in rows.items():
        live = [d for d in items if not d["backlog"]]
        lag = sorted(d["lag_s"] for d in live if d["lag_s"] is not None)
        delay = f"{statistics.median(lag):12.0f} {lag[min(len(lag) - 1, int(len(lag) * 0.9))]:5.0f}" if lag else "           -     -"
        lines.append(f"{name:14} {len(items):5} {len(live):5} {sum(d['dup_of'] is not None for d in live):8} {delay}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    ai = "--ai" in argv
    argv = [a for a in argv if a != "--ai"]
    if len(argv) in (2, 3) and argv[0] == "run":
        client = None
        if ai:
            import anthropic

            key = load()
            if key is None:
                print("no API key: python -m vektorix.adapters.news.key check")
                return 1
            client = anthropic.Anthropic(api_key=key, max_retries=0)
        return run(Path(argv[1]), float(argv[2]) if len(argv) == 3 else None, client)
    if len(argv) == 2 and argv[0] == "report":
        print(report(Path(argv[1])))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
