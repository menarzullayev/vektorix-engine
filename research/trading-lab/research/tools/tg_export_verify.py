"""Deterministic check of the per-chunk classifications produced by agents.

Usage: python -I tg_export_verify.py OUT_DIR

Reads OUT_DIR/posts.json, OUT_DIR/chunks/chunk_NN.txt and OUT_DIR/out/chunk_NN.jsonl. A line is accepted only if
the id belongs to that chunk, the fields are valid and - for score >= 2 - the quote is an exact contiguous fragment
of the post text (whitespace-normalised). Writes OUT_DIR/classified.json and prints what was rejected.
An agent's statement is never taken on trust: a post whose quote cannot be found is downgraded to "unverified".
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

KINDS = {"article", "code", "market", "release", "video", "promo", "other"}
CATS = set("TVCSNP")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')).strip()


def main() -> None:
    base = Path(sys.argv[1])
    posts = {int(k): v for k, v in json.loads((base / "posts.json").read_text(encoding="utf-8"))["posts"].items()}
    merged: dict[int, dict] = {}
    report = []
    for chunk in sorted((base / "chunks").glob("chunk_*.txt")):
        ids = [int(x) for x in re.findall(r"^### POST (\d+) \|", chunk.read_text(encoding="utf-8"), flags=re.M)]
        out = base / "out" / (chunk.stem + ".jsonl")
        if not out.exists():
            report.append((chunk.stem, "MISSING", len(ids), 0, 0, 0))
            continue
        seen, bad_json, bad_field, bad_quote = set(), 0, 0, 0
        for line in out.read_text(encoding="utf-8").splitlines():
            line = line.strip().rstrip(",")
            if not line or line in ("[", "]"):
                continue
            try:
                o = json.loads(line)
                pid = int(o["id"])
            except (ValueError, KeyError, TypeError):
                bad_json += 1
                continue
            if pid not in ids or pid in seen:
                bad_field += 1
                continue
            cats = "".join(c for c in str(o.get("cats", "")).upper() if c in CATS)
            kind = str(o.get("kind", "")).lower()
            try:
                score = int(o.get("score", -1))
            except (ValueError, TypeError):
                score = -1
            if kind not in KINDS or score not in (0, 1, 2, 3):
                bad_field += 1
                continue
            quote = str(o.get("quote", ""))
            verified = True
            if score >= 2:
                q = norm(quote)
                words = len(q.split())
                verified = bool(q) and 4 <= words <= 40 and q in norm(posts[pid]["text"])
                if not verified:
                    bad_quote += 1
            seen.add(pid)
            merged[pid] = {"kind": kind, "cats": cats, "score": score, "quote": quote if verified else "", "quote_verified": verified,
                           "note": str(o.get("note", ""))[:200], "date": posts[pid]["date"], "url": posts[pid]["url"]}
        report.append((chunk.stem, "ok" if len(seen) == len(ids) and not (bad_json or bad_field) else "PARTIAL", len(ids), len(seen), bad_json + bad_field, bad_quote))
    (base / "classified.json").write_text(json.dumps(merged, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"{'chunk':<10} {'status':<8} posts lines invalid quote_not_found")
    for r in report:
        if r[1] != "ok" or r[5]:
            print(f"{r[0]:<10} {r[1]:<8} {r[2]:>5} {r[3]:>5} {r[4]:>7} {r[5]:>6}")
    done = [r for r in report if r[1] != "MISSING"]
    total = sum(r[2] for r in report)
    print(f"chunks with output {len(done)}/{len(report)}; posts classified {len(merged)}/{total}; quotes not found {sum(r[5] for r in report)}")
    sc = Counter(v["score"] for v in merged.values())
    print("scores:", dict(sorted(sc.items())), "| verified score>=2:", sum(1 for v in merged.values() if v["score"] >= 2 and v["quote_verified"]))
    cat = Counter(c for v in merged.values() if v["score"] >= 2 and v["quote_verified"] for c in v["cats"])
    print("categories among verified score>=2:", dict(cat))


if __name__ == "__main__":
    main()
