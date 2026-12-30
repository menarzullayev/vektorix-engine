from __future__ import annotations

from datetime import datetime


def fmt_money(value: float, currency: str = "USD") -> str:
    sign = "+" if value > 0 else ("" if value == 0 else "")
    return f"{sign}${value:,.2f}" if currency == "USD" else f"{sign}{value:,.2f} {currency}"


def fmt_pct(value: float) -> str:
    return f"{value * 100:+.2f}%"


def fmt_price(value: float, digits: int = 2) -> str:
    return f"{value:,.{digits}f}"


def fmt_time(dt: datetime, fmt: str = "%Y-%m-%d %H:%M UTC") -> str:
    return dt.strftime(fmt)


def boot_message(
    broker_name: str,
    account_login: int,
    balance: float,
    currency: str,
    symbol: str,
    timeframes_loaded: dict[str, int],
) -> str:
    tf_lines = "\n".join(f"  • {tf}: {n} bars" for tf, n in timeframes_loaded.items())
    return (
        "🟢 <b>Scalp bot online</b>\n\n"
        f"Broker: <code>{broker_name}</code>\n"
        f"Account: <code>{account_login}</code>\n"
        f"Balance: <b>{fmt_money(balance, currency)}</b>\n"
        f"Symbol: <code>{symbol}</code>\n\n"
        f"Timeframes loaded:\n{tf_lines}"
    )


def heartbeat_message(account_equity: float, currency: str, positions_count: int) -> str:
    return (
        "💓 Heartbeat\n"
        f"Equity: <b>{fmt_money(account_equity, currency)}</b>\n"
        f"Open positions: {positions_count}"
    )


def shutdown_message(reason: str) -> str:
    return f"🔴 <b>Scalp bot stopped</b>\nReason: {reason}"
