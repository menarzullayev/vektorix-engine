# BT-1 Failure Matrix

**Status:** Complete  
**Purpose:** Documents what failure modes BT-1 can and cannot exercise

---

## Circuit Breakers — Coverage

| Circuit | Testable in BT-1? | Test | Notes |
|---|---|---|---|
| Daily loss limit | YES | `test_daily_loss_circuit_trips_with_tiny_limit` | Caller accumulates via `_compute_daily_loss()` |
| Max position size | YES | Via `risk_params.max_position_size` | RiskService enforces before submit |
| Total exposure cap | YES | Via `risk_params.total_exposure_cap` | RiskService enforces |
| Drawdown limit | NO | — | F4: SimBroker.get_account() returns static equity; equity never decreases |
| Broker unreachable | Partial | Pre-existing failure_path tests | Not exercised mid-replay |

---

## Reconciliation — Coverage

| Scenario | BT-1 Status | Notes |
|---|---|---|
| Clean replay (no ANOMALY) | PASS | `test_normal_replay_no_anomalies` — 0 anomalies confirmed |
| UNKNOWN outcome (ack lost) | Pre-existing | `execute_silently` path tested in existing failure_path suite |
| Duplicate fill | Pre-existing | Existing failure_path suite |
| None ≠ flat read | Pre-existing | Existing failure_path suite |
| ServerTimeWindow miss | FIXED (F1) | Was broken before BT-1; MockClock injection fixes it |

---

## SimBroker Injection Points Used

| Injection | Method | Used by BT-1 |
|---|---|---|
| Clock injection | `__init__(clock=...)` | YES — F1 fix |
| Fill price | `set_fill_price(instrument, price)` | YES — realistic bar-close fills |
| Unreachable | `set_unreachable(True)` | NO (pre-existing tests only) |
| REJECTED/UNKNOWN | `fail_next_submit(result)` | NO (pre-existing tests only) |
| Silent fill | `execute_silently(request)` | NO (pre-existing tests only) |
| Check rejection | `reject_next_check()` | NO (pre-existing tests only) |

---

## Failure Modes NOT Exercisable in BT-1

| Failure | Reason | Post-BT-1 Action |
|---|---|---|
| Drawdown circuit trip | SimBroker static account (F4) | Add `update_equity()` to SimBroker |
| Real MT5 order rejection | SimBroker always accepts | D2/D3 live validation |
| Partial fills | SimBroker: fill or nothing | MT5 specific; live only |
| Slippage | Fill at exact bar.close | Unrealistic; add spread model in BT-2 |
| Session gaps (weekends) | Synthetic bars have no gaps | Mt5HistoricalFetcher handles real gaps |

---

## Failure Path Tests Summary

`tests/failure_path/test_backtest_circuits.py`

| Test | What it verifies |
|---|---|
| `test_normal_replay_no_anomalies` | F1 fix: MockClock → 0 reconcile anomalies |
| `test_daily_loss_circuit_trips_with_tiny_limit` | Daily loss circuit fires via caller-supplied `realized_loss_today` |
| `test_risk_rejects_oversized_position` | max_position_size gate blocks signal |
| `test_exposure_cap_blocks_entry` | total_exposure_cap gate blocks signal |
| `test_mock_clock_rejects_backward_advance` | MockClock time-travel guard |
| `test_sim_broker_fill_price_respected` | set_fill_price overrides default $1900 |
| `test_backtest_result_deterministic` | Same bars → identical results (two independent runs) |
