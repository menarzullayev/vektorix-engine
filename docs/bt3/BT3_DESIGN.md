# BT-3 Design — Real-Data Replay + Performance Metrics

## Purpose

Connect the BT-2 ICTScalperAdapter to real XAUUSD historical data via `Mt5HistoricalFetcher`,
and equip `BacktestResult` with the performance metrics needed to answer the "$5000 → ?" question:
profit_factor, final_equity, return_pct, max_drawdown_pct, equity_curve, yearly_returns.

No new Aggregate Root. No new Core BC. ADRs 001–008 unchanged. BT-2 ICT adapter logic unchanged.

---

## Scope Boundary

BT-3 = BT-2 + real MT5 data + performance metrics output.

Simplifications still in effect (carried over from BT-2):

| ID | Description |
|----|-------------|
| S1 | Entry price = bar.close (not signal.entry_price). No slippage. |
| S2 | SL/TP not wired — all exits by reversal signal only. |
| S3 | Bar-close evaluation only — no tick-level tap detection. |

These are explicit scope choices, not defects. BT-4+ scope.

---

## New Components

### 1. `fetch_multi_tf(fetcher, instrument, start, end)`

Loads all 7 ICT timeframes in one call:
`M1, M5, M15, H1, H4, D1, W1`

Skips any TF with 0 bars (MT5 may not have data for all TFs). Returns
`dict[Timeframe, list[Bar]]`.

Location: `vektorix/backtest/data.py`

### 2. `BacktestResult` — new metrics

All computed from `self.trades: list[TradeRecord]` and `self.initial_balance: Money`.
No external state. All properties are deterministic.

| Property | Formula |
|----------|---------|
| `gross_profit` | sum of all positive raw_pnl |
| `gross_loss` | sum of all negative raw_pnl |
| `profit_factor` | gross_profit / |gross_loss| — Inf if no losses, 0 if no trades |
| `final_equity` | initial_balance.amount + total_raw_pnl |
| `return_pct` | total_raw_pnl / initial_balance.amount x 100 |
| `max_drawdown_raw` | max(peak_running - running) over all trades |
| `max_drawdown_pct` | max_drawdown_raw / initial_balance.amount x 100 |
| `equity_curve()` | list[(close_ts, cumulative_equity)] per trade |
| `yearly_returns()` | dict[year, pnl] sorted ascending |

### 3. `BacktestRunner` — new params

```
contract_size: Decimal = Decimal("1")   # XAUUSD = 100 (oz/lot)
initial_balance: Money                   # stored for final_equity calc
```

`initial_balance` passed through to `BacktestResult`. `contract_size` passed to every
`TradeRecord` constructed during replay.

### 4. `scripts/bt3_replay.py`

Standalone CLI entrypoint for Wine/MT5 runtime. Accepts:

```
--from   YYYY-MM-DD   Start date       (default: 2020-01-01)
--to     YYYY-MM-DD   End date         (default: 2025-12-31)
--balance             Initial USD      (default: 5000)
--contract-size       oz/lot           (default: 100)
--drawdown-limit      0..1 threshold   (default: 0.20)
--daily-loss-limit    USD              (default: 500)
```

Fetches all 7 TFs via `fetch_multi_tf`, runs `BacktestRunner + ICTScalperAdapter`,
prints summary + 10-checkpoint equity curve.

---

## Data Flow

```
MT5 terminal (Wine)
  └─ Mt5HistoricalFetcher.fetch(instrument, tf, start, end)
       └─ returns list[Bar]   (7 TFs via fetch_multi_tf)

ICTScalperAdapter(all_bars)    ← BT-2 component, unchanged
  └─ on_bar(H1_bar) → Signal | None

BacktestRunner(bars=H1_bars, contract_size=100, initial_balance=$5000)
  └─ _on_bar loop
       ├─ ICTScalperAdapter.on_bar()  → signal
       ├─ TradingSystem.submit_signal()  ← real Risk + Execution
       ├─ SimBroker.close_position()     ← flat-first S2 simplification
       ├─ TradeRecord(contract_size=100) ← raw_pnl = diff x vol x 100
       └─ SimBroker.update_equity()      ← BT1-02: ratchet peak for ADR-006

BacktestResult
  └─ summary() + equity_curve() + yearly_returns()  → printed to stdout
```

---

## Test Coverage

| Suite | Tests | Requires MT5 |
|-------|-------|-------------|
| `tests/unit/test_bt3_metrics.py` | 18 | No |
| `tests/integration/test_bt3_offline.py` | 4 | No (synthetic bars) |
| `scripts/bt3_replay.py` | manual | Yes (Wine) |

Unit tests use `_trade(pnl_target)` helper that reverse-engineers entry/exit from a
desired raw_pnl, giving exact numeric assertions without MT5 dependency.

---

## Acceptance Criteria

| AC | Status |
|----|--------|
| fetch_multi_tf loads all 7 ICT TFs | PASS |
| profit_factor = gross_profit / |gross_loss| | PASS |
| final_equity = initial_balance + total_raw_pnl | PASS |
| return_pct = total_raw_pnl / initial_balance x 100 | PASS |
| max_drawdown_pct referenced to initial_balance | PASS |
| equity_curve() has one entry per completed trade | PASS |
| yearly_returns() sums to total_raw_pnl | PASS |
| summary() contains all 8 required fields | PASS |
| 0 ruff issues | PASS |
| mypy --strict: 139 files clean | PASS |
| 319 tests pass | PASS |
