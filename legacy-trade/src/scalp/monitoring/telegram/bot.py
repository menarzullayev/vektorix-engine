from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
)

from scalp.brokers.base import Broker
from scalp.config.models import TelegramConfig
from scalp.config.secrets import Secrets
from scalp.core.exceptions import TelegramError
from scalp.monitoring.logger import get_logger
from scalp.monitoring.telegram.auth import TelegramAuth
from scalp.monitoring.telegram.commands.equity import handle_equity
from scalp.monitoring.telegram.commands.halt import handle_halt, handle_resume
from scalp.monitoring.telegram.commands.help import handle_help
from scalp.monitoring.telegram.commands.last import handle_last
from scalp.monitoring.telegram.commands.ml import handle_ml
from scalp.monitoring.telegram.commands.positions import handle_positions
from scalp.monitoring.telegram.commands.stats import handle_stats
from scalp.monitoring.telegram.commands.status import handle_status
from scalp.monitoring.telegram.commands.today import handle_today

_log = get_logger("telegram")


HandlerFunc = Callable[[Update, ContextTypes.DEFAULT_TYPE, "BotContext"], Awaitable[None]]


class BotContext:
    def __init__(
        self,
        broker: Broker,
        kill_switch_path: Path,
        symbol: str,
    ) -> None:
        self.broker = broker
        self.kill_switch_path = kill_switch_path
        self.symbol = symbol


class TelegramBot:
    def __init__(
        self,
        cfg: TelegramConfig,
        secrets: Secrets,
        bot_context: BotContext,
    ) -> None:
        if not cfg.enabled:
            self._app: Application | None = None
            self._cfg = cfg
            return
        if secrets.telegram_bot_token is None:
            raise TelegramError("TELEGRAM_BOT_TOKEN is not set in .env")
        self._cfg = cfg
        self._secrets = secrets
        self._auth = TelegramAuth(
            allowed_chat_ids=secrets.telegram_allowed_chat_ids,
            admin_commands=cfg.commands.admin_only,
        )
        self._context_obj = bot_context
        self._app = (
            ApplicationBuilder()
            .token(secrets.telegram_bot_token.get_secret_value())
            .build()
        )
        self._register_handlers()

    @property
    def enabled(self) -> bool:
        return self._app is not None

    def _register_handlers(self) -> None:
        assert self._app is not None
        registry: dict[str, HandlerFunc] = {
            "help": handle_help,
            "today": handle_today,
            "equity": handle_equity,
            "positions": handle_positions,
            "last": handle_last,
            "stats": handle_stats,
            "halt": handle_halt,
            "resume": handle_resume,
            "ml": handle_ml,
            "status": handle_status,
        }
        for cmd in self._cfg.commands.enabled:
            handler_func = registry.get(cmd)
            if handler_func is None:
                _log.warning("Unknown command in config: {}", cmd)
                continue
            self._app.add_handler(CommandHandler(cmd, self._wrap(cmd, handler_func)))

    def _wrap(self, cmd: str, handler: HandlerFunc) -> Callable[..., Awaitable[None]]:
        async def wrapped(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            if update.effective_chat is None or update.effective_user is None:
                return
            chat_id = update.effective_chat.id
            user_name = update.effective_user.username or str(update.effective_user.id)
            if not self._auth.is_allowed_chat(chat_id):
                self._auth.log_rejection(chat_id, user_name, cmd)
                await update.message.reply_text("⛔ Unauthorized")
                return
            try:
                await handler(update, context, self._context_obj)
            except Exception as exc:
                _log.exception("Command /{} failed: {}", cmd, exc)
                await update.message.reply_text(f"❌ Error: {exc}")

        return wrapped

    async def start(self) -> None:
        if self._app is None:
            return
        await self._app.initialize()
        await self._app.start()
        assert self._app.updater is not None
        await self._app.updater.start_polling(drop_pending_updates=True)
        _log.info("Telegram bot started")

    async def stop(self) -> None:
        if self._app is None:
            return
        assert self._app.updater is not None
        await self._app.updater.stop()
        await self._app.stop()
        await self._app.shutdown()
        _log.info("Telegram bot stopped")

    def run_in_background(self) -> asyncio.Task[None] | None:
        if self._app is None:
            return None

        async def _runner() -> None:
            try:
                await self.start()
                while True:
                    await asyncio.sleep(3600)
            except asyncio.CancelledError:
                await self.stop()
                raise

        loop = asyncio.get_event_loop()
        return loop.create_task(_runner())
