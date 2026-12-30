from __future__ import annotations

from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from scalp.monitoring.telegram.bot import BotContext


_HELP_TEXT = (
    "<b>Scalp Bot Commands</b>\n\n"
    "/help — show this help\n"
    "/status — bot status, connection state, current tier\n"
    "/today — today's P&L summary\n"
    "/equity — current equity\n"
    "/positions — open positions\n"
    "/last [N] — last N trades (default 10)\n"
    "/stats [period] — overall stats (all/week/month)\n"
    "/halt — halt new entries (admin)\n"
    "/resume — resume trading (admin)\n"
    "/ml — ML model status (admin)\n"
)


async def handle_help(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    await update.message.reply_text(_HELP_TEXT, parse_mode=ParseMode.HTML)
