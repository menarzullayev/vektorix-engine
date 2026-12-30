"""Architectural fitness for the P9 control surface (E5 TC/ADR-001)."""

from __future__ import annotations

import ast
import inspect
import pathlib

from vektorix.adapters.telegram.notifier import TelegramNotifier
from vektorix.adapters.telegram.surface import TelegramControlSurface

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_control_surface_authorizes_by_sender_not_chat() -> None:
    """TC-1: handle_command must take sender_id and must NOT accept a chat_id param."""
    sig = inspect.signature(TelegramControlSurface.handle_command)
    params = set(sig.parameters)
    assert "sender_id" in params
    assert "chat_id" not in params  # chat id is never trusted for auth


def test_notifier_swallows_errors_structurally() -> None:
    """The notifier must catch transport exceptions (safety independent of Telegram)."""
    src = inspect.getsource(TelegramNotifier.notify)
    assert "except" in src and "return" in src


def test_surface_has_no_core_write_path() -> None:
    """The Telegram surface forwards to the Core handler; it never writes Core state
    itself (no repository/aggregate imports — ADR-001 projection-only surface)."""
    src = pathlib.Path(inspect.getfile(TelegramControlSurface)).read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module)
    assert "vektorix.core.capital" not in imported  # no direct aggregate write-path
    assert "vektorix.adapters.persistence" not in imported
