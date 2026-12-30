"""Split a Telegram channel JSON export into text chunks for per-chunk classification, plus an index for checks.

Usage: python -I tg_export_chunks.py RESULT.json OUT_DIR [POSTS_PER_CHUNK]

Writes OUT_DIR/chunks/chunk_NN.txt (posts separated by a header line) and OUT_DIR/posts.json
(id -> date, text, url, hashtags, photo). The export is only read.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

PRIMARY = ("articles", "code", "market", "forum", "neurobook", "book", "docs", "blogs")


def text_of(m: dict) -> str:
    t = m.get("text", "")
    if isinstance(t, list):
        return "".join(x if isinstance(x, str) else x.get("text", "") for x in t)
    return t


def primary_url(m: dict) -> str:
    urls = []
    for e in m.get("text_entities", []):
        href = e.get("href") or (e.get("text") if e.get("type") == "link" else None)
        if href and href.startswith("http"):
            urls.append(href.split("?")[0])
    for section in PRIMARY:
        for u in urls:
            if re.search(rf"mql5\.com/[a-z]{{2}}/{section}/\d", u) or re.search(rf"mql5\.com/[a-z]{{2}}/{section}/[a-z0-9_-]+/\d", u):
                return u
    return urls[0] if urls else ""


def main() -> None:
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    per = int(sys.argv[3]) if len(sys.argv) > 3 else 100
    data = json.loads(src.read_text(encoding="utf-8"))
    posts = {}
    for m in data["messages"]:
        if m.get("type") != "message":
            continue
        text = text_of(m).strip()
        if not text:
            continue
        posts[m["id"]] = {"date": m["date"][:10], "text": text, "url": primary_url(m),
                          "hashtags": [e["text"] for e in m.get("text_entities", []) if e.get("type") == "hashtag"],
                          "photo": m.get("photo") if isinstance(m.get("photo"), str) and not m["photo"].startswith("(") else None}
    (out / "chunks").mkdir(parents=True, exist_ok=True)
    (out / "out").mkdir(exist_ok=True)
    (out / "posts.json").write_text(json.dumps({"channel": data.get("name"), "posts": posts}, ensure_ascii=False), encoding="utf-8")
    ids = sorted(posts)
    n_chunks = 0
    for k in range(0, len(ids), per):
        part = ids[k:k + per]
        lines = []
        for i in part:
            p = posts[i]
            lines.append(f"### POST {i} | {p['date']} | {p['url']}")
            lines.append(p["text"])
            lines.append("")
        n_chunks += 1
        (out / "chunks" / f"chunk_{n_chunks:02d}.txt").write_text("\n".join(lines), encoding="utf-8")
    sizes = [(out / "chunks" / f"chunk_{i:02d}.txt").stat().st_size for i in range(1, n_chunks + 1)]
    print(f"posts {len(ids)}, chunks {n_chunks}, chars per chunk min {min(sizes)} max {max(sizes)}; with url {sum(1 for p in posts.values() if p['url'])}; with photo {sum(1 for p in posts.values() if p['photo'])}")


if __name__ == "__main__":
    main()
