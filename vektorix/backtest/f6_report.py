"""F6 report: the project's mandatory table (one column per capital) and the full trade journal of a continuous run.

Input is a ``walk_forward.WalkForwardResult`` of one trial on ONE continuous account (cost multiple 1.0 = the acceptance view).
Nothing here selects or decides; the demo verdict stays with ``walk_forward.demo_gate``.
"""

from __future__ import annotations

import datetime as dt
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from vektorix.backtest import selection_stats as ss
from vektorix.backtest import walk_forward as wf

DAY_MS = 86_400_000


def _grouped_returns(
    daily_equity: Sequence[tuple[int, float]], start: float, key: Any
) -> list[float]:
    """Returns of consecutive calendar groups (week / month) from the chained day-end equity."""
    last: dict[Any, float] = {}
    for d, eq in daily_equity:
        last[key(dt.date(1970, 1, 1) + dt.timedelta(days=int(d)))] = eq
    out, prev = [], start
    for k in sorted(last):
        out.append(last[k] / prev - 1.0 if prev > 0 else 0.0)
        prev = last[k]
    return out


def table(
    result: wf.WalkForwardResult,
    capital: float,
    contract_size: float,
    digits: int,
    lot_step: float = 0.01,
) -> dict[str, Any]:
    """The mandatory table of one trial and one capital."""
    base = result.base
    trades = list(base.trades)
    net = [float(t["net_usd"]) for t in trades]
    wins = [x for x in net if x > 0]
    step_value = contract_size * lot_step / 10**digits
    slip = sum(
        (abs(t["entry_booked"] - t["entry_px"]) + abs(t["exit_booked"] - t["exit_px"]))
        * t["steps"]
        * step_value
        for t in trades
    )
    comm = sum(float(t["commission_usd"]) for t in trades)
    eq = np.array([e for _, e in base.daily_equity], dtype=float)
    peak = np.maximum.accumulate(np.concatenate(([capital], eq)))
    dd_usd = float(np.max(peak - np.concatenate(([capital], eq))))
    daily = np.asarray(base.daily_returns, dtype=float)
    sharpe_d = (
        float(ss.daily_sharpe(daily[:, None])[0])
        if len(daily) >= 2 and float(daily.std()) > 0
        else float("nan")
    )
    weekly = _grouped_returns(base.daily_equity, capital, lambda d: d.isocalendar()[:2])
    monthly = _grouped_returns(base.daily_equity, capital, lambda d: (d.year, d.month))
    days = max(len(daily), 1)
    risk_ok = [t for t in trades if t["initial_risk_usd"] > 0]
    mean_r = (
        math.fsum(t["net_usd"] / t["initial_risk_usd"] for t in risk_ok) / len(risk_ok)
        if risk_ok
        else float("nan")
    )
    hours = [(t["exit_ms"] - t["entry_ms"]) / 3_600_000 for t in trades]
    return {
        "capital": capital,
        "net_profit_usd": base.net_usd,
        "net_profit_pct": 100.0 * base.net_usd / capital,
        "daily_return_mean_pct": 100.0 * float(daily.mean()) if len(daily) else float("nan"),
        "weekly_return_mean_pct": 100.0 * float(np.mean(weekly)) if weekly else float("nan"),
        "monthly_return_mean_pct": 100.0 * float(np.mean(monthly)) if monthly else float("nan"),
        "win_rate_pct": 100.0 * len(wins) / len(trades) if trades else float("nan"),
        "profit_factor": base.profit_factor,
        "max_dd_mtm_pct": 100.0 * base.max_dd,
        "sharpe_annual": sharpe_d * math.sqrt(252) if sharpe_d == sharpe_d else float("nan"),
        "recovery_factor": base.net_usd / dd_usd if dd_usd > 0 else float("nan"),
        "expectancy_usd": math.fsum(net) / len(net) if net else float("nan"),
        "expectancy_R": mean_r,
        "trades": len(trades),
        "avg_duration_h": math.fsum(hours) / len(hours) if hours else float("nan"),
        "trades_per_day": len(trades) / days,
        "commission_usd": comm,
        "slippage_usd": slip,
        "cost_share_of_gross_profit_pct": 100.0 * (comm + slip) / math.fsum(wins)
        if wins
        else float("nan"),
        "min_lot_trades_pct": 100.0 * sum(bool(t.get("min_lot")) for t in trades) / len(trades)
        if trades
        else float("nan"),
        "risk_over_3pct_trades_pct": 100.0
        * sum(t["initial_risk_usd"] > 0.03 * capital for t in trades)
        / len(trades)
        if trades
        else float("nan"),
        "halted_20pct": any(p.halted for p in base.periods),
    }


def write_journal(path: Path, result: wf.WalkForwardResult) -> int:
    """Every trade of the acceptance view, one JSON object per line (all fields the replay booked)."""
    with path.open("w", encoding="utf-8") as fh:
        for t in result.base.trades:
            fh.write(json.dumps(t, default=str, sort_keys=True) + "\n")
    return len(result.base.trades)
