from __future__ import annotations

import csv
import json
import subprocess
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from tests.unit.test_news_rule import AT, YES, Market, analysis
from vektorix.adapters.news import calendar_feed
from vektorix.adapters.news.calendar_feed import Gatherer, Health, newest_rows, traded_events, watch
from vektorix.adapters.news.collect import Store, take_inbox
from vektorix.adapters.news.feeds import Item
from vektorix.adapters.news.journal import Journal, read
from vektorix.adapters.news.rule import ASSETS, UpTo, decide, ineligible

pytestmark = pytest.mark.unit
NOW = datetime(2026, 12, 30, 13, 30, 5, tzinfo=UTC)
HEAD = "kind\tseen_utc\tscheduled_utc\tvalue_id\tevent_id\tcurrency\timportance\tactual\tforecast\tprevious\trevised\tname\tcountry\tunit"


def row(vid: str, event: str = "1", name: str = "CPI m/m", **change: str) -> dict[str, str]:
    return {"kind": "value", "seen_utc": NOW.isoformat(), "scheduled_utc": "2026-12-30T13:30:00+00:00", "value_id": vid, "event_id": event, "currency": "USD",
            "importance": "3", "actual": "0.300000", "forecast": "0.200000", "previous": "0.100000", "revised": "", "name": name, "country": "US",
            "unit": "CALENDAR_UNIT_PERCENT|CALENDAR_MULTIPLIER_NONE", **change}


def gather(*rows: dict[str, str], later: float = 8) -> list[dict[str, Any]]:
    g = Gatherer({"1", "2"})
    for r in rows:
        g.row(r, NOW.timestamp())
    return g.ready(NOW.timestamp() + later)


def test_one_report_is_one_item() -> None:
    (item,) = gather(row("11"), row("12", "2", "Nonfarm Payrolls", importance="2", actual="256.0", forecast="160.0", previous="212.0", revised="227.0",
                                    unit="CALENDAR_UNIT_JOB|CALENDAR_MULTIPLIER_THOUSANDS"))
    assert item["title"] == "US: CPI m/m 0.3% (forecast 0.2%, previous 0.1%); Nonfarm Payrolls 256K (forecast 160K, previous 212K revised to 227K)"
    assert (item["published"], item["currency"]) == ("2026-12-30T13:30:00+00:00", "USD")
    assert (item["mt5_delay_s"], item["gather_s"]) == (5.0, 8.0)


def test_reports_wait_for_their_last_figure_and_countries_stay_apart() -> None:
    assert gather(row("11"), later=7.9) == []
    assert [i["currency"] for i in gather(row("11"), row("12", country="GB"), row("13", country="DE"))] == ["USD", "GBP", "EUR"]


@pytest.mark.parametrize("change", [
    {"actual": ""}, {"forecast": ""}, {"event_id": "3"}, {"country": "JP"}, {"kind": "heartbeat"}, {"seen_utc": (NOW - timedelta(seconds=61)).isoformat()},
])
def test_what_is_not_a_fresh_listed_figure_with_a_forecast_is_ignored(change: dict[str, str]) -> None:
    assert gather({**row("11"), **change}) == []


def slow(n: int, step: float) -> tuple[Gatherer, list[int]]:
    """n figures, one every ``step`` seconds, looked at every second. Returns the number of figures in each item."""
    g, sizes, t0 = Gatherer({"1", "2"}), list[int](), NOW.timestamp()
    for second in range(200):
        for i in range(n):
            if second <= i * step < second + 1:
                seen = (NOW + timedelta(seconds=i * step)).isoformat()
                g.row(row(str(100 + i), event="1" if i % 3 == 0 else "9", seen_utc=seen), t0 + i * step)
        sizes += [x["summary"].count("forecast") for x in g.ready(t0 + second)]
    return g, sizes


def test_a_report_that_comes_in_slowly_stays_one_item() -> None:
    assert slow(10, 4.5)[1] == [4]  # as measured; figures that are not on the list keep it open too
    assert slow(40, 4.5)[1] == [5, 5, 4]  # never longer than a minute, the rest follows as further items


def test_a_correction_is_not_a_second_item() -> None:
    g = Gatherer({"1"})
    g.row(row("11"), NOW.timestamp())
    assert len(g.ready(NOW.timestamp() + 8)) == 1
    g.row(row("11", actual="0.4"), NOW.timestamp() + 9)
    assert g.ready(NOW.timestamp() + 90) == []


def test_the_event_list_is_fixed_and_holds_the_big_ones() -> None:
    text = (Path(calendar_feed.__file__).parent / "calendar_events.csv").read_text("utf-8")
    assert len(traded_events()) == 291
    assert all(name in text for name in ("Nonfarm Payrolls", "Fed Interest Rate Decision", "ECB Interest Rate Decision", "BoE Interest Rate Decision"))


