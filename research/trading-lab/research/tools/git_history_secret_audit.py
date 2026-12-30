"""Audit the full history of a git repository for credential-looking lines WITHOUT printing the values.

Usage: python -I git_history_secret_audit.py REPO_DIR

For every added line that matches a pattern it prints: pattern, short commit, date, file, whether the file still
exists at HEAD, and a masked description of the value (length, character classes, placeholder guess).
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

PATTERNS = {
    "telegram_bot_token": re.compile(r"(\d{8,10}:[A-Za-z0-9_-]{35})"),
    "private_key": re.compile(r"(BEGIN [A-Z ]*PRIVATE KEY)"),
    "password": re.compile(r"(?i)(?:password|passwd|pwd)[\"' ]*[:=][\"' ]*([^\"' ]{6,})"),
    "login_number": re.compile(r"(?i)(?:login|account)[\"' ]*[:=][\"' ]*(\d{6,10})"),
    "api_hash": re.compile(r"(?i)api_hash[\"' ]*[:=][\"' ]*([0-9a-f]{32})"),
    "github_token": re.compile(r"(gh[pousr]_[A-Za-z0-9]{36})"),
    "long_blob": re.compile(r"([A-Za-z0-9+/=_-]{200,})"),
}
PLACEHOLDER = re.compile(r"(?i)your|example|changeme|xxx|<|\$\{|\$\(|os\.environ|getenv|settings\.|config\.|self\.|none|null|true|false|input\(|args\.|placeholder|dummy|test|\*{3,}|\.\.\.|password\)|str\b|secretstr|field\(")


def mask(value: str) -> str:
    kinds = "".join(k for k, rx in (("a", r"[a-z]"), ("A", r"[A-Z]"), ("9", r"\d"), ("#", r"[^A-Za-z0-9]")) if re.search(rx, value))
    return f"len {len(value)} classes {kinds}"


def main() -> None:
    repo = Path(sys.argv[1])
    log = subprocess.run(["git", "-C", str(repo), "log", "--all", "-p", "--no-color", "--date=short", "--format=@@C %h %cd"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    head_files = set(subprocess.run(["git", "-C", str(repo), "ls-files"], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.splitlines())
    commit = file = ""
    seen: set[tuple[str, str, str]] = set()
    real = 0
    for line in log.splitlines():
        if line.startswith("@@C "):
            commit = line[4:]
        elif line.startswith("+++ b/"):
            file = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            for name, rx in PATTERNS.items():
                m = rx.search(line)
                if not m:
                    continue
                value = m.group(1)
                guess = "placeholder/code" if PLACEHOLDER.search(value) or PLACEHOLDER.search(line[m.end():m.end() + 12]) else "LOOKS REAL"
                if name == "long_blob" and (file.endswith((".lock", ".ipynb", ".svg", ".csv", ".json", ".min.js")) or "sha" in line.lower() or "integrity" in line.lower()):
                    guess = "placeholder/code"
                key = (name, file, mask(value) + guess)
                if key in seen:
                    continue
                seen.add(key)
                real += guess == "LOOKS REAL"
                print(f"{guess:<16} {name:<18} {commit}  {file}  [{mask(value)}]  at HEAD: {'yes' if file in head_files else 'no'}")
    print(f"-- {repo.name}: {len(seen)} distinct hits, {real} look real")


if __name__ == "__main__":
    main()
