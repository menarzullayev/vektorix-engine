# BT-1 Historical Replay Harness — Design Document

**Status:** COMPLETE  
**Scope:** Validation tool only — not a production backtest engine  
**Gate:** Architecture confidence (does NOT improve broker confidence)

---

## 1. Purpose

BT-1 is a deterministic historical bar replay harness that drives the **real production TradingSystem** (Risk → Execution → Reconciliation) against a SimBroker controlled by a MockClock. Its purpose is to find architectural holes and accounting bugs before live trading, not to optimize strategies.

Success criterion: the harness runs without new Aggregate Roots, new Core BCs, or ADR changes. Failure criterion: any of those three.

**Verdict: CONDITIONAL PASS** — see BT1_ARCHITECTURAL_REVIEW.md.

---

## 2. Component Overview

```
HistoricalDataFetcher (data.py)
    ↓ List[Bar]
BarReplayEngine (engine.py)
    ↓ bar-by-bar callbacks
BacktestRunner (runner.py)
    ├── MockClock (clock.py)          ← ClockPort impl
    ├── SimBrokerAdapter              ← BrokerPort impl + ClockPort injection
    ├── SimpleMAStrategy (strategy.py) ← signal generator
    └── TradingSystem (real production composition root)
         ├── RiskService
         ├── ExecutionService
         └── ReconciliationService
              ↓
         BacktestResult
```

---

## 3. MockClock

`vektorix/backtest/clock.py`

Implements `ClockPort` (Protocol: `now() -> Timestamp`). Starts at the first bar's timestamp; `advance(ts)` moves it forward. Raises `ValueError` on backwards advance (time-travel guard).

**Significance:** Injected into SimBrokerAdapter so deal timestamps use bar time, not wall-clock UTC. Without this, ServerTimeWindow reconciliation queries return empty → ANOMALY on every bar (F1 finding).

---

## 4. BarReplayEngine

`vektorix/backtest/engine.py`

Iterates `List[Bar]` and calls `advance(bar.timestamp)` on MockClock before each callback. Provides `step()`, `__iter__()`, `run(on_bar)`, plus `done`, `position`, `total` for progress tracking.

Deterministic: same input → same output, always.

---

## 5. SimpleMAStrategy

`vektorix/backtest/strategy.py`

Two-SMA crossover. Stores `bar.close.value` (Decimal) in a bounded deque. Emits BUY on fast > slow cross, SELL on fast < slow cross. Suppresses consecutive same-direction signals.

Satisfies `StrategyProtocol` (runtime-checkable Protocol).

---

## 6. BacktestRunner

`vektorix/backtest/runner.py`

**Initialization:**
1. Creates `MockClock(first_bar.timestamp)`
2. Creates `SimBrokerAdapter(account_state, clock=self._clock)` — F1 fix
3. Opens SQLite DB, seeds Account into CONNECTED+RECONCILED state
4. Builds real `TradingSystem` (same composition root as live trading)

**Per-bar logic (`_on_bar`):**
1. Calls `strategy.on_bar(bar)` → Signal or None
2. On signal: `broker.set_fill_price(instrument, bar.close.value)` — realistic fill
3. Close open position on reversal via `SimBroker.close_position()` (BT-1 simplification — bypasses ExitOrder lifecycle)
4. Submit entry via `TradingSystem.submit_signal()` (full Risk + Execution path)
5. Reconcile via `TradingSystem.reconcile()` — catches state anomalies

**Daily loss accumulation (F3 fix):** BacktestRunner accumulates `realized_loss_today` from its own trade history (`self._trades`).

---

## 7. HistoricalDataFetcher

`vektorix/backtest/data.py`

Two variants:
- `build_synthetic_bars()`: LCG-based deterministic OHLCV generator for offline CI (no MT5 dependency)
- `Mt5HistoricalFetcher`: wraps `mt5.copy_rates_range`, returns `List[Bar]` with `Price()` wrapped OHLCV fields

`LCG` (A=1664525, C=1013904223, M=2³²) provides deterministic pseudo-randomness without stdlib `random`.

---

## 8. Prohibited Scope

BT-1 explicitly does NOT include:
- Strategy optimizer / parameter sweep / genetic search
- AI / ML signal generation
- DSL or strategy builder
- Dashboard or visualization
- Multi-strategy / portfolio analytics
- ExitOrder lifecycle (close is via SimBroker.close_position directly — BT-2 scope)

---

## 9. Data Flow

```
Bar.close.value (Decimal)
    → set_fill_price()           sets SimBroker fill price
    → submit_signal()            RiskService validates limits
    → ExecutionService           write-ahead + submit to SimBroker
    → SimBroker._open_position() uses injected fill price; timestamps = MockClock.now()
    → ReconciliationService      ServerTimeWindow query uses same MockClock time → HIT
    → BacktestResult             anomaly_count must be 0 on clean replay
```

---

## 10. Test Coverage

| Layer | File | Tests |
|---|---|---|
| Unit | test_backtest_clock.py | 5 |
| Unit | test_backtest_data.py | 7 |
| Unit | test_backtest_strategy.py | 6 |
| Unit | test_backtest_engine.py | 7 |
| Failure path | test_backtest_circuits.py | 7 |
| Integration | test_backtest_e2e.py | 4 |

Total: 36 new tests. Full suite: 264 passing.
