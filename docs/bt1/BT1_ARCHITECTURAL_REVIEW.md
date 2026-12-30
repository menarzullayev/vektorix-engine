# BT-1 Architectural Review

**Verdict: CONDITIONAL PASS**  
**Score: 90/100** (same confidence tier as P0 Discovery)  
**Date:** 2026-06-22

---

## 1. Success Criteria Check

| Criterion | Result |
|---|---|
| No new Aggregate Root required | PASS — BacktestRunner uses existing `Account` |
| No new Core BC required | PASS — `backtest` is a supporting context under `vektorix/backtest/` |
| No ADR change required | PASS — existing ADR-001..008 unchanged; `backtest` added to arch fitness allowlist |
| Arch fitness gate stays green | PASS — 264 tests, 0 failures |
| Reconcile anomalies == 0 on clean replay | PASS — F1 fix confirmed by `test_normal_replay_no_anomalies` |
| mypy --strict clean (BT-1 code) | PASS — 0 new errors; 2 pre-existing in test_mt5_adapter.py |

---

## 2. Architectural Findings

### F1 — SimBroker Wall-Clock Gap (CRITICAL → FIXED)

**Discovery:** SimBrokerAdapter._now() called `datetime.now(UTC)`. During replay at historical bar time (e.g., 2025-01-01), deal timestamps were real wall-clock UTC (2026-xx). The `ServerTimeWindow` reconciliation query searched the historical window — finding nothing — and returned ANOMALY on every single bar.

**Fix:** `SimBrokerAdapter.__init__` now accepts `clock: ClockPort | None = None`. When injected, `_now()` delegates to `clock.now()` instead of wall-clock. BacktestRunner always injects MockClock.

**Impact:** This was a latent production bug in how SimBroker would behave in any time-shifted context (not just backtest). The fix is backward compatible: existing tests pass `clock=None` and get the original wall-clock behavior.

**Code:** `vektorix/adapters/sim_broker/adapter.py` (backward-compatible injection, `TYPE_CHECKING` guard to avoid circular import)

---

### F2 — Missing contract_size in SymbolSpec (MEDIUM → DOCUMENTED)

**Discovery:** `SymbolSpec` has no `contract_size` field. XAUUSD 1 standard lot = 100 troy oz. P&L computed as `(exit_price - entry_price) × volume` is in "price-units × lots", not account currency — understated by 100× for XAUUSD.

**Impact on BT-1:** `BacktestResult.total_raw_pnl` and `max_drawdown_raw` are labeled `[price-units, F2]` in `summary()`. The labels prevent silent misinterpretation.

**Action post-BT-1:** Add `contract_size: Decimal` to `SymbolSpec`; `Mt5Adapter` reads `symbol_info().trade_contract_size`.

---

### F3 — realized_loss_today Ownership (LOW → DOCUMENTED)

**Discovery:** `TradingSystem.submit_signal()` takes `realized_loss_today: Money` as a caller-supplied parameter. There is no built-in daily accumulation inside the system. If a live caller passes `Money.zero()` on every call, the daily loss circuit never fires regardless of actual P&L.

**Impact on BT-1:** BacktestRunner explicitly accumulates from `self._trades` via `_compute_daily_loss()`. This is correct but non-obvious.

**Action post-BT-1:** Document the caller responsibility in `submit_signal` docstring; consider an accumulator helper in the live `TradingLoop`.

---

### F4 — SimBroker Static Account State (MEDIUM → DOCUMENTED)

**Discovery:** `SimBrokerAdapter.get_account()` always returns the initial `AccountState`. Equity never decreases when positions lose money. The drawdown circuit (which compares peak_equity vs current equity from broker read) cannot fire in backtest.

**Impact on BT-1:** `test_drawdown_circuit_can_trip` was REMOVED from scope; replaced with `test_daily_loss_circuit_trips_with_tiny_limit` which tests the one circuit that IS exercisable.

**Action post-BT-1:** Add `update_equity(new_equity: Money) -> None` to SimBrokerAdapter.

---

## 3. Architecture Fitness

| ADR | Rule | BT-1 status |
|---|---|---|
| ADR-001 | Core never imports adapters | PASS — backtest imports ports, not adapters |
| ADR-001 | No rogue top-level BC | PASS — `backtest` added to allowlist with comment |
| ADR-002 | Strategy ↮ capital seam | PASS — SimpleMAStrategy only emits Signal |
| ADR-003 | No event sourcing | PASS — no replay/apply/event-store in backtest code |
| ADR-004..008 | Domain model integrity | PASS — no new AR, no frozen VO mutation |

---

## 4. Scope Violations — None

BT-1 did not implement:
- Optimizer / parameter sweep
- AI / ML features
- DSL or strategy builder
- Dashboard or visualization
- Multi-strategy / portfolio analytics

---

## 5. Confidence Change

| Dimension | Before BT-1 | After BT-1 |
|---|---|---|
| Architecture correctness | Medium (untested live) | High (exercised under replay) |
| Accounting logic | Medium | High (reconcile confirmed clean) |
| Broker confidence | LOW | LOW (unchanged — #1 risk) |

**The #1 unknown remains:** the live execution write-path (`order_send → fill → close → history_deals → reconcile`). BT-1 does NOT address this. D2/D3 live empirical validation is the only path to raising broker confidence.

---

## 6. Post-BT-1 Backlog (in priority order)

1. **Add `contract_size` to `SymbolSpec`** — fixes F2, required for accurate P&L in any reporting
2. **Add `update_equity()` to SimBrokerAdapter** — enables drawdown circuit testing in BT-2
3. **Document `realized_loss_today` caller contract** — prevents silent daily-loss bypass in live code
4. **Pre-existing mypy errors in test_mt5_adapter.py** — fix `FakeMt5.ORDER_FILLING_RETURN` and None assignment (lines 258, 269)

---

## 7. Final Verdict

**CONDITIONAL PASS**

BT-1 achieved its stated goal: the architecture required no new Aggregate Roots, no new Core BCs, and no ADR changes. The harness found 4 real architectural gaps (F1..F4). F1 was fixed within BT-1 scope. F2, F3, F4 are documented with concrete post-BT-1 actions.

The conditional is not a failure — it is the expected result of a validation exercise designed to find gaps. The architecture is structurally sound. The open items are accounting-layer improvements, not fundamental design flaws.
