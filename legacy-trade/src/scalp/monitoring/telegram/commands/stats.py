from __future__ import annotations

from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from scalp.monitoring.telegram.bot import BotContext


async def handle_stats(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    args = context.args or []
    period = args[0] if args else "month"
    text = (
        f"📊 <b>Stats ({period})</b>\n\n"
        "Trade journal queries not yet wired (Phase 3 deliverable).\n"
        "Will show: trades, WR, PF, expectancy, max DD, best/worst days, "
        "per-setup performance, ML model status."
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
