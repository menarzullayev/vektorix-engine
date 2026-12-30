from __future__ import annotations

from datetime import datetime

from scalp.execution.executor import ExecutedPosition
from scalp.risk.policy import RiskDecision
from scalp.strategy.signal import Signal, SignalDirection


def signal_opened_message(
    decision: RiskDecision,
    positions: list[ExecutedPosition],
    account_equity: float,
    account_currency: str,
) -> str:
    if decision.signal is None or decision.sizing is None:
        return "Signal data missing"
    sig = decision.signal
    arrow = "🟢" if sig.direction == SignalDirection.LONG else "🔴"
    side_label = "LONG" if sig.direction == SignalDirection.LONG else "SHORT"

    tp_lines = "\n".join(
        f"  TP{i + 1}: {tp:.2f} ({abs(tp - sig.entry_price):+.2f} $)"
        for i, tp in enumerate(sig.tp_prices)
    )

    breakdown_lines = "\n".join(
        f"  • {k.replace('_', ' ')}: +{v}"
        for k, v in sig.confluence_breakdown.items()
    )

    positions_lines = "\n".join(
        f"  #{p.ticket} tier {p.tier_index + 1} | {p.lot_size} lots @ {p.entry_price:.2f}"
        for p in positions
    )

    return (
        f"{arrow} <b>{side_label} {sig.symbol}</b> — {sig.tier.value.upper()} tier\n\n"
        f"<b>Entry:</b> {sig.entry_price:.2f}\n"
        f"<b>SL:</b> {sig.sl_price:.2f} (-${abs(sig.entry_price - sig.sl_price):.2f})\n"
        f"<b>TPs:</b>\n{tp_lines}\n\n"
        f"<b>Risk:</b> {decision.risk_pct * 100:.1f}% of ${account_equity:,.2f}\n"
        f"<b>Total lots:</b> {decision.sizing.lot_size}\n"
        f"<b>Risk $:</b> ${decision.sizing.risk_usd:,.2f}\n\n"
        f"<b>Confluence:</b> {sig.confluence_score}/{sig.confluence_max} ({sig.tier.value})\n"
        f"{breakdown_lines}\n\n"
        f"<b>Setup type:</b> <code>{sig.setup_type}</code>\n"
        f"<b>HTF bias:</b> {sig.htf_bias}\n"
        f"<b>Killzone:</b> {sig.killzone or 'none'}"
        + ("  + Silver Bullet ⭐" if sig.in_silver_bullet else "")
        + f"\n\n<b>Positions opened ({len(positions)}):</b>\n{positions_lines}"
    )


def signal_rejected_message(decision: RiskDecision) -> str:
    if decision.signal is None:
        return "Rejected signal (no data)"
    sig = decision.signal
    return (
        f"⚪ Signal rejected | {sig.direction.value.upper()} {sig.symbol}\n"
        f"Tier: {sig.tier.value}\n"
        f"Confluence: {sig.confluence_score}/{sig.confluence_max}\n"
        f"Reason: {decision.rejected_reason}"
    )


def position_closed_message(
    ticket: int,
    tier_index: int,
    symbol: str,
    side: str,
    profit: float,
    entry_price: float,
    exit_price: float,
    duration_seconds: int,
    rolling_wr: float,
    total_trades: int,
) -> str:
    icon = "💚" if profit > 0 else "💔"
    pnl_label = f"+${profit:,.2f}" if profit >= 0 else f"-${abs(profit):,.2f}"
    duration_min = duration_seconds // 60
    return (
        f"{icon} <b>Closed</b> #{ticket} tier {tier_index + 1}\n"
        f"{side.upper()} {symbol}\n"
        f"Entry: {entry_price:.2f} → Exit: {exit_price:.2f}\n"
        f"P&L: <b>{pnl_label}</b>\n"
        f"Duration: {duration_min} min\n"
        f"Rolling WR: {rolling_wr * 100:.1f}% ({total_trades} trades)"
    )


def daily_summary_message(
    date_str: str,
    trades: int,
    wins: int,
    losses: int,
    net_profit: float,
    gross_profit: float,
    gross_loss: float,
    current_equity: float,
    rolling_wr: float,
    current_risk_pct: float,
) -> str:
    wr_today = (wins / trades * 100) if trades > 0 else 0.0
    return (
        f"📅 <b>Daily Summary — {date_str}</b>\n\n"
        f"Trades: {trades} ({wins} wins, {losses} losses)\n"
        f"Win rate today: {wr_today:.1f}%\n"
        f"Gross profit: +${gross_profit:,.2f}\n"
        f"Gross loss: -${abs(gross_loss):,.2f}\n"
        f"<b>Net: ${net_profit:+,.2f}</b>\n\n"
        f"Equity: ${current_equity:,.2f}\n"
        f"Rolling WR (20-trade): {rolling_wr * 100:.1f}%\n"
        f"Current risk tier: {current_risk_pct * 100:.1f}%"
    )
