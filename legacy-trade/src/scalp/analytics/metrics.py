from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from statistics import mean, stdev

from scalp.utils.decimals import safe_div


@dataclass(slots=True)
class TradeStats:
    total_trades: int
    wins: int
    losses: int
    win_rate: float
    gross_profit: float
    gross_loss: float
    net_profit: float
    profit_factor: float
    avg_win: float
    avg_loss: float
    expectancy: float
    largest_win: float
    largest_loss: float
    longest_win_streak: int
    longest_loss_streak: int
    avg_duration_minutes: float


@dataclass(slots=True)
class EquityStats:
    starting_equity: float
    ending_equity: float
    peak_equity: float
    trough_equity: float
    max_drawdown_abs: float
    max_drawdown_pct: float
    return_pct: float
    sharpe_daily: float


def compute_trade_stats(trades: list[dict]) -> TradeStats:
    if not trades:
        return TradeStats(0, 0, 0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0, 0, 0.0)

    profits = [t["profit"] for t in trades]
    wins = [p for p in profits if p > 0]
    losses = [p for p in profits if p <= 0]

    gross_profit = sum(wins)
    gross_loss = sum(losses)
    net_profit = gross_profit + gross_loss

    win_rate = safe_div(len(wins), len(trades))
    avg_win = safe_div(gross_profit, len(wins))
    avg_loss = safe_div(gross_loss, len(losses))
    profit_factor = safe_div(gross_profit, abs(gross_loss), default=float("inf") if gross_profit > 0 else 0.0)

    expectancy = win_rate * avg_win + (1 - win_rate) * avg_loss

    longest_win_streak = _longest_streak(profits, positive=True)
    longest_loss_streak = _longest_streak(profits, positive=False)

    durations = [t.get("duration_seconds", 0) / 60.0 for t in trades]

    return TradeStats(
        total_trades=len(trades),
        wins=len(wins),
        losses=len(losses),
        win_rate=win_rate,
        gross_profit=gross_profit,
        gross_loss=gross_loss,
        net_profit=net_profit,
        profit_factor=profit_factor,
        avg_win=avg_win,
        avg_loss=avg_loss,
        expectancy=expectancy,
        largest_win=max(wins) if wins else 0.0,
        largest_loss=min(losses) if losses else 0.0,
        longest_win_streak=longest_win_streak,
        longest_loss_streak=longest_loss_streak,
        avg_duration_minutes=mean(durations) if durations else 0.0,
    )


def compute_equity_stats(equity_curve: list[tuple[datetime, float]]) -> EquityStats:
    if not equity_curve:
        return EquityStats(0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0)

    values = [v for _, v in equity_curve]
    start = values[0]
    end = values[-1]
    peak = max(values)
    trough = min(values)

    running_peak = values[0]
    max_dd = 0.0
    for v in values:
        running_peak = max(running_peak, v)
        dd = running_peak - v
        if dd > max_dd:
            max_dd = dd
    max_dd_pct = safe_div(max_dd, peak) if peak > 0 else 0.0

    daily_returns = _daily_returns(equity_curve)
    sharpe = _annualized_sharpe(daily_returns)

    return EquityStats(
        starting_equity=start,
        ending_equity=end,
        peak_equity=peak,
        trough_equity=trough,
        max_drawdown_abs=max_dd,
        max_drawdown_pct=max_dd_pct,
        return_pct=safe_div(end - start, start) if start > 0 else 0.0,
        sharpe_daily=sharpe,
    )


def per_setup_stats(trades: list[dict]) -> dict[str, TradeStats]:
    by_setup: dict[str, list[dict]] = {}
    for t in trades:
        key = t.get("setup_type", "unknown")
        by_setup.setdefault(key, []).append(t)
    return {setup: compute_trade_stats(items) for setup, items in by_setup.items()}


def _longest_streak(profits: list[float], positive: bool) -> int:
    longest = 0
    current = 0
    for p in profits:
        if (positive and p > 0) or (not positive and p <= 0):
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest


def _daily_returns(equity_curve: list[tuple[datetime, float]]) -> list[float]:
    by_day: dict[str, list[float]] = {}
    for ts, v in equity_curve:
        key = ts.strftime("%Y-%m-%d")
        by_day.setdefault(key, []).append(v)
    daily_close = []
    for day in sorted(by_day):
        daily_close.append(by_day[day][-1])
    returns = []
    for i in range(1, len(daily_close)):
        if daily_close[i - 1] > 0:
            returns.append((daily_close[i] - daily_close[i - 1]) / daily_close[i - 1])
    return returns


def _annualized_sharpe(daily_returns: list[float]) -> float:
    if len(daily_returns) < 2:
        return 0.0
    avg = mean(daily_returns)
    std = stdev(daily_returns)
    if std == 0:
        return 0.0
    return (avg / std) * (252 ** 0.5)
