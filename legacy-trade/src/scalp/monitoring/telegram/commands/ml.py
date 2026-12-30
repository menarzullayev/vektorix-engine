from __future__ import annotations

from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from scalp.monitoring.telegram.bot import BotContext


async def handle_ml(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    text = (
        "🧠 <b>ML Models</b>\n\n"
        "Models not yet trained (Phase 4 deliverable).\n\n"
        "Will show: setup classifier OOS WR, conformal coverage, direction "
        "forecaster accuracy, regime HMM current state, last retrain dates, "
        "drift detection status."
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
