from __future__ import annotations

import http.server
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from email.message import Message
from pathlib import Path
from typing import Any

import pytest

from vektorix.adapters.news import collect
from vektorix.adapters.news.feeds import SOURCES, Item, Source, parse, same_story, words
from vektorix.adapters.news.journal import Journal, read

pytestmark = pytest.mark.unit
T0 = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)


def rss(*items: str) -> bytes:
    return ('<?xml version="1.0"?><rss version="2.0"><channel>' + "".join(f"<item>{i}</item>" for i in items) + "</channel></rss>").encode()


def item(n: int, title: str = "") -> Item:
    return Item(f"g{n}", title or f"unique headline number{n} alpha{n} beta{n} gamma{n}", "", "", T0 - timedelta(seconds=30))


# --- feeds
def test_parse_strips_markup_and_reads_every_date_form() -> None:
    body = rss(
        "<title><![CDATA[ Fed <b>cuts</b> &amp; holds ]]></title><guid>1</guid><description>&lt;p&gt;text&lt;script&gt;x()&lt;/script&gt;&lt;/p&gt;</description>"
        "<pubDate>Wed, 23 Dec 2026 08:30:00 EST</pubDate>",
        "<title>B</title><link>http://b</link><pubDate>Tue, 29 Dec 2026 09:52:26 Z</pubDate>",
        "<title>C</title><guid>3</guid><pubDate>yesterday</pubDate>",
        "<guid>no title</guid>",
    )
    c, b, a = parse(b"\xef\xbb\xbf" + body)
    assert (a.title, a.summary, a.published) == ("Fed cuts & holds", "text", datetime(2026, 12, 23, 13, 30, tzinfo=UTC))
    assert (b.guid, b.published) == ("http://b", datetime(2026, 12, 29, 9, 52, 26, tzinfo=UTC))
    assert c.published is None


