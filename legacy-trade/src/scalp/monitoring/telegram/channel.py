from __future__ import annotations

import asyncio
import time
from typing import Any

from telegram import Bot
from telegram.constants import ParseMode
from telegram.error import TelegramError as TGError

from scalp.config.models import TelegramConfig
from scalp.config.secrets import Secrets
from scalp.core.exceptions import TelegramError
from scalp.monitoring.logger import get_logger

_log = get_logger("telegram")


class TelegramChannel:
    def __init__(self, cfg: TelegramConfig, secrets: Secrets) -> None:
        if not cfg.enabled:
            self._bot: Bot | None = None
            self._channel_id: str | None = None
            self._cfg = cfg
            return
        if secrets.telegram_bot_token is None:
            raise TelegramError("TELEGRAM_BOT_TOKEN is not set in .env")
        if not secrets.telegram_channel_id:
            raise TelegramError("TELEGRAM_CHANNEL_ID is not set in .env")
        self._bot = Bot(token=secrets.telegram_bot_token.get_secret_value())
        self._channel_id = secrets.telegram_channel_id
        self._cfg = cfg
        self._last_send_ts = 0.0

    @property
    def enabled(self) -> bool:
        return self._bot is not None

    async def send(self, text: str, parse_mode: str = ParseMode.HTML) -> bool:
        if not self.enabled or self._bot is None or self._channel_id is None:
            return False
        await self._throttle()
        try:
            await self._bot.send_message(
                chat_id=self._channel_id,
                text=text,
                parse_mode=parse_mode,
                disable_web_page_preview=True,
            )
            return True
        except TGError as e:
            _log.error("Telegram channel send failed: {}", e)
            return False

    def send_sync(self, text: str, parse_mode: str = ParseMode.HTML) -> bool:
        try:
            return asyncio.run(self.send(text, parse_mode=parse_mode))
        except RuntimeError:
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(self.send(text, parse_mode=parse_mode))
            finally:
                loop.close()

    async def _throttle(self) -> None:
        min_interval = 1.0 / max(1, self._cfg.throttle.max_messages_per_second)
        elapsed = time.monotonic() - self._last_send_ts
        if elapsed < min_interval:
            await asyncio.sleep(min_interval - elapsed)
        self._last_send_ts = time.monotonic()
