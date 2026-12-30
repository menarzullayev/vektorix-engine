# 13 — Roadmap (MVP Epics)

**Loyiha:** VektoriX · **Hujjat holati:** DRAFT — v1 (2026-06-20) · MVP = "First Strategy To Live"

> MVP'ni epic'larga bo'ladi va ularning **dependency**larini belgilaydi. Tafsil implementatsiya — [14_EPICS](14_EPICS.md) / [15_IMPLEMENTATION_PLAN](15_IMPLEMENTATION_PLAN.md). Tech-free.

---

## Epic xaritasi va dependency'lar

```
   E1 ─ Account & Provider Foundation ──┬──────────────► E3 ─ Risk Engine ──┐
        (BrokerPort, MT5Adapter,        │                 (RiskDecision)     │
         ConnectionState, Reconciliation)│                      ▲             ▼
                                         │                      │      E4 ─ Execution Spine
   E2 ─ Strategy Lifecycle ──────────────┴──── Signal ─────────┘        (Signal→Risk→Order
        (Strategy Instance, 11-state,                                    →BrokerPort→Fill)
         RunResult, lifecycle gates)                                          │
        backtest: SimBrokerAdapter + Market Data                             │ ◄── A-006 amalda isbotlanadi
                                                                             ▼
   E5 ─ Monitoring & Control ◄────────── Domain Events (E1…E4) ──────────────┘
        (Telegram, alert, Human Override /flatten /halt, Audit Trail)
```

**Kritik yo'l (live'ga yetish):** `E1 → E3 → E4`. E2 qisman parallel (strategy lifecycle + backtest). E5 ustiga qatlanadi.

---

## E1 — Account & Provider Foundation

| | |
|---|---|
| **Maqsad** | MT5 demo account ulash; BrokerPort + MT5Adapter; ConnectionState; Reconciliation |
| **Scope** | Account aggregate (Capital moduli), Position projection, BrokerPort (port), MT5Adapter + ACL (Provider context), reconciliation, ConnectionState |
| **Dependency** | — (foundation) |
| **Deliverable** | Account aggregate ishlaydi; broker = source of truth ishlaydi; "flat" ≠ "unreachable" |
| **Maps to** | Account AR (DL-015/017), ADR-001/002, **AC-7** (phantom closure yo'q), I-010/I-011 |

> Bu epic legacy'ning #1 CRITICAL xatosini (phantom closure) dizayndan boshlab yopadi.

---

## E2 — Strategy Lifecycle

| | |
|---|---|
| **Maqsad** | Strategy Instance + 11-state machine + RunResult + lifecycle gates |
| **Scope** | Strategy Instance aggregate (Strategy moduli), lifecycle state machine, RunResult VO, gate'lar (I-002/I-003/I-016), Python strategiya interfeysi (`on_bar`/`on_tick`) |
| **Dependency** | Backtest uchun: Market Data (historical) + SimBrokerAdapter (E1 BrokerPort orqali) |
| **Deliverable** | IDEA → BACKTESTING → BACKTEST_COMPLETE → PAPER → PAPER_COMPLETE → LIVE o'tishlar majburlangan |
| **Maps to** | Strategy Instance AR (DL-014), **AC-3** (paper majburiy), **AC-4** (bir xil kod), DL-008/DL-019 |

---

## E3 — Risk Engine  *(E4'dan ALOHIDA)*

| | |
|---|---|
| **Maqsad** | Risk Policy; exposure cap; capital preservation; RiskDecision |
| **Scope** | Risk Policy (Domain Service), Risk Parameters VO, exposure koordinatsiya (I-012/I-013), `evaluate(signal, account_snapshot) → RiskDecision` |
| **Dependency** | E1 (Account snapshot), Signal (E2) |
| **Deliverable** | Har Signal → RiskDecision (approved/rejected); bypass yo'q |
| **Maps to** | Risk Policy (D-3), **AC-2** (risk'siz order yo'q), PP-005, DL-006 |

---

## E4 — Execution Spine  *(E3'dan ALOHIDA)*

| | |
|---|---|
| **Maqsad** | `Signal → Risk → OrderRequest → BrokerPort → Fill` |
| **Scope** | Execution (Application Layer), OrderRequest, adapter wiring: SimBrokerAdapter / PaperBrokerAdapter / MT5Adapter (bir xil BrokerPort) |
| **Dependency** | E1 (BrokerPort + adapterlar), E3 (RiskDecision) |
| **Deliverable** | Paper + Live (demo) execution ishlaydi |
| **Maps to** | **AC-1** (idea→live to'liq), **AC-4 / A-006 amalda isbotlanadi**, **AC-9** (demo only), DL-007 |

> **🔴 Eng muhim:** A-006 (yagona model, turli adapter) shu epic'da **amalda** isbotlanadi — bir xil strategiya backtest/paper/live'da o'zgarmasdan ishlaydi.

---

## E5 — Monitoring & Control

| | |
|---|---|
| **Maqsad** | Telegram; alertlar; Human Override; Audit Trail |
| **Scope** | Monitoring & Control context: Domain Events subscriber, Telegram alert (6 tur), komandalar (/halt /resume /flatten /status), audit projection, authorization |
| **Dependency** | Domain Events (E1…E4); Human Override /flatten → E4 (pozitsiya yopish) |
| **Deliverable** | `/flatten`, `/halt`, `/resume`, `/status` ishlaydi; alertlar oqadi; audit trail to'liq |
| **Maps to** | **AC-5** (override/flatten), **AC-6** (audit trail), **AC-8** (Telegram observability), PP-006/PP-007, DL-011/DL-012 |

> Legacy'da admin gate buzilgan, "flatten-now" yo'q edi (audit #10/#12) — bu epic ularni tuzatadi.

---

## E3 va E4 nega ALOHIDA?

Legacy forensic audit'ning eng katta naqshи: **Risk, Execution, State bir-biriga yopishib ketgan edi**. VektoriX'da:

```
E3  Risk Engine        →   E4  Execution Spine
    (qaror: ha/yo'q)        (mexanizm: order yuborish)
```

Ajratish:
- Risk = sof qaror (Domain Service), Execution = mexanizm (App Layer) — ADR-002 seam
- Keyinchalik `sim / paper / mt5` adapterlarini **toza** ulash imkonini beradi (bir xil BrokerPort)
- A-006'ni mustahkamlaydi (adapter almashtirish, qaror mantiqi o'zgarmaydi)

---

## Tavsiya etilgan build order (walking skeleton)

```
1. E1   foundation — Account + BrokerPort + MT5Adapter + reconciliation
2. E2   Strategy lifecycle + backtest (SimBrokerAdapter + Market Data)
3. E3   Risk Engine (Signal + Account snapshot → RiskDecision)
4. E4   Execution Spine (paper → live demo) ◄── A-006 amalda isbotlanadi
5. E5   Monitoring & Control (events + override)
```

> **E2 ↔ E4 bog'liqlik:** lifecycle gate'lar (E2) paper/live execution (E4)ni talab qiladi — E2 state machine'ni belgilaydi, E4 mexanizmni beradi. Ular paper/live bosqichlarida birga pishadi.

---

## Ochiq (epic/implementation bosqichi)

- Backtest data source (Market Data context) — broker history / Dukascopy / CSV?
- RunResult PASS/FAIL policy aniq sonlari (min WR / max DD / min trades) — I-016

---
*Oxirgi yangilanish: 2026-06-20 — 5 epic (E1…E5), E3/E4 ajratilgan, walking-skeleton build order*
