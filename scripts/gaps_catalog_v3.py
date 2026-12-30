"""Gaps catalogue v3 (D-104): rename Friday source truncations, write the new catalogue and a v2 -> v3 diff audit.

  gaps_catalog_v3.py --in gaps_catalog.json --out gaps_catalog_v3.json --audit gaps_catalog_v3_audit.json

Reads only the catalogue (no tick file). Records at or after 2022-01-01 (OOS / hold-out) are copied from v2 without
being examined. The audit lists every renamed record, every Friday where all instruments stopped early, per-kind
counts before and after, and the SHA-256 of both catalogue files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from vektorix.backtest import f2_windows as w
from vektorix.backtest import gap_truncation as gt

UNTIL_MS = int(datetime(2022, 1, 1, tzinfo=UTC).timestamp()) * 1000  # first OOS instant (OOS starts 2022)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=UTC).strftime("%a %Y-%m-%d %H:%M:%S")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--audit", required=True)
    a = ap.parse_args(argv)
    src, out = Path(a.src), Path(a.out)
    v2 = json.loads(src.read_text(encoding="utf-8"))
    if v2.get("catalog_version") != 2:
        raise SystemExit(f"expected a v2 catalogue, got version {v2.get('catalog_version')!r}")
    v3, audit = gt.reclassify(v2, UNTIL_MS, w.scheduled_close_ms)
    out.write_text(json.dumps(v3, indent=1, sort_keys=True), encoding="utf-8")
    # invariants: same records, same bounds, only WEEKEND -> SOURCE_TRUNCATION before UNTIL_MS
    assert len(v3["gaps"]) == len(v2["gaps"])
    for old, new in zip(v2["gaps"], v3["gaps"], strict=True):
        assert (old["symbol"], old["start_ms"], old["end_ms"]) == (new["symbol"], new["start_ms"], new["end_ms"])
        if old["kind"] != new["kind"]:
            assert old["kind"] == gt.KIND_WEEKEND and old["start_ms"] < UNTIL_MS
            assert new["kind"] in (gt.KIND_SOURCE_TRUNCATION, *(v[0] for v in gt.MANUAL_OVERRIDES.values()))
    for r in audit["renamed"] + audit["early_friday_all_symbols"] + audit["manual_overrides"]:
        r["start"], r["end"] = _iso(r.pop("start_ms")), _iso(r.pop("end_ms"))
    before = Counter(g["kind"] for g in v2["gaps"] if g["start_ms"] < UNTIL_MS)
    after = Counter(g["kind"] for g in v3["gaps"] if g["start_ms"] < UNTIL_MS)
    audit.update({
        "until": _iso(UNTIL_MS), "rule": "gap_truncation module docstring (D-104)",
        "sha256_v2": _sha(src), "sha256_v3": _sha(out),
        "kinds_before_until_v2": dict(before), "kinds_before_until_v3": dict(after),
        "records_after_until_identical": all(o == n for o, n in zip(v2["gaps"], v3["gaps"], strict=True) if o["start_ms"] >= UNTIL_MS),
    })
    Path(a.audit).write_text(json.dumps(audit, indent=1) + "\n", encoding="utf-8")
    print(f"renamed {len(audit['renamed'])} {audit['renamed_by_symbol']}; all-symbol early Fridays {len(audit['early_friday_all_symbols'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
