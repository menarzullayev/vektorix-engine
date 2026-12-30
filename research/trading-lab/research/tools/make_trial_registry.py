"""Create the pre-registration list of first-wave trials (D-028 / D-029).

The registry is append-only: this script refuses to overwrite an existing registry. Later tools may only
append run records or new trials; nothing is ever deleted, including failed or rejected trials.

Usage: python -I make_trial_registry.py OUT_DIR
"""

from __future__ import annotations

import hashlib
import itertools
import json
import sys
from pathlib import Path

INSTRUMENTS = ["EURUSD", "GBPUSD", "XAUUSD"]
SPEC = "STRATEGY_SPECIFICATIONS.md v1.0 section 7"
REGISTERED = "2026-11-15"

COMMON = {
    "bars_from": "bid", "d1_boundary": "NY 17:00", "risk_fraction": 0.01, "equity_base": "realized balance",
    "capital_views_usd": [10_000, 1_000], "decision_capital_usd": 10_000,
    "cost_views": {"base": "real spread, 0 commission, 0 slippage", "stress": "spread x1.5 + 7 USD/lot round-turn + 1 pip slippage"},
    "filter_views": ["P0", "P1", "P2", "P3"], "atr": "Wilder RMA",
}

GRIDS: dict[str, tuple[dict, dict[str, list]]] = {
    "TURTLE": ({"signal": "V1 close-based", "entry_len": 20, "exit_len": 10, "sl": "2 x ATR(20)", "skip_rule": False, "pyramiding": False, "martingale": False},
               {"tf": ["D1", "H4"]}),
    "TROIKA": ({"tf": "H1", "n_candles": 3, "only_first_troika": True, "levels_from": "fill", "sl": "3-candle extreme -/+ 2 pips",
                "breakeven": "SL to fill at step = ADR/3", "contiguity": "scheduled closures allowed, SOURCE_GAP/INSTRUMENT_GAP cancels"},
               {"adr": ["D1x8", "H1x192x24"], "exit": ["TP1 (1xADR)", "TP3 (3xADR)"]}),
    "BREAKOUT_TARGETS": ({"len": 99, "atr_period": 14, "sl": "signal-bar L/H -/+ 5 x ATR(14)", "tp_from": "fill", "partial_close": False, "breakeven": False,
                          "pivot_tie": "strict >", "wede": "as read from source, golden-tested"},
                         {"tf": ["H1", "M15"], "exit": ["TP1 (0.5R)", "TP2 (1.0R)", "TP3 (1.5R)"]}),
    "NR": ({"setup_rank": "rk as read, ties -> smaller n", "trend_filter": "EMA200 frozen at setup bar close", "inside_bar": False,
            "overlap_block_bars": 50, "stop_orders": "virtual", "tp": "2 x box height from box level",
            "emergency_sl_for_close_based": "opposite box edge -/+ 1 box height (hard, tick level); size computed from it"},
           {"tf": ["H1", "M15"], "pending_expiry_bars": [20, None], "sl": ["hard intrabar at box edge", "close-based + emergency SL"]}),
}


def short(value: object) -> str:
    text = "INF" if value is None else str(value)
    return "".join(ch for ch in text.split(" ")[0].upper() if ch.isalnum())[:8]


def build() -> list[dict]:
    trials = []
    for strategy, (fixed, grid) in GRIDS.items():
        keys = list(grid)
        for combo in itertools.product(*(grid[k] for k in keys)):
            variant = dict(zip(keys, combo, strict=True))
            for instrument in INSTRUMENTS:
                params = {**fixed, **variant}
                digest = hashlib.sha256(json.dumps({"s": strategy, "i": instrument, "p": params}, sort_keys=True).encode()).hexdigest()[:12]
                trials.append({
                    "id": "T-" + "-".join([strategy, *(short(v) for v in combo), instrument]),
                    "strategy": strategy, "instrument": instrument, "variant": variant, "fixed_params": fixed,
                    "param_hash": digest, "spec": SPEC, "registered": REGISTERED, "status": "REGISTERED", "runs": [],
                })
    return trials


def main() -> None:
    out = Path(sys.argv[1])
    target = out / "TRIAL_REGISTRY.json"
    if target.exists():
        raise SystemExit(f"{target} already exists: the registry is append-only, refusing to overwrite")
    trials = build()
    ids = [t["id"] for t in trials]
    assert len(ids) == len(set(ids)), "duplicate trial id"
    registry = {
        "registry_version": 1,
        "created": REGISTERED,
        "rules": [
            "Append-only: trials and run records are never deleted or edited; corrections are new records that reference the old one.",
            "Every backtest run of any trial is recorded (date, data window, cost view, filter view, capital view, code commit, manifest SHA-256, metrics), including failed, aborted and rejected runs.",
            "The trial count N used for DSR/PBO is the number of trials in this file at evaluation time, never fewer.",
            "Any new parameter value, instrument, timeframe or rule variant is a NEW trial and must be registered before it is run.",
            "OOS (2022-01..2024-12) may be opened once per strategy family after parameters are frozen; every opening is a run record with oos_opened=true.",
            "Hold-out (2025-01..2026-10) is never used for selection.",
            "Cost, capital and filter views are reporting views of one trial, not separate trials.",
        ],
        "windows": {"tier": "A (2017-04..2026-10)", "is": "2017-04..2021-12", "oos": "2022-01..2024-12", "holdout": "2025-01..2026-10",
                    "tier_b_stress": "2016-01..2017-03 (separate table, never used for acceptance)"},
        "common": COMMON,
        "trial_count": len(trials),
        "trials": trials,
    }
    out.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(registry, indent=1, ensure_ascii=False), encoding="utf-8")

    lines = ["# TRIAL_REGISTRY — birinchi to'lqin sinovlari ro'yxati (oldindan ro'yxatdan o'tkazilgan)", "",
             f"**Yaratilgan:** {REGISTERED} · **Holat:** {len(trials)} trial, hammasi `REGISTERED` (birortasi ishga tushirilmagan) · **Manba:** `TRIAL_REGISTRY.json` (mashina o'qiydigan asl nusxa) · **Qarorlar:** D-028, D-029", "",
             "## Qoidalar"]
    lines += [f"{i}. {r}" for i, r in enumerate(registry["rules"], 1)]
    lines += ["", "## Davrlar", "| Davr | Oraliq |", "|---|---|"] + [f"| {k} | {v} |" for k, v in registry["windows"].items()]
    lines += ["", "## Sinovlar", "| # | ID | Strategiya | Instrument | Variant | Hash | Holat |", "|---|---|---|---|---|---|---|"]
    for n, t in enumerate(trials, 1):
        variant = ", ".join(f"{k}={'cheksiz' if v is None else v}" for k, v in t["variant"].items())
        lines.append(f"| {n} | `{t['id']}` | {t['strategy']} | {t['instrument']} | {variant} | `{t['param_hash']}` | {t['status']} |")
    lines += ["", "## Hisobot ko'rinishlari (trial emas)",
              "Har bir trial quyidagi ko'rinishlarda hisobot qilinadi: xarajat {asosiy, stress} × kapital {10 000, 1 000 USD} × filtr {P0…P3} × `DEGRADED` oylar {bilan, ularsiz}. "
              "Qabul qarori: 10 000 USD, stress xarajat, daraja A.", ""]
    (out / "TRIAL_REGISTRY.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(trials)} trials -> {target}")


if __name__ == "__main__":
    main()
