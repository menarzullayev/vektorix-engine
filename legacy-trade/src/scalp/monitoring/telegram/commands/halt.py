from __future__ import annotations

from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from scalp.monitoring.telegram.bot import BotContext


async def handle_halt(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    bot_ctx.kill_switch_path.parent.mkdir(parents=True, exist_ok=True)
    bot_ctx.kill_switch_path.write_text("halted via telegram\n")
    await update.message.reply_text(
        "🛑 <b>Kill switch ACTIVATED</b>\n\nNo new entries. Open positions managed by their SL/TP.",
        parse_mode=ParseMode.HTML,
    )


async def handle_resume(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    if bot_ctx.kill_switch_path.exists():
        bot_ctx.kill_switch_path.unlink()
    await update.message.reply_text(
        "🟢 <b>Kill switch CLEARED</b>\n\nTrading resumed.",
        parse_mode=ParseMode.HTML,
    )
