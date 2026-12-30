from __future__ import annotations

from scalp.monitoring.logger import get_logger

_log = get_logger("telegram")


class TelegramAuth:
    def __init__(self, allowed_chat_ids: list[int], admin_commands: list[str]) -> None:
        self._allowed = set(allowed_chat_ids)
        self._admin_commands = set(admin_commands)

    def is_allowed_chat(self, chat_id: int) -> bool:
        return chat_id in self._allowed

    def requires_admin(self, command: str) -> bool:
        return command.lstrip("/") in self._admin_commands

    def log_rejection(self, chat_id: int, username: str, command: str) -> None:
        _log.warning(
            "Telegram unauthorized | chat_id={} | user={} | command={}",
            chat_id,
            username,
            command,
        )
