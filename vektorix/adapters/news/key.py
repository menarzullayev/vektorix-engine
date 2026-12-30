"""The agent's own API key file. The key goes in through stdin and never comes out: no command here prints it.

    python -m vektorix.adapters.news.key save    # reads the key from stdin, writes the .env (mode 600)
    python -m vektorix.adapters.news.key check   # present or not, then one cheap Haiku request
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ENV_FILE = Path(os.environ.get("NEWS_AGENT_ENV", Path.home() / ".work/research/news-agent/.env"))
VARIABLE = "ANTHROPIC_API_KEY"
CHECK_MODEL = "claude-haiku-5-5"
_SHAPE = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}")


def save(text: str, path: Path = ENV_FILE) -> int:
    """Replace the key line, keep every other line. Returns the key length. Never echoes the input in an error."""
    key = text.strip()
    if not _SHAPE.fullmatch(key):
        raise ValueError("this does not look like an API key (it must start with sk-ant-); nothing was saved")
    old = path.read_text("utf-8").splitlines() if path.exists() else []
    lines = [line for line in old if not line.startswith(f"{VARIABLE}=")] + [f"{VARIABLE}={key}"]
    new = path.with_name(path.name + ".new")
    new.unlink(missing_ok=True)
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(new, path)
    return len(key)


def load(path: Path = ENV_FILE) -> str | None:
    """The key from the agent's own file only: a key in the shell environment belongs to another project."""
    if not path.exists():
        return None
    for line in path.read_text("utf-8").splitlines():
        if line.startswith(f"{VARIABLE}="):
            return line.split("=", 1)[1].strip().strip("\"'") or None
    return None


def check(path: Path = ENV_FILE) -> int:
    key = load(path)
    if key is None:
        print(f"KEY: missing ({path})")
        return 1
    print("KEY: present")
    import anthropic

    try:
        reply = anthropic.Anthropic(api_key=key, timeout=60).messages.create(
            model=CHECK_MODEL,
            max_tokens=300,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": "Reply with the single word OK."}],
        )
    except anthropic.APIStatusError as e:
        print(f"REQUEST: failed, HTTP {e.status_code} ({type(e).__name__})")
        return 1
    except anthropic.APIConnectionError as e:
        print(f"REQUEST: failed, no connection ({type(e).__name__})")
        return 1
    print(f"REQUEST: ok, {reply.model}, {reply.usage.input_tokens} input + {reply.usage.output_tokens} output tokens")
    return 0


def main(argv: list[str]) -> int:
    if argv == ["save"]:
        try:
            print(f"SAVED: {save(sys.stdin.readline())} characters in {ENV_FILE}")
        except ValueError as e:
            print(f"NOT SAVED: {e}")
            return 1
        return 0
    if argv == ["check"]:
        return check()
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
