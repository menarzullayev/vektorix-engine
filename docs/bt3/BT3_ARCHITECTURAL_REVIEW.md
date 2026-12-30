# BT-3 Architectural Review

## Scope

BT-3 extends BT-2 with real MT5 historical data fetching and a complete performance metrics
layer on `BacktestResult`. This review verifies that BT-3 additions comply with ADRs 001–008
and the hexagonal architecture contract.

---

## Architectural Acceptance Criteria

### AC-A1: No new Aggregate Root

**Status: PASS**

`Account` remains the sole Aggregate Root (ADR-001). `BacktestResult` is a plain `@dataclass`
value object — no identity, no lifecycle, no repository. `fetch_multi_tf` is a pure function
in the infrastructure layer. No new BC introduced.

### AC-A2: ADR-001..008 unchanged

**Status: PASS**

Verified by diff — no modifications to:
- `vektorix/core/` (domain, shared kernel, risk, ports contracts)
- `vektorix/adapters/sim_broker/` (BT1-02 `update_equity` already committed in previous step)
- `docs/adr/` — no ADR modified

### AC-A3: BT-2 adapter unchanged

**Status: PASS**

`vektorix/backtest/ict_adapter.py` is untouched in BT-3. `ICTScalperAdapter.on_bar()` contract
unchanged. `_to_ict_bar` and `_slice_to` unchanged.

### AC-A4: All new logic lives in the backtest package (not core/adapters)

**Status: PASS**

- `vektorix/backtest/data.py` — `fetch_multi_tf` (infrastructure helper)
- `vektorix/backtest/runner.py` — `BacktestResult` metrics, `BacktestRunner` new params
- `scripts/bt3_replay.py` — CLI entrypoint (outside vektorix package)

No leakage into `vektorix/core/` or `vektorix/adapters/` (excluding the already-committed
BT1-02 `SimBroker.update_equity` which is a ports contract extension, not a domain rule).

### AC-A5: Decimal arithmetic — no float contamination in P&L

**Status: PASS**

All new metric computations (`gross_profit`, `gross_loss`, `profit_factor`, `return_pct`,
`max_drawdown_raw`, `equity_curve`, `yearly_returns`) operate on `Decimal` throughout.

`float()` appears ONLY in `summary()` for human-readable formatting (`{float(x):.1%}`) and
in `scripts/bt3_replay.py` for print output — neither path feeds back into any computation.

### AC-A6: No look-ahead bias introduced

**Status: PASS**

`fetch_multi_tf` fetches the full date range upfront, but `ICTScalperAdapter._slice_to()`
(BT-2 component, unchanged) enforces the no-look-ahead invariant at each bar: the store view
is filtered to `bar.timestamp` before calling the ICT engine. BT-3 does not weaken this.

### AC-A7: Test isolation — no MT5 dependency in unit/offline tests

**Status: PASS**

- `tests/unit/test_bt3_metrics.py` (18 tests): zero imports from `vektorix.backtest.data`
  or `MetaTrader5`. Uses `_trade(pnl_target)` helper only.
- `tests/integration/test_bt3_offline.py` (4 tests): uses `build_synthetic_bars`, not
  `Mt5HistoricalFetcher`. No `MetaTrader5` import.
- `scripts/bt3_replay.py`: imports `MetaTrader5` only inside `main()` after `try/except
  ImportError` guard — offline unit tests never trigger this path.

---

## Quality Gates

| Gate | Result |
|------|--------|
| ruff check vektorix/ tests/ | 0 issues |
| mypy --strict vektorix/ tests/ | 0 errors (139 files) |
| pytest tests/ | 319 passed |
| No new ADR violations | PASS |
| No float in P&L computation path | PASS |

---

## Verdict

**BT-3: ARCHITECTURAL PASS**

All metrics are deterministic, Decimal-clean, and derivable from `list[TradeRecord]` + one
`Money` field — no hidden state. The "$5000 → ?" question is now answerable from any
completed `BacktestResult`. The real-data path (`scripts/bt3_replay.py`) is ready for
execution under Wine/MT5 when the terminal is available.

**Open items (not BT-3 scope):**

| Item | Scope |
|------|-------|
| S1: entry price = bar.close (no slippage) | BT-4 |
| S2: SL/TP exits (not reversal-only) | BT-4 |
| S3: tick-level stop evaluation | BT-4 |
| Real 2020–2025 XAUUSD run result | Pending MT5 terminal |
| Strategy profitability verdict ($5000 → ?) | Pending real-data run |
