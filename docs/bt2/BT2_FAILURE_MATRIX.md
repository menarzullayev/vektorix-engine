# BT-2 Failure Matrix

## Circuit Coverage

### Warmup Guard (ICT readiness)

| Scenario | Tested | Result |
|---|---|---|
| Only H1 bars present (M1/M5/M15 missing) | ✅ `test_adapter_returns_none_before_warmup` | always None |
| Empty bars dict | ✅ `test_adapter_accepts_empty_bars_dict` | always None |
| M30 bars only | ✅ `test_m30_bars_silently_skipped` | skipped, no crash |
| Full 7-TF bars, 100 H1 driver bars | ✅ `test_ict_replay_completes` | passes warmup after ~76 H4 |

ICT warmup thresholds (from `ICTScalper._is_warm`):

| TF | Min bars needed |
|---|---|
| M1 | 20 |
| M5 | 50 |
| M15 | 50 |
| H1 | 20 |
| H4 | 20 (slowest: needs ~76 H1 driver bars to accumulate 20 H4 bars) |

### Signal Selection & Suppression

| Scenario | Tested | Result |
|---|---|---|
| No ICT signals emitted | ✅ unit + integration | returns None |
| Multiple concurrent signals | covered by ICT internals | best-tier selected |
| Signal below min_tier (BRONZE when min=SILVER) | ✅ min_tier_rank filter | filtered → None |
| Same-side consecutive (S4) | ✅ `test_adapter_suppresses_consecutive_same_side` | suppressed |
| Opposite side after BUY → SELL allowed | covered by S4 gate logic | emitted |

### Determinism

| Scenario | Tested | Result |
|---|---|---|
| Same bars, two runs → same result | ✅ `test_ict_replay_deterministic` | identical |
| `_slice_to` boundary at exact bar time | ✅ `test_slice_to_includes_exact_cutoff` | inclusive |
| No future bars in store | ✅ `test_slice_to_excludes_future` | correct |

### Risk Engine

| Scenario | Tested | Result |
|---|---|---|
| Risk gate active (rejects counted) | ✅ `test_ict_replay_risk_gate_active` | risk_rejects ≥ 0 |
| Risk gate not bypassed | ✅ AC-A3 assertion | signals_emitted tracked |
| Drawdown circuit (ADR-006) | ⚠️ see BT1-02 | equity not updated → circuit never fires |

### MockClock / F1 Regression

| Scenario | Tested | Result |
|---|---|---|
| deal.time falls in ServerTimeWindow | ✅ `reconcile_anomalies == 0` (AC-A2) | 0 anomalies |
| F1 regression guard in ICT replay | ✅ `test_ict_replay_completes` | confirmed |

---

## Failure Modes NOT Exercisable in BT-2

| Failure Mode | Reason Not Tested | Where |
|---|---|---|
| SL tap / TP hit | S2: SL/TP not wired | BT-3 |
| Intra-bar reversal | S3: bar-close eval only | BT-3 |
| Real MT5 fill slippage | S1: entry=bar.close | BT-3 / D3 |
| ICTScalper config tuning for live | S4 only — no tuning loop | BT-3 |
| Position sizing from contract_size | BT1-01 not yet fixed | before Founder Pilot |
| Drawdown circuit fires under load | BT1-02 not yet fixed | before Founder Pilot |
| Multi-instrument concurrent strategies | single instrument scope | future |
| Overnight gap bars | synthetic data is clean | D3 with real data |

---

## Injection Points Used

| Injection | Value in BT-2 | Purpose |
|---|---|---|
| `config` param | `default_ict_config()` or caller-supplied | ICT parameters |
| `lot_size` param | `Quantity("0.01")` default | position sizing |
| `min_tier` param | `SignalTier.SILVER` default | quality gate |
| `ict_bars` dict | synthetic or real history | replay data |

---

## BT-1 Findings Status (BT-2 perspective)

| Finding | Status |
|---|---|
| F1: MockClock injection | ✅ Fixed in BT-1; AC-A2 confirms no regression in ICT replay |
| F2: contract_size missing | ⚠️ BT1-01 open — P&L formula incomplete |
| F3: no caller contract doc | ⚠️ Partially addressed by BT2_DESIGN.md |
| F4: drawdown circuit unexercised | ⚠️ BT1-02 open — equity never updated under replay load |
