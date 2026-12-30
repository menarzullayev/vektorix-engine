"""Mirror the versionable part of the trading workspace into the trading-lab repository.

Usage: python -I sync_to_trading_lab.py WORKSPACE_ROOT TRADING_LAB_REPO [--dry-run]

Copied (text and small JSON only, each file under 1 MB):
  docs/*.md
  research/*.md, research/*.json
  research/data-sources/*.md, *.json
  research/tools/*.py
  research/tg-*/*.md and research/tg-*/sources/*.md      (analysis only, never the raw exports)
  mt5/*.ps1
  data/reports/**/*.json  -> reports/
Everything else under docs/, research/ and mt5/*.ini|ps1 that is NOT copied is listed in
WORKSPACE_MANIFEST.json (path, size, SHA-256) so that its existence and identity are recorded without uploading it.
Files are refused when they look like credentials. Destination files that no longer have a source are removed
only inside the mirrored folders (docs/, research/, mt5/, reports/).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

LIMIT = 1024 * 1024
SECRET_NAME = re.compile(r"creds|password|passwd|secret|\.env|\.session|\.pem|\.key$", re.I)
SECRET_TEXT = re.compile(rb"\d{8,10}:[A-Za-z0-9_-]{35}|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?i:password\s*[=:]\s*\S{6,})")
MIRRORED = ("docs", "research", "mt5", "reports")


def wanted(root: Path) -> dict[Path, Path]:
    """source path -> path relative to the repository."""
    pairs: dict[Path, Path] = {}

    def take(pattern: str, base: Path, dest: str) -> None:
        for f in sorted(base.glob(pattern)):
            if f.is_file():
                pairs[f] = Path(dest) / f.relative_to(base)

    take("*.md", root / "docs", "docs")
    for pat in ("*.md", "*.json", "data-sources/*.md", "data-sources/*.json", "tools/*.py", "tg-*/*.md", "tg-*/sources/*.md"):
        take(pat, root / "research", "research")
    take("*.ps1", root / "mt5", "mt5")
    take("**/*.json", root / "data" / "reports", "reports")
    return pairs


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    root, repo = Path(sys.argv[1]), Path(sys.argv[2])
    dry = "--dry-run" in sys.argv
    pairs = wanted(root)
    refused: list[str] = []
    copy: dict[Path, Path] = {}
    for src, rel in pairs.items():
        if src.stat().st_size > LIMIT:
            continue  # goes to the manifest below
        # the name rule is for data files; source and prose are judged by their content only
        by_name = src.suffix not in (".py", ".md", ".ps1") and SECRET_NAME.search(src.name)
        if by_name or SECRET_TEXT.search(src.read_bytes()):
            refused.append(str(src.relative_to(root)))
            continue
        copy[src] = rel
    copied_sources = set(copy)
    manifest = []
    for base in (root / "docs", root / "research"):
        for f in sorted(base.rglob("*")):
            if f.is_file() and f not in copied_sources:
                manifest.append({"path": f.relative_to(root).as_posix(), "bytes": f.stat().st_size, "sha256": sha256(f)})
    print(f"copy {len(copy)} files, {sum(s.stat().st_size for s in copy) / 1e6:.1f} MB; manifest-only {len(manifest)} files, "
          f"{sum(m['bytes'] for m in manifest) / 1e6:.0f} MB; refused {len(refused)}")
    for r in refused:
        print("REFUSED (looks like a credential):", r)
    if refused:
        return 1
    if dry:
        return 0
    keep = {repo / rel for rel in copy.values()}
    for folder in MIRRORED:
        base = repo / folder
        if base.exists():
            for f in sorted(base.rglob("*")):
                if f.is_file() and f not in keep:
                    f.unlink()
    for src, rel in copy.items():
        dst = repo / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    (repo / "WORKSPACE_MANIFEST.json").write_text(json.dumps({"note": "files of the workspace that are deliberately not stored in this repository", "files": manifest}, indent=0), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