def test_the_event_list_follows_from_the_original_mt5_export() -> None:
    folder = Path(__file__).resolve().parents[2] / "docs" / "research" / "news-agent"
    with (folder / "mt5_events_20261230_135118.csv").open(encoding="utf-8", newline="") as f:
        export = list(csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    chosen = {r["event_id"] for r in export if r["country"] in calendar_feed.COUNTRIES and int(r["importance"]) >= 2 and r["time_mode"] == "CALENDAR_TIMEMODE_DATETIME"}
    assert traded_events() == chosen and len(export) == 507


def beat(seen: datetime, connected: str = "1", change: str = "306123520") -> dict[str, str]:
    return row("240", kind="heartbeat", seen_utc=seen.isoformat(), importance=connected, actual=change)


@pytest.mark.parametrize(("r", "later", "problem"), [
    (None, 0, "NO_HEARTBEAT"), (beat(NOW), 419, ""), (beat(NOW), 421, "STOPPED"), (beat(NOW, connected="0"), 1, "NOT_CONNECTED"),
    (beat(NOW, change="0"), 1, "NOT_LOADED"), (beat(NOW, change=""), 1, "NOT_LOADED"), (row("11"), 1, "NO_HEARTBEAT"),
])
def test_health(r: dict[str, str] | None, later: float, problem: str) -> None:
    h = Health()
    if r:
        h.row(r)
    assert h.problem(NOW.timestamp() + later) == problem


def test_watch_reports_a_report_that_could_not_be_sent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_line(_item: dict[str, Any]) -> None:
        raise subprocess.TimeoutExpired("ssh", 30)

    monkeypatch.setattr(calendar_feed, "send", no_line)
    monkeypatch.setattr(calendar_feed, "QUIET_S", 0.0)
    now = datetime.now(UTC)
    fresh = row("11", event=min(traded_events()), seen_utc=now.isoformat())
    (tmp_path / "calendar_1.csv").write_bytes("\n".join([HEAD, "\t".join(beat(now).values()), "\t".join(fresh.values()), ""]).encode())
    stop, health, notes = threading.Event(), Health(), list[dict[str, Any]]()
    t = threading.Thread(target=watch, args=(tmp_path, lambda _guid, details: notes.append(details), stop, health))
    t.start()
    end = time.monotonic() + 5
    while not notes and time.monotonic() < end:
        time.sleep(0.05)
    stop.set()
    t.join(5)
    assert [(n["sent"], n["error"]) for n in notes] == [(False, "TimeoutExpired")] and health.problem(time.time()) == ""


def test_newest_rows_reads_whole_lines_once_and_follows_a_new_file(tmp_path: Path) -> None:
    state: dict[str, Any] = {}
    assert newest_rows(tmp_path, state) == []
    line = "\t".join(row("11").values())
    a = tmp_path / "calendar_20261230_1.csv"
    a.write_bytes(f"{HEAD}\n{line}\n{line[:30]}".encode())
    assert [r["value_id"] for r in newest_rows(tmp_path, state)] == ["11"]
    a.write_bytes(f"{HEAD}\n{line}\n{line}\n".encode())
    assert len(newest_rows(tmp_path, state)) == 1 and newest_rows(tmp_path, state) == []
    (tmp_path / "calendar_20261231_1.csv").write_bytes(f"{HEAD}\n{line}\n".encode())
    assert len(newest_rows(tmp_path, state)) == 1


def test_send_passes_text_as_data_only(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], bytes]] = []
    monkeypatch.setattr(subprocess, "run", lambda command, **k: calls.append((command, k["input"])))
    (item,) = gather(row("11", name="$(rm -rf ~); `x`"))
    calendar_feed.send(item)
    ((command, body),) = calls
    assert "rm -rf" not in " ".join(command) and json.loads(body) == item


# --- on roompc
def put(inbox: Path, item: Any, name: str = "a.json") -> None:
    inbox.mkdir(exist_ok=True)
    (inbox / name).write_text(item if isinstance(item, str) else json.dumps(item), "utf-8")


def test_the_collector_takes_a_report_once(tmp_path: Path) -> None:
    (item,) = gather(row("11"))
    item["published"] = (datetime.now(UTC) - timedelta(seconds=4)).isoformat()
    store, seen = Store(Journal(tmp_path / "j")), list[dict[str, Any]]()
    store.on_item = seen.append
    store.add("bea", [Item("x", item["title"], "", "", datetime.now(UTC))], datetime.now(UTC), backlog=False)
    for _ in range(2):
        put(tmp_path / "in", item)
        take_inbox(tmp_path / "in", store)
    records = [r["data"] for r in read(tmp_path / "j") if r["data"]["source"] == "mt5_calendar"]
    assert len(records) == 1 and len(seen) == 2 and list((tmp_path / "in").iterdir()) == []
    assert records[0]["currency"] == "USD" and records[0]["dup_of"] is None and 3 < records[0]["lag_s"] < 10
    assert ineligible(records[0]) == ""


@pytest.mark.parametrize("bad", ["", "[]", '{"guid": 1}', json.dumps({"guid": "a", "title": "t", "summary": "", "published": "x", "currency": "USD"}),
                                 json.dumps({"guid": "a", "title": "t", "summary": "", "published": "2026-12-30T13:30:00+00:00", "currency": "JPY"})])
def test_a_broken_file_is_set_aside(tmp_path: Path, bad: str) -> None:
    put(tmp_path / "in", bad)
    assert take_inbox(tmp_path / "in", Store(Journal(tmp_path / "j"))) == 0
    assert [p.name for p in (tmp_path / "in").iterdir()] == ["a.bad"]


@pytest.mark.parametrize(("currency", "assets"), [("USD", set(ASSETS)), ("EUR", {"EURUSD"}), ("GBP", {"GBPUSD"})])
def test_the_rule_goes_by_currency_for_calendar_items(currency: str, assets: set[str]) -> None:
    published = datetime.fromtimestamp((AT - 180_000) / 1000, UTC).isoformat()
    r = decide({"title": "UK: war gold cpi", "published": published, "currency": currency}, YES, analysis("none"), UpTo(Market(), AT), {})
    assert {a for a in ASSETS if r[a]["rule"]["side"]} == assets
