"""Append-only journal: one JSON record per line, each carrying the hash of the record before it.

A changed, removed or inserted record breaks the chain. The chain alone does not stop somebody from rewriting the whole file,
so the head hash has to be copied to another machine every day (specification, section 7).

    python -m vektorix.adapters.news.journal DIR                 # verify the chain, print the head
    python -m vektorix.adapters.news.journal follow DIR AFTER    # print records with seq > AFTER, then every new one
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS = "0" * 64
Record = dict[str, Any]


def _digest(record: Record) -> str:
    body = {k: v for k, v in record.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _files(folder: Path) -> list[Path]:
    return sorted(folder.glob("news-????????.jsonl"))


def _parse(line: bytes) -> Record | None:
    try:
        record = json.loads(line)
    except ValueError:
        return None
    return record if isinstance(record, dict) and "hash" in record else None


def read(folder: Path, allow_cut_off: bool = False) -> Iterator[Record]:
    """Every record in order. Raises ValueError at the first record that does not fit the chain. A line cut off by a power
    failure is accepted only when the next record is the ``recovered`` record that names its hash."""
    prev, seq, broken = GENESIS, 0, b""
    for path in _files(folder):
        for number, line in enumerate(path.read_bytes().split(b"\n"), 1):
            if not line:
                continue
            where = f"{path.name}:{number}"
            record = _parse(line)
            if record is None:
                if broken:
                    raise ValueError(f"{where}: unreadable record")
                broken = line
                continue
            if record["prev"] != prev or record["seq"] != seq or record["hash"] != _digest(record):
                raise ValueError(f"{where}: the chain is broken")
            if broken and (record["type"] != "recovered" or record["data"]["sha256"] != hashlib.sha256(broken).hexdigest()):
                raise ValueError(f"{where}: an unreadable record comes before this one")
            prev, seq, broken = record["hash"], seq + 1, b""
            yield record
    if broken and not allow_cut_off:
        raise ValueError("the last record is cut off; opening the journal for writing records it")


class Journal:
    """One writer per folder. Thread-safe inside the process."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._path: Path | None = None
        self._size = 0
        tail = self._cut_off_tail()
        self.records = list(read(folder, allow_cut_off=True))
        self.head = self.records[-1]["hash"] if self.records else GENESIS
        self._seq = len(self.records)
        if tail:
            self.append("recovered", {"sha256": tail})

    def _cut_off_tail(self) -> str:
        """Ends a half-written last line with a newline, so that ``read`` sees it as one line. Returns its hash."""
        files = _files(self.folder)
        if not files:
            return ""
        last = files[-1].read_bytes().rstrip(b"\n").split(b"\n")[-1]
        if not last or _parse(last) is not None:
            return ""
        if not files[-1].read_bytes().endswith(b"\n"):
            with files[-1].open("ab") as f:
                f.write(b"\n")
        return hashlib.sha256(last).hexdigest()

    def append(self, kind: str, data: Record) -> Record:
        """Written and flushed to the disk before this returns."""
        with self._lock:
            now = datetime.now(UTC)
            path = self.folder / f"news-{now:%Y%m%d}.jsonl"
            size = path.stat().st_size if path.exists() else 0
            if path == self._path and size != self._size:
                raise RuntimeError(f"{path.name} was changed by another writer")
            record: Record = {"seq": self._seq, "ts": now.isoformat(timespec="milliseconds"), "type": kind, "data": data, "prev": self.head}
            record["hash"] = _digest(record)
            line = json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
            with path.open("ab") as f:
                f.write(line)
                f.flush()
                os.fsync(f.fileno())
            self._path, self._size = path, size + len(line)
            self.head, self._seq = record["hash"], self._seq + 1
            return record


def follow(folder: Path, after: int, stop: Callable[[], bool] = lambda: False, pause_s: float = 0.5) -> Iterator[bytes]:
    """Raw lines with seq > ``after``, without end. The reader checks the chain; a line still being written is left for later."""
    name, offset = "", 0
    while not stop():
        for path in [p for p in _files(folder) if p.name >= name]:
            if path.name != name:
                name, offset = path.name, 0
            with path.open("rb") as f:
                f.seek(offset)
                data = f.read()
            whole = data[: data.rfind(b"\n") + 1]
            offset += len(whole)
            for line in whole.splitlines():
                record = _parse(line)
                if record is not None and record["seq"] > after:
                    yield line
        time.sleep(pause_s)


class Mirror:
    """Second copy of a journal that another computer writes. Refuses a line that does not continue the chain."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.seq, self.head = -1, GENESIS
        self.records: list[Record] = []
        for r in read(folder):
            self.seq, self.head = r["seq"], r["hash"]
            self.records.append(r)

    def add(self, line: bytes) -> Record:
        record = _parse(line)
        if record is None or record["seq"] != self.seq + 1 or record["prev"] != self.head or record["hash"] != _digest(record):
            raise ValueError(f"line after record {self.seq} does not continue the chain")
        with (self.folder / f"news-{record['ts'][:10].replace('-', '')}.jsonl").open("ab") as f:
            f.write(line.rstrip(b"\r\n") + b"\n")
        self.seq, self.head = record["seq"], record["hash"]
        return record


if __name__ == "__main__":
    if sys.argv[1:2] == ["follow"]:
        for raw in follow(Path(sys.argv[2]), int(sys.argv[3])):
            sys.stdout.buffer.write(raw + b"\n")
            sys.stdout.buffer.flush()
    else:
        count, head = 0, GENESIS
        for r in read(Path(sys.argv[1])):
            count, head = count + 1, r["hash"]
        print(f"OK: {count} records, head {head}")
