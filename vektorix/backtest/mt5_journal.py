"""Real-tick integrity check of an MT5 Strategy Tester journal.

The tester's "History Quality" figure is computed from M1 bars and can read 100% while minutes ran on generated
ticks. The journal is the only place where the tester says, per run, that real ticks were discarded or absent.
This module reads the journal text and decides, for one symbol, whether a run used the imported ticks only.

The journal alone is not sufficient evidence: callers must also compare the delivered tick count with the
expected one (``expected_ticks``) and keep the independent replay comparison (scripts/gate2_compare_mt5.py).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

#: Phrases the tester writes when a minute did not run on the symbol's own real ticks.
BAD_PHRASES = ("real ticks discarded", "real ticks absent", "tick prices mismatch", "every tick generation")

_BEGIN = re.compile(r"real ticks begin from (\d{4}\.\d{2}\.\d{2} \d{2}:\d{2}:\d{2})")
_COUNT = re.compile(r": (\d+) ticks, (\d+) bars generated")


@dataclass
class JournalCheck:
    symbol: str
    lines_seen: int = 0
    bad_lines: list[str] = field(default_factory=list)
    real_tick_mode: bool = False
    real_ticks_begin: datetime | None = None
    ticks_delivered: int | None = None
    bars_generated: int | None = None
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _mentions(message: str, symbol: str) -> bool:
    """True when the journal message is about exactly this symbol (not a longer name that starts with it)."""
    return re.search(rf"(?<![\w.]){re.escape(symbol)}(?![\w.])", message) is not None


def check_journal_text(text: str, symbol: str, test_start: datetime | None = None, expected_ticks: int | None = None) -> JournalCheck:
    """Check the journal lines of ``symbol``. When the journal holds several runs, the last run's figures are used,
    but a bad phrase in ANY run of the symbol is reported."""
    res = JournalCheck(symbol=symbol)
    for raw in text.splitlines():
        message = raw.split("\t")[-1].strip()
        if not message or not _mentions(message, symbol):
            continue
        res.lines_seen += 1
        low = message.lower()
        if any(p in low for p in BAD_PHRASES):
            res.bad_lines.append(message)
        if "generating based on real ticks" in low:
            res.real_tick_mode = True
        m = _BEGIN.search(message)
        if m:
            res.real_ticks_begin = datetime.strptime(m.group(1), "%Y.%m.%d %H:%M:%S")
        m = _COUNT.search(message)
        if m:
            res.ticks_delivered, res.bars_generated = int(m.group(1)), int(m.group(2))
    if res.lines_seen == 0:
        res.problems.append("no journal lines for this symbol")
        return res
    if res.bad_lines:
        res.problems.append(f"{len(res.bad_lines)} journal line(s) report discarded, absent or generated ticks")
    if not res.real_tick_mode:
        res.problems.append("journal does not say 'generating based on real ticks'")
    if res.real_ticks_begin is None:
        res.problems.append("journal has no 'real ticks begin from' line")
    elif test_start is not None and res.real_ticks_begin > test_start:
        res.problems.append(f"real ticks begin {res.real_ticks_begin} after the test start {test_start}")
    if res.ticks_delivered is None:
        res.problems.append("journal has no tick count line")
    elif expected_ticks is not None and res.ticks_delivered != expected_ticks:
        res.problems.append(f"delivered {res.ticks_delivered} ticks, expected {expected_ticks}")
    return res


def read_journal(path: Path) -> str:
    """Tester journals are UTF-16 LE with a BOM; fall back to UTF-8 for copies converted by other tools."""
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    return data.decode("utf-8", errors="replace")


def check_journal_file(path: Path, symbol: str, test_start: datetime | None = None, expected_ticks: int | None = None) -> JournalCheck:
    return check_journal_text(read_journal(path), symbol, test_start, expected_ticks)