@pytest.mark.parametrize("body", [b"<html><body>Access Denied</body></html>", b"", b"<rss><channel><item>",
                                  b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>', b"<rss>" + b" " * 3_000_001 + b"</rss>"])
def test_parse_refuses_what_is_not_a_feed(body: bytes) -> None:
    with pytest.raises(ValueError):
        parse(body)


def test_same_story() -> None:
    a = words("US CPI rises 0.3% in December vs 0.2% expected")
    assert same_story(a, words("US CPI rises 0.3% in December versus 0.2% expected"))
    assert not same_story(a, words("US CPI rises 0.4% in January, core at 3.1%"))
    assert not same_story(words("Fed minutes"), words("Fed minutes"))  # too short to tell


def test_no_source_is_polled_faster_than_once_a_minute() -> None:
    assert all(s.every_s >= 60 and s.url.startswith("https://") for s in SOURCES)
    assert len({s.name for s in SOURCES}) == len(SOURCES)


# --- journal
def test_journal_continues_after_reopening_and_verifies(tmp_path: Path) -> None:
    Journal(tmp_path).append("a", {"x": "ö"})
    j = Journal(tmp_path)
    j.append("b", {})
    assert [(r["seq"], r["type"]) for r in read(tmp_path)] == [(0, "a"), (1, "b")]


@pytest.mark.parametrize("attack", ["edit", "delete", "swap", "garbage"])
def test_tampering_is_found(tmp_path: Path, attack: str) -> None:
    j = Journal(tmp_path)
    for n in range(4):
        j.append("n", {"n": n})
    path = next(tmp_path.glob("*.jsonl"))
    lines = path.read_text("utf-8").splitlines()
    if attack == "edit":
        lines[1] = lines[1].replace('"n":1', '"n":9')
    elif attack == "delete":
        del lines[1]
    elif attack == "swap":
        lines[1], lines[2] = lines[2], lines[1]
    else:
        lines[1] = lines[1][:20]
    path.write_text("\n".join(lines) + "\n", "utf-8")
    with pytest.raises(ValueError):
        list(read(tmp_path))


@pytest.mark.parametrize("newline", [b"", b"\n"])
def test_a_line_cut_off_by_a_power_failure_is_recorded_not_hidden(tmp_path: Path, newline: bytes) -> None:
    Journal(tmp_path).append("a", {})
    path = next(tmp_path.glob("*.jsonl"))
    with path.open("ab") as f:
        f.write(b'{"seq":1,"da' + newline)
    with pytest.raises(ValueError):
        list(read(tmp_path))
    Journal(tmp_path).append("b", {})
    assert [r["type"] for r in read(tmp_path)] == ["a", "recovered", "b"]
    Journal(tmp_path).append("c", {})
    assert [r["type"] for r in read(tmp_path)] == ["a", "recovered", "b", "c"]


def test_a_second_writer_is_noticed(tmp_path: Path) -> None:
    a, b = Journal(tmp_path), Journal(tmp_path)
    a.append("a", {})
    b.append("b", {})
    with pytest.raises(RuntimeError):
        a.append("c", {})


# --- collector
def items_of(folder: Path) -> list[dict[str, Any]]:
    return [r["data"] for r in read(folder) if r["type"] == "item"]


def test_an_item_is_stored_once_also_after_a_restart(tmp_path: Path) -> None:
    store = collect.Store(Journal(tmp_path))
    assert store.add("fed", [item(1), item(2)], T0, backlog=True) == 2
    assert store.add("fed", [item(1), item(2), item(3)], T0, backlog=False) == 1
    store = collect.Store(Journal(tmp_path))
    assert store.add("fed", [item(1), item(3)], T0, backlog=True) == 0
    assert [(d["guid"], d["backlog"], d["lag_s"]) for d in items_of(tmp_path)] == [("g1", True, 30.0), ("g2", True, 30.0), ("g3", False, 30.0)]


def test_a_repeat_from_another_source_points_to_the_first_one_for_24_hours(tmp_path: Path) -> None:
    store = collect.Store(Journal(tmp_path))
    title = "ECB raises deposit rate by 25 basis points"
    store.add("ecb", [item(1, title)], T0, backlog=False)
    store.add("fxstreet", [item(2, title + " today")], T0 + timedelta(hours=1), backlog=False)
    store.add("fxstreet", [item(3, title)], T0 + timedelta(hours=25), backlog=False)
    assert [d["dup_of"] for d in items_of(tmp_path)] == [None, 0, None]


class Answer:
    def __init__(self, body: bytes) -> None:
        self.body, self.headers = body, Message()
        self.headers["ETag"] = '"v1"'

    def __enter__(self) -> Answer:
        return self

    def __exit__(self, *_: object) -> None: ...

    def read1(self, _limit: int) -> bytes:
        part, self.body = self.body, b""
        return part


def test_poll_sends_validators_and_backs_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    retry = Message()
    retry["Retry-After"] = "7200"
    answers: list[Any] = [
        urllib.error.URLError("down"), Answer(b"<html>blocked</html>"), Answer(rss("<title>one two three four</title><guid>1</guid>")),
        urllib.error.HTTPError("u", 304, "", Message(), None), Answer(rss("<title>five six seven eight</title><guid>2</guid>")),
        urllib.error.HTTPError("u", 429, "", retry, None),
    ]
    sent: list[dict[str, str]] = []

    def urlopen(request: urllib.request.Request, timeout: float) -> Answer:
        sent.append(dict(request.header_items()))
        a = answers[len(sent) - 1]
        if isinstance(a, Exception):
            raise a
        return a  # type: ignore[no-any-return]

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    w = collect.Watcher(SOURCES[0], collect.Store(Journal(tmp_path)), threading.Event())
    assert [w.poll() for _ in answers] == [120, 240, 60, 60, 60, 7200]
    assert "If-none-match" not in sent[2] and sent[3]["If-none-match"] == '"v1"'
    assert (w.status["failed"], w.status["ok"], w.status["unchanged"], w.status["new"]) == (3, 2, 1, 2)
    # an outage before the first answer must not make old items look fresh
    assert [d["backlog"] for d in items_of(tmp_path)] == [True, False]


def test_run_and_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(collect, "utc_minus_local", lambda: 0.25)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *_a, **_k: Answer(rss("<title>one two three four</title><guid>1</guid>")))
    assert collect.main(["run", str(tmp_path), "0.01"]) == 0
    kinds = [r["type"] for r in read(tmp_path)]
    assert kinds[0] == "start" and kinds[-2:] == ["heartbeat", "stop"]
    assert [r["data"]["utc_minus_local_s"] for r in read(tmp_path) if r["type"] in ("start", "heartbeat")] == [0.25, 0.25]
    assert collect.main(["report", str(tmp_path)]) == 0
    assert "fed" in capsys.readouterr().out
    assert json.loads(next(tmp_path.glob("*.jsonl")).read_text("utf-8").splitlines()[0])["seq"] == 0


# --- answers that break off, over a real socket
GOOD = rss("<title>one two three four</title><guid>1</guid>")
Send = Callable[[http.server.BaseHTTPRequestHandler], None]


@pytest.fixture
def serve() -> Iterator[Callable[[list[Send]], str]]:
    servers: list[http.server.ThreadingHTTPServer] = []

    def start(answers: list[Send]) -> str:
        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self) -> None:
                self.close_connection = True
                answers.pop(0)(self)

            def log_message(self, *_: object) -> None: ...

        servers.append(http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        servers[-1].daemon_threads = True
        threading.Thread(target=servers[-1].serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{servers[-1].server_port}/"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def good(h: http.server.BaseHTTPRequestHandler) -> None:
    h.send_response(200)
    h.send_header("Content-Length", str(len(GOOD)))
    h.end_headers()
    h.wfile.write(GOOD)


def cut_off_length(h: http.server.BaseHTTPRequestHandler) -> None:
    h.send_response(200)
    h.send_header("Content-Length", str(len(GOOD)))
    h.end_headers()
    h.wfile.write(GOOD[: len(GOOD) // 2])


def cut_off_chunk(h: http.server.BaseHTTPRequestHandler) -> None:
    h.send_response(200)
    h.send_header("Transfer-Encoding", "chunked")
    h.end_headers()
    h.wfile.write(b"400\r\n" + GOOD[:40])


def silent(h: http.server.BaseHTTPRequestHandler) -> None:
    h.send_response(200)
    h.send_header("Content-Length", str(len(GOOD)))
    h.end_headers()
    h.wfile.write(GOOD[:40])
    h.wfile.flush()
    time.sleep(1.5)


def drip(h: http.server.BaseHTTPRequestHandler) -> None:
    h.send_response(200)
    h.send_header("Content-Length", str(len(GOOD)))
    h.end_headers()
    for n in range(15):
        h.wfile.write(GOOD[n : n + 1])
        h.wfile.flush()
        time.sleep(0.1)


@pytest.mark.parametrize("broken", [cut_off_length, cut_off_chunk, silent, drip])
def test_a_broken_answer_is_a_failure_that_is_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, serve: Callable[[list[Send]], str], broken: Send
) -> None:
    monkeypatch.setattr(collect, "SOCKET_TIMEOUT_S", 0.5)
    monkeypatch.setattr(collect, "ANSWER_DEADLINE_S", 0.8)
    w = collect.Watcher(Source("fed", serve([broken, good]), 60), collect.Store(Journal(tmp_path)), threading.Event())
    begin = time.monotonic()
    assert w.poll() == 120
    assert time.monotonic() - begin < 1.4
    assert (w.failures, w.status["failed"], w.status["new"]) == (1, 1, 0) and w.status["error"]
    assert w.poll() == 60
    assert (w.failures, w.status["ok"], w.status["new"], w.status["error"]) == (0, 1, 1, None)
