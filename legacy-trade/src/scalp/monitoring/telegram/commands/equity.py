from __future__ import annotations

from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from scalp.monitoring.telegram.bot import BotContext


async def handle_equity(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    try:
        account = bot_ctx.broker.account_info()
        text = (
            "💰 <b>Account</b>\n\n"
            f"Login: <code>{account.login}</code>\n"
            f"Server: <code>{account.server}</code>\n"
            f"Balance: <b>${account.balance:,.2f} {account.currency}</b>\n"
            f"Equity: <b>${account.equity:,.2f}</b>\n"
            f"Margin used: ${account.margin:,.2f}\n"
            f"Free margin: ${account.margin_free:,.2f}\n"
            f"Margin level: {account.margin_level:.1f}%\n"
            f"Leverage: 1:{account.leverage}"
        )
    except Exception as exc:
        text = f"❌ Failed to fetch account: {exc}"
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
