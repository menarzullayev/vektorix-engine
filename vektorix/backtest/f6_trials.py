"""F6 trial registry fragment for prereg-v4: 6 active trials + 3 reserved slots (9 of the 36-trial v4 budget). DRAFT, no results.

Active: EURUSD / GBPUSD / XAUUSD x exit variant (``tp1R`` target 1 R, ``time`` no target). Reserved slots (counted in the DSR N
from the start) exist only for contingencies written in advance: an FFF-decider substitution (new trial, one slot per
instrument affected) - never for a post-result variant.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from vektorix.backtest import f6_signals as sig
from vektorix.backtest import f6_walkforward as wf

SYMBOLS = ("EURUSD", "GBPUSD", "XAUUSD")
N_PRIOR = 141  # owner decision 2026-12-30: earlier trials 96 + the rest the owner counted, DSR is computed with this number
F6_BUDGET, V4_BUDGET = 9, 36
COMMON = {
    "timeframe": "H4 (NY-close grid)",
    "compression": f"ATR_dt(5)/ATR_dt(20) <= {sig.Q}",
    "box_bars": sig.BOX_BARS,
    "buffer": "s_med points",
    "entry": "next bar open after the first bar with C > q closes outside the box +- buffer",
    "stop": "opposite box edge -+ buffer",
    "time_exit_bars": sig.TIME_EXIT_BARS,
    "estimator": "BCL shortest-half (decider), FFF sensitivity",
    "estimation_window_trading_days": 150,
    "risk_per_trade": 0.01,
    "cost_view": "S2+W1+G90 (gold slippage 1.5 x spread)",
}


def param_hash(params: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(params, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:12]


def build() -> dict[str, Any]:
    trials = []
    for s in SYMBOLS:
        for v in sig.VARIANTS:
            p = {**COMMON, "instrument": s, "variant": v, "target_R": sig.VARIANTS[v]}
            trials.append(
                {
                    "id": f"F6-{s}-{v}",
                    "strategy": "F6",
                    "instrument": s,
                    "variant": {"param": "target_R", "value": str(sig.VARIANTS[v] or "none")},
                    "param_hash": param_hash(p),
                    "status": "DRAFT",
                    "runs": [],
                }
            )
    reserve = [
        {
            "id": f"F6-RESERVE-{i}",
            "strategy": "F6",
            "status": "RESERVED",
            "use": "FFF-decider substitution for one instrument (only if A1-A3 fail on the primary), nothing else",
        }
        for i in (1, 2, 3)
    ]
    n_used = len(trials) + len(reserve)
    assert n_used == F6_BUDGET
    return {
        "registry_version": "4-F6-fragment",
        "status": "DRAFT",
        "created": "2026-12-30",
        "rules": [
            "DRAFT: not frozen, no tag. Nothing here is a result.",
            "A new parameter value, instrument or rule variant is a NEW trial and must be registered before it runs.",
            "Cost, swap and capital views ($50 / $100) are reporting views of one trial, not separate trials.",
            "Selection between the two exit variants inside a walk-forward fold is part of the walk-forward procedure, not a trial.",
        ],
        "windows": {
            "trading": f"{wf.FIRST_TRADE_MONTH}..{wf.LAST_MONTH}",
            "warmup_first_month": "2016-10",
            "walk_forward": {
                "train_months": wf.TRAIN_M,
                "test_months": wf.TEST_M,
                "folds": len(wf.folds()),
            },
        },
        "dsr_n_prior": N_PRIOR,
        "f6_trials": n_used,
        "v4_budget": V4_BUDGET,
        "dsr_n_note": "N = 141 = 96 prior + 36 Exness (incl. F6) + 9 crypto (decided 2026-12-30)",
        "gate": wf.GATE,
        "trials": trials + reserve,
    }
