"""Fail if tracked files look like they contain secrets, server addresses or personal paths.

Usage: python ci/secret_scan.py [files...]   (no args = all tracked files)
Prints file:line:rule only, never the matched value.
"""
import ipaddress
import re
import subprocess
import sys

RULES = {
    "telegram-bot-token": re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    "private-key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "github-token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"),
    "aws-key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "secret-assign": re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|token)\b\s*[:=]\s*[\"'][A-Za-z0-9_\-/+=]{12,}[\"']"),
    "broker-login": re.compile(r"(?i)\b(login|account)\w*\s*[:=]\s*[\"']?\d{6,}"),
    "personal-path": re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+\w+|/home/(?!<)\w+/"),
    "personal-email": re.compile(r"[\w.+-]+@(?!users\.noreply\.github\.com)(?:gmail|mail|yandex|outlook|hotmail)\.\w+"),
}
IP = re.compile(r"(?<![\d.])(\d{1,3}(?:\.\d{1,3}){3})(?![\d.])")
SELF = "ci/secret_scan.py"


def public_ip(text: str) -> bool:
    try:
        a = ipaddress.ip_address(text)
    except ValueError:
        return False
    return not (a.is_private or a.is_loopback or a.is_unspecified or a.is_reserved or text.startswith(("0.", "255.")))


def main(paths: list[str]) -> int:
    if not paths:
        paths = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n")
    bad = 0
    for p in filter(None, paths):
        if p == SELF or p.endswith((".lock", ".parquet", ".png")):
            continue
        try:
            lines = open(p, encoding="utf-8").read().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for i, line in enumerate(lines, 1):
            for name, rx in RULES.items():
                if rx.search(line):
                    print(f"{p}:{i}:{name}")
                    bad += 1
            for m in IP.finditer(line):
                if public_ip(m.group(1)) and "version" not in line.lower():
                    print(f"{p}:{i}:public-ip")
                    bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
