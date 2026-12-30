"""News sources and RSS parsing. Feed text is untrusted data: it is cut, stripped of markup and stored, never followed."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

MAX_BYTES = 3_000_000
TITLE_CHARS, SUMMARY_CHARS = 300, 1500


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    every_s: int  # not below the cache time the server states


# Tested from roompc on 2026-12-30. A site whose robots.txt names Claude or Anthropic agents, or refuses this path to everybody, is not
# used at all; the list of what was left out and why is in section 3 of docs/research/news-agent/SPEC.md.
SOURCES = (
    Source("fed", "https://www.federalreserve.gov/feeds/press_all.xml", 60),
    Source("ecb", "https://www.ecb.europa.eu/rss/press.html", 60),
    Source("boe", "https://www.bankofengland.co.uk/rss/news", 300),
    Source("whitehouse", "https://www.whitehouse.gov/news/feed/", 300),
    Source("bea", "https://www.bea.gov/rss.xml", 1020),
    Source("ons", "https://www.ons.gov.uk/releasecalendar?rss", 300),
    Source("ustr", "https://ustr.gov/rss.xml", 300),
    Source("eu_commission", "https://ec.europa.eu/commission/presscorner/api/rss?language=en", 300),
    Source("anadolu", "https://www.aa.com.tr/en/rss/default?cat=world", 300),
    Source("cbsnews", "https://www.cbsnews.com/latest/rss/world", 300),
)


@dataclass(frozen=True)
class Item:
    guid: str
    title: str
    summary: str
    link: str
    published: datetime | None


def clean(text: str, limit: int) -> str:
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", text, flags=re.S | re.I)
    text = html.unescape(re.sub(r"<[^>]*>", " ", text))
    return re.sub(r"\s+", " ", "".join(c if c.isprintable() else " " for c in text)).strip()[:limit]


def _published(text: str) -> datetime | None:
    try:
        when = parsedate_to_datetime(text.strip())
    except (ValueError, IndexError, TypeError):
        return None
    return when.astimezone(UTC) if when.tzinfo else None


def parse(body: bytes) -> list[Item]:
    """Items of an RSS 2.0 document, oldest first. Raises ValueError when it is not one (an error page, a cut-off answer)."""
    if len(body) > MAX_BYTES:
        raise ValueError(f"feed larger than {MAX_BYTES} bytes")
    if b"<!DOCTYPE" in body[:2000].upper() or b"<!ENTITY" in body.upper():
        raise ValueError("document type or entity declaration in a feed")
    try:
        root = ElementTree.fromstring(body.lstrip(b"\xef\xbb\xbf \r\n\t"))
    except ElementTree.ParseError as e:
        raise ValueError(f"not XML: {e}") from None
    if root.tag != "rss":
        raise ValueError(f"not RSS: <{root.tag[:40]}>")
    items = []
    for node in root.iter("item"):
        title = clean(node.findtext("title") or "", TITLE_CHARS)
        link = (node.findtext("link") or "").strip()[:500]
        guid = (node.findtext("guid") or "").strip()[:500] or link or title
        if title and guid:
            items.append(Item(guid, title, clean(node.findtext("description") or "", SUMMARY_CHARS), link, _published(node.findtext("pubDate") or "")))
    return items[::-1]


def words(title: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[a-z0-9.%]+", title.lower()) if len(w) > 2 or w[0].isdigit())


def same_story(a: frozenset[str], b: frozenset[str]) -> bool:
    """Titles that share at least 60 % of their words (and at least 4) tell the same story. Fixed before any result."""
    common = len(a & b)
    return common >= 4 and common / len(a | b) >= 0.6
