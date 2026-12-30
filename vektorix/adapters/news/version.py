"""One short hash over everything that can change a prediction or a decision. A different hash = a new trial, counted from zero."""

from __future__ import annotations

import hashlib
from pathlib import Path

FILES = ("feeds.py", "collect.py", "analyst.py", "rule.py", "decide.py", "calendar_feed.py", "calendar_events.csv")


def version() -> str:
    folder = Path(__file__).parent
    digest = hashlib.sha256()
    for name in FILES:
        digest.update(name.encode() + b"\0" + (folder / name).read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()[:12]
