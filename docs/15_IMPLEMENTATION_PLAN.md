# 15 — Implementation Plan

**Loyiha:** VektoriX · **Hujjat holati:** DRAFT v1 (2026-06-21) · **Bosqich:** PHASE 2 — Implementation Planning

> Bu hujjat **kod emas**. U Architecture Validation Suite (E1-E5) natijalarini — 7 ADR va o'nlab refinement'ni — **build order**, **architectural gates** va **task katalogi**ga aylantiradi. Maqsad: kod yozishdan oldin har refinement backlog'ga tushsin.

---

## Phase model

```
PHASE 0  Foundation              ✅ (00..13 docs, ADR-001..007)
PHASE 1  Architecture Validation ✅ (E1-E5, 35 red-team agent)
PHASE 2  Implementation Planning ⏳ (bu hujjat)
PHASE 3  Production Code          ⏳
PHASE 4  Integration & Founder Live ⏳
PHASE 5  MVP Success (R-006)      ⏳
```

> 14_EPICS = E1-E5 validation suite + [13_ROADMAP](13_ROADMAP.md) (epic'lar to'liq spec qilingan). Bu hujjat ularni implementation task'lariga bog'laydi.

---

# Track A — Infrastructure & Contracts

| Element | Qaror manbai | Holat |
|---------|--------------|-------|
| **Repo structure** | Modular monolith (ADR-002): `strategy/` · `capital/` · `shared_kernel/` · supporting: `market_data/` · `provider/` · `monitoring/` | P0 |
| **Package boundaries** | Strategy module ↔ Capital module faqat seam orqali (Risk service + Execution app layer); cross-module reach-in arch-test bilan taqiqlanadi | P0/P1 |
| **BrokerPort contract** | Port (ADR-001/004): `place_order` · `modify` · `close` · `positions` · `account` · `deals(history)` · `market_data` — idempotency key embed (OL4-2) | P1 |
| **Event catalog** | Domain Events (ADR-003): Signal·Order·Position·Risk·Connection·Lifecycle·Circuit·HumanOverride (pastda to'liq) | P0 |
| **Persistence model** | State-based (ADR-003, ES yo'q): Account (OrderIntent[]+Position[]+ExposureLedger+DrawdownHWM+CommandLedger), Strategy Instance, audit (transactional outbox, RR-1) | P0 |
| **Concurrency** | Account = single-writer (I-013/EM-3/RR-4) — mexanizm P0'da tanlanadi (lock/actor/serialized-tx) | P0 |
| **Clock/DST** | Broker time ↔ UTC (E1); daily boundary market-tz DST-aware (DL-3) | P0/P5b |

### Event catalog (audit/integration, ADR-003)
```
SignalGenerated · SignalRejected(reason)
OrderSubmitted · OrderFilled · OrderPartiallyFilled · OrderRejected · OrderUnknown · OrderRecovered
CloseSubmitted · CloseUnknown · Closed · FlattenInitiated · FlattenConfirmed   (E1 3b/E5 AL-7)
PositionOpened · PositionClosed
RiskApproved · RiskConditional · RiskRejected · RiskHalted
DailyLossCircuitOpened/Closed · DrawdownCircuitOpened/Closed/Rearmed           (E5 MT-8 — NEW)
ConnectionLost · ConnectionDegraded · ConnectionRestored · ReconciliationAnomaly
StrategyStateChanged(from→to) · RunResultSealed
KillSwitchToggled · HumanOverride(cmd, user, nonce)
```

---

# Track B — Build Order (P0 → P10)

```
P0  Environment & Contracts Discovery
     ↓
P1  BrokerPort + SimBrokerAdapter ──────────┐ (SimBroker → backtest erta)
     ↓                                       │
P2  MT5Adapter (ACL)                         │
     ↓                                       │
P3  ConnectionState (E1)                     │
     ↓                                       │
P4  Reconciliation (E1/E4) ◄─────────────────┘
     ↓
P5  OrderIntent Entity (ADR-004/007, E1/E4 exit)
     ↓
P5b Exposure Ledger + Risk State + Command Ledger (ADR-006, E3)
     ↓
P6  Strategy Lifecycle (E2) ──┐
P7  Risk Engine (E3) ─────────┤ (P6,P7 parallel; ikkalasi P5b ustida)
     ↓                         │
P8  Execution Spine (E4) ◄─────┘ (A-006: backtest/paper/live = adapter wiring)
     ↓
P9  Monitoring & Control (E5)
     ↓
P10 Integration & Founder Live (walking skeleton, R-006)
```

**Kritik yo'l:** P0→P1→P3→P4→P5→P5b→P7→P8→P10 (live'ga yetish). P6 parallel. P9 ustiga qatlanadi.

---

# Track C — Architectural Gates (har bosqich)

Har bosqich uch AC bilan yopiladi (E1 dual-AC + failure AC):

| AC turi | Savol |
|---------|-------|
| **Functional AC** | Happy-path ishlaydimi? |
| **Architectural AC** | Yangi Aggregate/BC majbur bo'lmadimi? ADR-001..007 buzilmadimi? |
| **Failure AC** | Aniq legacy failure qayta paydo bo'lmaydimi? (failure-path test) |

**Misol — P3 ConnectionState:**
```
Functional:    disconnect → reconnect → reconciled o'tishi ishlaydi
Architectural: ConnectionState Account ichida; yangi Session aggregat YO'Q (O-4)
Failure:       "broker flat" ≠ "broker jim"; phantom closure qayta paydo bo'lmaydi (I-010/I-011, AC-7)
```

---

# P0 — Environment & Contracts Discovery (spikes)

> Kod emas — **discovery/spike**. Bularsiz P1+ implementatsiya taxminga asoslanadi.

| Task | Maqsad | Bog'liq |
|------|--------|---------|
| TASK-001 | **MT5 Python API capability audit** — order_send semantics, idempotency (client-id dedup BORMI?), history_deals_get, partial fill, modify | E4 OL4-1 (residual risk) |
| TASK-002 | **BrokerPort contract draft** — Port interface (tech-free → typed); SimBroker + MT5 ikkalasi implement qiladimi tekshirish | ADR-001/004, A-006 |
| TASK-003 | **Persistence model decision** — Postgres vs SQLite; Account/OrderIntent durability + transactional outbox (RR-1) | ADR-003/004 |
| TASK-004 | **Event catalog finalization** — yuqoridagi ro'yxat to'liqligini tasdiqlash (circuit events MT-8 ham) | ADR-003, E5 |
| TASK-005 | **Telegram control channel design** — auth (sender user-id, TC-6), server-minted nonce, command ledger | E5 TC-6 |
| TASK-006 | **Repo structure + package layout** — modular monolith, cross-module arch-test | ADR-002 |
| TASK-007 | **Concurrency/single-writer mechanism** — Account single-writer (lock/actor/serialized-tx) | I-013/EM-3 |
| TASK-008 | **Clock/timezone/DST infra** — broker↔UTC, daily boundary DST-aware | E1, DL-3 |

> **P0 DoD:** har contract/decision yozilgan; SimBroker+MT5 bir xil BrokerPort'ni implement qila olishi tasdiqlangan (A-006 build-time isboti).

---

# Task katalogi (Epic → Phase → Tasks)

> Har task: ID · tavsif · bog'liq spec/ADR/invariant · DoD = Functional+Architectural+Failure AC + test. (~60 task; kengaytirilishi mumkin.)

## EPIC-01 — Broker Truth Foundation (P1-P4)

| Task | Tavsif | Spec/Invariant |
|------|--------|----------------|
| E1-T1 | BrokerPort interface | ADR-001/004 |
| E1-T2 | SimBrokerAdapter (in-memory, backtest) | A-006, E-008 fix |
| E1-T3 | MT5Adapter (ACL) + idempotency embed | OL4-2, TASK-001 |
| E1-T4 | ConnectionState state machine (5 holat) | E1 CS-1..5 |
| E1-T5 | Heartbeat + thresholds + Connected≠Reconciled gate | E1 CS-1 |
| E1-T6 | Reconciliation Session + Case A-E + completeness gate | E1 RC-1..7, I-010/I-011 |
| E1-T7 | ANOMALY → halt + alert | E1 RC-1, AC-7 |
| **Failure AC** | **Phantom closure qayta paydo bo'lmaydi** (disconnect snapshot test) | I-010/I-011 |

## EPIC-04 — Execution Spine (P5, P8)  *(OrderIntent P5'da, spine P8'da)*

| Task | Tavsif | Spec/Invariant |
|------|--------|----------------|
| E4-T1 | OrderIntent Entity + state machine (incl UNKNOWN, exit states) | ADR-004, EX4-1..11 |
| E4-T2 | Write-ahead SUBMIT_ATTEMPTED | OL-1', EX4-1 |
| E4-T3 | Idempotency key + UNKNOWN-blocks-resubmit + settling_window | OL4-1, ER4-7 |
| E4-T4 | Exit/flatten lifecycle (E1 3b, reversal guard) | EX4-10, E1 EX-1 |
| E4-T5 | DiscoveredTickets VO + FILLED_DEDUPED + selection | **ADR-007** |
| E4-T6 | Post-reconcile dedup (1 key → N) | ER4-4, ADR-007 |
| E4-T7 | Modify/Cancel lifecycle | OL4-7 |
| E4-T8 | Execution app-layer (Signal→Risk→OrderIntent→Broker) | PP-005, RD-1 |
| E4-T9 | Backtest/Paper/Live engines (adapter wiring) | **A-006** |
| **Failure AC** | **Double execution containment** (in-flight window test) + ghost fill adopt | F4, F3, ER4-4 |

## EPIC-02 — Strategy Lifecycle (P6)

| Task | Tavsif | Spec/Invariant |
|------|--------|----------------|
| E2-T1 | Strategy Instance 12-state machine | E2 L-1..13 |
| E2-T2 | Transition guards + matrix (T1-T25) | E2 transition matrix |
| E2-T3 | Promotion Gate (Gate-1/2) + Promotion Policy (separate) | PG-1..6 |
| E2-T4 | RunResult VO (sealed verdict) | DL-018, PG-1 |
| E2-T5 | Strategy attribution (strategy_instance_id) | **ADR-005** |
| E2-T6 | Restart/recovery (state-based, command idempotency) | RR-1..6 |
| E2-T7 | RETIRING_BLOCKED + per-instance flat | E2 EX-4, L-11 |
| E2-T8 | Python strategy interface (on_bar/on_tick) | DL-019 |
| **Failure AC** | **Multi-strategy wrong-close yo'q** (per-instance flat test); DL-008 majburlanadi | L-5/L-11, DL-008 |

## EPIC-03 — Risk Engine (P5b, P7)

| Task | Tavsif | Spec/Invariant |
|------|--------|----------------|
| E3-T1 | Exposure Ledger (reserve/commit/release, atomic) | EM-3, RP-7 |
| E3-T2 | Daily Loss Accumulator (DST boundary, recompute) | DL-1..7 |
| E3-T3 | Drawdown HWM (durable local-authoritative, monotone) | **ADR-006** |
| E3-T4 | Risk Policy (stateless evaluate) + Risk Parameters VO | RP-1..8 |
| E3-T5 | Risk Decision (APPROVED/CONDITIONAL/REJECTED/HALTED) | RD-1..6 |
| E3-T6 | Limit hierarchy + commit-time cap re-check + OVER_CAP | EM-7, RP-8 |
| E3-T7 | Circuit-transition events (MT-8) | E5 R1, MT-8 |
| E3-T8 | Command Ledger (nonce/sequence, Account-owned) | TC-6 |
| **Failure AC** | **Drawdown circuit restart'da reset bo'lmaydi** (durable HWM test); no risk bypass | ADR-006, RD-1 |

## EPIC-05 — Monitoring & Control (P9)

| Task | Tavsif | Spec/Invariant |
|------|--------|----------------|
| E5-T1 | Domain Event subscriber + projection (freshness-stamped, per-row) | MT-1/MT-9 |
| E5-T2 | Alert lifecycle (dedup/suppress/escalate; CRITICAL never-suppress) | AL-1..7 |
| E5-T3 | Circuit/stale/UNKNOWN visibility (/status decomposed by cause) | MT-2/MT-8 |
| E5-T4 | FlattenInitiated vs FlattenConfirmed | AL-7 |
| E5-T5 | Telegram control surface (sender user-id, server nonce, audit) | TC-1..6 |
| E5-T6 | Human Override handlers (HALT/RESUME/FLATTEN/STATUS) | HO-1..7 |
| E5-T7 | Liveness independence (Core-anchored dead-man's-switch) | MT-10 |
| E5-T8 | Audit trail co-commit (transactional outbox, audit≠alert) | MT-11, RR-1 |
| **Failure AC** | **Silent circuit yo'q** (event-less cap test); override broker truth'ni buzmaydi | MT-8, HO-1 |

---

# Definition of Done (global, har task)

```
✅ Functional AC o'tdi (happy-path test)
✅ Architectural AC o'tdi (yangi aggregate/BC YO'Q; ADR-001..007 buzilmadi — arch-test)
✅ Failure AC o'tdi (tegishli failure-path test — legacy gap qaytmaydi)
✅ Audit/observability (Domain Event co-commit, PP-007)
✅ Reconciliation-safe (broker truth, state-based recovery)
✅ Tegishli pressure-test invariantlari kod bilan tasdiqlangan
```

---

# Tooling & Tracking

| Tool | Rol |
|------|-----|
| **Notion** | Knowledge: ADR Registry, Architecture, Specs, Investigation/Research |
| **Linear** | Execution: epic/task tracking, dependencies, progress, Definition of Done |
| **GitHub Issues** | ❌ YO'Q — Linear bilan parallel tracker yurmaydi |
| **Git** | Source + checkpoints (10 ta validation checkpoint) |

> **Qaror (DL-020):** Linear = yagona execution tracker; Notion = knowledge base; GitHub Issues ishlatilmaydi.

---

# Keyingi qadam

1. Bu plan tasdiqlanadi.
2. **P0 Environment Discovery** (TASK-001..008) — spike'lar, hali kod emas.
3. P0 contracts qotirilgach → **Linear board** (5 epic + ~60 task + dependency graph) MCP orqali yaratiladi.
4. Faqat shundan keyin agent/kod xavfsiz boshlanadi (har refinement task'da).

> **Hozir agent/kod YO'Q.** Avval plan + P0 discovery. Refinement'lar (ADR-004..007, RC-7, MT-8...) endi task'larga bog'langan — yo'qolmaydi.

---
*Oxirgi yangilanish: 2026-06-21 — Implementation Plan v1; 5 epic, ~60 task, P0-P10 build order, dual+failure AC gates*
