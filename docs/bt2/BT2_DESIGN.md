# BT-2 Design — ICT Historical Replay Integration

## Purpose

Connect the production `ICTScalper` (legacy-trade) to `BacktestRunner` (VektoriX) via the
adapter pattern so that historical XAUUSD data can be replayed through real ICT signal logic.
No new Aggregate Root. No new Core BC. ADR-001..008 unchanged. BacktestRunner unchanged. ICT
logic unchanged.

---

## Components

### 1. `_to_ict_bar(bar: VktBar) → IctBar`

Pure function. All `Decimal → float` conversion lives here and nowhere deeper.

```
VktBar.timestamp.value  → IctBar.time      (datetime, UTC)
VktBar.open.value       → IctBar.open      (float)
VktBar.high.value       → IctBar.high      (float)
VktBar.low.value        → IctBar.low       (float)
VktBar.close.value      → IctBar.close     (float)
int(VktBar.volume)      → IctBar.tick_volume (int)
```

### 2. `_slice_to(bars, cutoff) → list[IctBar]`

O(log n) binary search (`bisect.bisect_right`) over pre-sorted bar lists. Returns all bars
with `time <= cutoff`. Ensures the store view at each driver bar contains only information
available at that moment — no look-ahead.

### 3. `default_ict_config() → StrategyConfig`

Standard XAUUSD parameters. Killzones: London 07:00-10:00, NY 13:00-16:30, LondonNY 12:00-14:00
UTC. Silver Bullet: 03:00-04:00, 10:00-11:00, 15:00-16:00 UTC. Confluence thresholds:
DIAMOND≥25, GOLD≥22, SILVER≥19 (default min tier for signal acceptance).

### 4. `ICTScalperAdapter` (StrategyProtocol impl)

**Init (once):** Converts all `VktBar` lists → `IctBar` lists per timeframe. Skips M30
(VektoriX-only TF; no ICT equivalent). Sorts each list ascending by time for `_slice_to`.
Instantiates `ICTScalper` with the config, a `Clock()`, and a `_SymbolRounder` duck-type.

**`on_bar(bar: VktBar) → Signal | None` (per driver bar):**

```
bar.timestamp.value                       → now_utc
float(bar.close.value)                    → current_price

MultiTimeframeStore(capacity)             → fresh store per bar
  _slice_to(ict_bars[tf], now_utc)        → for each TF
  store.replace(tf, sliced)

ict.update_pois(store, now_utc)           → POI catalogue refresh
ict.evaluate_all_taps(store, price, now)  → list[IctSignal]

pick best tier (DIAMOND > GOLD > SILVER > BRONZE)
filter below min_tier
suppress consecutive same-side (S4)
map direction LONG→BUY / SHORT→SELL
return Signal(instrument, side, sid, timestamp, lot_size)
```

---

## Timeframe Mapping

| VktTimeframe | IctTimeframe | Handled |
|---|---|---|
| M1  | M1  | ✅ converted |
| M5  | M5  | ✅ converted |
| M15 | M15 | ✅ converted |
| M30 | — | ✅ silently skipped (M30 not in ICT) |
| H1  | H1  | ✅ converted (driver TF in integration tests) |
| H4  | H4  | ✅ converted |
| D1  | D1  | ✅ converted |
| W1  | W1  | ✅ converted |

---

## BT-2 Simplifications (in-scope, by design)

| ID | Simplification | BT-3 scope |
|---|---|---|
| S1 | Entry price = `bar.close` (not `signal.entry_price`) | BT-3 fill model |
| S2 | SL/TP from ICT signal not wired into BacktestRunner | BT-3 |
| S3 | Evaluation at bar close; no intra-bar tick-level tap | BT-3 |
| S4 | Consecutive same-side signals suppressed | retained |

---

## Data Flow

```
Historical data (MT5 / synthetic)
        │
        ▼ dict[VktTimeframe, list[VktBar]]
ICTScalperAdapter.__init__()
  → _to_ict_bar() × N                 (Decimal→float boundary, once at init)
  → sorted IctBar lists per TF
        │
  BacktestRunner.run()
  for bar in H1 bars:                 (driver TF)
    signal = adapter.on_bar(bar)
      ├─ _slice_to() per TF           (O(log n) deterministic view)
      ├─ store.replace() per TF
      ├─ ict.update_pois()
      ├─ ict.evaluate_all_taps()
      └─ best-tier selection + S4 filter
    if signal:
      risk_engine.check(signal)
      if approved:
        broker.open_position(signal)
        deal recorded in BookEntry
  BacktestResult (trade_count, win_rate, pnl, drawdown, equity_curve)
```

---

## Architectural Constraints Satisfied

- **No new Aggregate Root** — `Account` remains the only AR for position state.
- **No new Core BC** — adapter lives in `vektorix/backtest/` (infra layer).
- **ADR-001..008 unchanged** — broker truth model, risk engine, ports unmodified.
- **BacktestRunner unchanged** — `StrategyProtocol.on_bar(bar) → Signal | None` is the seam.
- **ICT logic unchanged** — `ICTScalper`, `MultiTimeframeStore`, all scalp.* untouched.
- **sys.path injection** — isolated to `ict_adapter.py` import-time; no pip wheel required.

---

## Test Coverage

### Unit (`tests/unit/test_ict_adapter.py`)

| Test | Covers |
|---|---|
| `test_to_ict_bar_time_matches` | datetime passthrough |
| `test_to_ict_bar_ohlcv_are_float` | Decimal→float boundary |
| `test_to_ict_bar_volume_is_int` | volume type |
| `test_slice_to_empty_list` | empty input |
| `test_slice_to_includes_exact_cutoff` | bisect boundary inclusive |
| `test_slice_to_excludes_future` | no look-ahead |
| `test_slice_to_all_when_cutoff_past_last` | full list |
| `test_adapter_returns_none_before_warmup` | ICT warmup guard |
| `test_m30_bars_silently_skipped` | M30 filtering |
| `test_adapter_accepts_empty_bars_dict` | empty init |
| `test_adapter_suppresses_consecutive_same_side` | S4 gate |

### Integration (`tests/integration/test_bt2_replay.py`)

| Test | AC |
|---|---|
| `test_ict_replay_completes` | AC-F1, AC-F2, AC-A2 |
| `test_ict_replay_deterministic` | AC-F3 |
| `test_ict_replay_risk_gate_active` | AC-A3 |
| `test_ict_replay_summary_printable` | result fields complete |

---

## Open Items (BT-3 / BT1 backlog)

| ID | Item | Priority |
|---|---|---|
| BT1-01 | `SymbolSpec.contract_size` → P&L formula | before Founder Pilot |
| BT1-02 | `SimBroker.update_equity()` + drawdown circuit test | before Founder Pilot |
| BT3-01 | Wire `signal.stop_loss` / `signal.take_profit` into BacktestRunner | BT-3 |
| BT3-02 | Intra-bar tap detection (tick-level) | BT-3 |
| BT3-03 | Real MT5 XAUUSD 2020→2025 replay | BT-3 / D3 |
