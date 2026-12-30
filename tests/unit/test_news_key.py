from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from vektorix.adapters.news import key

pytestmark = pytest.mark.unit
FAKE = "sk-ant-" + "x" * 40


def test_save_keeps_other_lines_and_load_reads_it_back(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("OTHER=1\nANTHROPIC_API_KEY=\n", "utf-8")
    assert key.load(env) is None
    assert key.save(FAKE + "\r\n", env) == len(FAKE)
    assert key.load(env) == FAKE
    assert env.read_text("utf-8").splitlines() == ["OTHER=1", f"ANTHROPIC_API_KEY={FAKE}"]
    if os.name == "posix":
        assert stat.S_IMODE(env.stat().st_mode) == 0o600


@pytest.mark.parametrize("bad", ["", "hello", "sk-ant-short", FAKE + " extra", f"{FAKE}\nB=1"])
def test_a_wrong_value_changes_nothing_and_is_not_repeated(tmp_path: Path, bad: str) -> None:
    env = tmp_path / ".env"
    env.write_text("ANTHROPIC_API_KEY=old\n", "utf-8")
    with pytest.raises(ValueError) as e:
        key.save(bad, env)
    assert bad == "" or bad not in str(e.value)
    assert key.load(env) == "old"


def test_the_shell_environment_is_not_used(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE)
    assert key.load(tmp_path / ".env") is None
