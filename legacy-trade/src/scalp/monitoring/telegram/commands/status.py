from __future__ import annotations

from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from scalp.monitoring.telegram.bot import BotContext


async def handle_status(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    connected = bot_ctx.broker.is_connected()
    kill = bot_ctx.kill_switch_path.exists()
    try:
        account = bot_ctx.broker.account_info()
        balance = f"${account.balance:,.2f} {account.currency}"
        equity = f"${account.equity:,.2f}"
        margin_level = f"{account.margin_level:.1f}%" if account.margin_level else "n/a"
    except Exception as exc:
        balance = "n/a"
        equity = "n/a"
        margin_level = f"err: {exc}"

    text = (
        "<b>Bot Status</b>\n\n"
        f"Connected: {'✅' if connected else '❌'}\n"
        f"Kill switch: {'🛑 ON' if kill else '🟢 OFF'}\n"
        f"Symbol: <code>{bot_ctx.symbol}</code>\n"
        f"Balance: <b>{balance}</b>\n"
        f"Equity: <b>{equity}</b>\n"
        f"Margin level: {margin_level}\n"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
