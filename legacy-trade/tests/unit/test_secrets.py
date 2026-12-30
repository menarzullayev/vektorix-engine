from __future__ import annotations

import pytest

from scalp.config.secrets import _parse_chat_ids, load_secrets


def test_parse_chat_ids_empty() -> None:
    assert _parse_chat_ids(None) == []
    assert _parse_chat_ids("") == []


def test_parse_chat_ids_single() -> None:
    assert _parse_chat_ids("12345") == [12345]


def test_parse_chat_ids_multiple() -> None:
    assert _parse_chat_ids("12345,67890,99") == [12345, 67890, 99]


def test_parse_chat_ids_with_spaces() -> None:
    assert _parse_chat_ids("12345, 67890 ,99") == [12345, 67890, 99]


def test_load_secrets_missing_required(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in ["MT5_LOGIN", "MT5_PASSWORD", "MT5_SERVER", "MT5_PATH"]:
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValueError, match="Missing required env vars"):
        load_secrets(env_file="/nonexistent/.env")


def test_load_secrets_with_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MT5_LOGIN", "12345")
    monkeypatch.setenv("MT5_PASSWORD", "pwd")
    monkeypatch.setenv("MT5_SERVER", "Exness-MT5Trial")
    monkeypatch.setenv("MT5_PATH", "C:/Program Files/MT5/terminal64.exe")
    monkeypatch.setenv("TELEGRAM_ALLOWED_CHAT_IDS", "100,200")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)

    secrets = load_secrets(env_file="/nonexistent/.env")
    assert secrets.mt5_login == 12345
    assert secrets.mt5_server == "Exness-MT5Trial"
    assert secrets.telegram_allowed_chat_ids == [100, 200]
    assert secrets.telegram_bot_token is None
    assert secrets.ollama_model == "qwen2.5:14b"
