from __future__ import annotations

from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from scalp.monitoring.telegram.bot import BotContext


async def handle_today(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    text = (
        "📅 <b>Today's Summary</b>\n\n"
        "Trade journal queries not yet wired (Phase 3 deliverable).\n"
        "Will show: trades count, wins, losses, net P&L, current equity, "
        "adaptive risk tier."
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
