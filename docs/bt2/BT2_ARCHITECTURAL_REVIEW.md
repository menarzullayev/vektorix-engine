# BT-2 Architectural Review

## Scope

BT-2 connects `ICTScalper` (legacy-trade, production signal engine) to `BacktestRunner`
(VektoriX, BT-1) via an adapter. The review checks whether all Architectural AC from the
BT-2 /goal specification are met.

---

## Architectural Acceptance Criteria

### AC-A1: No new Aggregate Root

**Status: PASS**

`Account` remains the only Aggregate Root (ADR-001). `ICTScalperAdapter` is a stateless-ish
adapter in `vektorix/backtest/` (infrastructure layer). `_last_side` is ephemeral suppression
state, not domain state. No new BC introduced.

### AC-A2: ADR-001..008 unchanged

**Status: PASS**

Verified by ruff + mypy diff — no modifications to:
- `vektorix/core/` (domain model, shared kernel, risk, ports contracts)
- `vektorix/adapters/` (except UP037 cosmetic quote fix in SimBrokerAdapter)
- `docs/adr/` — no ADR modified

### AC-A3: BacktestRunner unchanged

**Status: PASS**

`BacktestRunner` calls `strategy.on_bar(bar) → Signal | None` via `StrategyProtocol`. The
ICT adapter implements that seam exactly. No changes to `runner.py`.

### AC-A4: ICT logic unchanged

**Status: PASS**

`ICTScalper`, `MultiTimeframeStore`, all `scalp.*` modules untouched. The adapter wraps them
without modification.

### AC-A5: Broker truth model unchanged

**Status: PASS**

`SimBrokerAdapter` is the single source of truth for fills. ICTScalperAdapter produces
`Signal` objects; the broker decides whether to fill them. The F1 MockClock fix (BT-1) holds
— `reconcile_anomalies == 0` in all integration tests.

### AC-A6: Float/Decimal boundary enforced

**Status: PASS**

All `Decimal → float` conversion is isolated to `_to_ict_bar()` (once at init per bar). No
`float()` calls in `on_bar()` except for `current_price = float(bar.close.value)` passed to
`evaluate_all_taps`. VektoriX domain objects (`Price`, `Money`, `Quantity`) remain `Decimal`
throughout. ICT internals operate in `float` throughout — this is a domain boundary, not a bug.

### AC-A7: No look-ahead in store view

**Status: PASS**

`_slice_to(bars, now_utc)` uses `bisect.bisect_right` with `<=` semantics — only bars with
`time <= bar.timestamp.value` are visible to ICT during `update_pois` and `evaluate_all_taps`.
Verified by `test_slice_to_excludes_future`.

---

## Findings

### F-BT2-01: ICT Clock not injected with MockClock

**Severity: LOW (no functional impact)**

`ICTScalperAdapter` passes `Clock()` (real wall-clock) to `ICTScalper`. However, ICT's
`evaluate_killzones(now_utc, clock, ...)` uses the `now_utc` parameter, not `clock.now_utc()`,
for all time-based decisions. The `Clock` object is passed only for session-level metadata.
Backtest determinism is unaffected. This is explicitly documented in the module docstring.

Resolution: accepted — no change needed for BT-2 or BT-3.

### F-BT2-02: SL/TP not wired (S2)

**Severity: INFO (by design, BT-3 scope)**

`ICTScalper` computes `stop_loss` and `take_profit` levels per signal. `BacktestRunner`
currently has no mechanism to auto-close positions at these prices. All trades remain open
until end of replay or manual close signal. Win/loss classification in `BacktestResult` is
therefore based on raw P&L at exit, not ICT targets.

Resolution: BT-3 will wire SL/TP into the broker fill model.

### F-BT2-03: StoreCapacityConfig ring-buffer not validated

**Severity: LOW**

`MultiTimeframeStore` uses ring buffers (M1=5000, M5=3000 etc.). With 2000 M1 bars in the
integration test, the ring is not exhausted. For real 2020→2025 replay (≈2.6M M1 bars),
only the last 5000 are accessible to ICT — this is by design (ICT only needs recent context)
but is not explicitly tested.

Resolution: acceptable for BT-2; note for BT-3 real-data run.

---

## Test Statistics

| Suite | Tests | Pass | Fail |
|---|---|---|---|
| Unit (test_ict_adapter) | 11 | 11 | 0 |
| Integration (test_bt2_replay) | 4 | 4 | 0 |
| Full suite (all BT-1 + BT-2) | 279 | 279 | 0 |

Pre-existing mypy errors (unrelated): 2 in `test_mt5_adapter.py` (BT-1 backlog).

---

## Open Backlog

| ID | Item | Gate |
|---|---|---|
| BT1-01 | `SymbolSpec.contract_size` → correct P&L formula | Founder Pilot |
| BT1-02 | `SimBroker.update_equity()` + drawdown circuit test | Founder Pilot |
| BT3-01 | SL/TP wiring into BacktestRunner | BT-3 |
| BT3-02 | Real MT5 XAUUSD 2020→2025 replay | BT-3 / D3 |
| D3-01 | Real NLV-W2 fill + W5 reconcile (market-dependent) | D3 |

---

## Verdict

**BT-2: CONDITIONAL PASS**

All Architectural AC are met. The adapter correctly bridges `ICTScalper` to `BacktestRunner`
without violating any ADR. 279/279 tests pass. Ruff + mypy --strict clean (2 pre-existing
errors in unrelated file).

The "CONDITIONAL" reflects two inherited BT-1 gaps (BT1-01, BT1-02) that must be resolved
before Founder Pilot: P&L correctness (contract_size) and drawdown circuit validation under
replay load. BT-2 itself introduces no new architectural debt.

**Next:** BT1-01 + BT1-02 (complete BT-1 FULL PASS) → BT-3 (SL/TP, real data) in parallel
with D3 (live MT5 fill + reconcile).
