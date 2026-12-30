from __future__ import annotations

from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from scalp.monitoring.telegram.bot import BotContext


async def handle_last(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    args = context.args or []
    n = int(args[0]) if args and args[0].isdigit() else 10
    text = (
        f"📜 <b>Last {n} trades</b>\n\n"
        "Trade journal queries not yet wired (Phase 3 deliverable)."
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
