from __future__ import annotations

from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

if TYPE_CHECKING:
    from scalp.monitoring.telegram.bot import BotContext


async def handle_positions(
    update: Update, context: ContextTypes.DEFAULT_TYPE, bot_ctx: "BotContext"
) -> None:
    if update.message is None:
        return
    try:
        positions = bot_ctx.broker.positions()
    except Exception as exc:
        await update.message.reply_text(f"❌ Failed to fetch positions: {exc}")
        return

    if not positions:
        await update.message.reply_text("📭 No open positions")
        return

    lines = [f"<b>Open positions ({len(positions)})</b>\n"]
    for p in positions:
        sl_str = f"{p.sl:.2f}" if p.sl else "—"
        tp_str = f"{p.tp:.2f}" if p.tp else "—"
        lines.append(
            f"#{p.ticket} <b>{p.side.value.upper()}</b> {p.symbol}\n"
            f"  Vol: {p.volume} @ {p.price_open:.2f}\n"
            f"  SL: {sl_str} | TP: {tp_str}\n"
            f"  P&L: ${p.profit:+,.2f} (swap ${p.swap:+,.2f})\n"
        )
    await update.message.reply_text("\n".join(lines), parse_mode=ParseMode.HTML)
