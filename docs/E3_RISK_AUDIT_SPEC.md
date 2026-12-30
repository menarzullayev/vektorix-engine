# E3 / Artefact 5 — Risk Audit Spec

**Loyiha:** VektoriX · **Epic:** E3 — Risk Engine Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** PP-007 (Observability by Default), DL-012, I-007, ADR-003 (events = audit, ES yo'q), E2 RR-1 (audit co-commit)
**Cheklov:** Kod yo'q.

> Har RiskDecision audit qilinadimi? **HA.** Markaziy savol: audit **replay** talab qiladimi? Javob: **YO'Q** — ADR-003 bilan mos (event = record, source of truth emas).

---

## Har RiskDecision audit qilinadi

| Audit maydoni | Ma'no | Manba |
|---------------|-------|-------|
| **Kim qaror berdi** | Risk Policy (qaysi bound Risk Parameters VO versiyasi) | Risk Policy ref + Strategy Instance |
| **Qaysi rule ishladi** | Qaysi gate/limit baholandi va natijasi | Limit ierarxiyasi (RP Artefakt 1) |
| **Qaysi exposure ishlatildi** | account_risk_snapshot: exposure (committed+reserved), daily_loss, drawdown, equity | Account Risk State snapshot |
| **Qaysi limit trigger bo'ldi** | REJECTED/HALTED sababi (aniq limit + qiymat) | Decision rationale |
| Outcome | APPROVED / CONDITIONAL / REJECTED / HALTED | RiskDecision VO |
| CONDITIONAL bo'lsa | original vs modified sizing | RD-4 |
| Vaqt + signal id + strategy_instance_id | Kontekst | E1/ADR-005 |

> Audit = "**nega bu qaror qabul qilindi?**" savoliga doim javob (PP-007). Legacy'da signal'lar (rad etilgani ham) yozilgan, lekin **risk rationale** (qaysi limit, qaysi exposure) emas — E3 uni to'liq qiladi.

---

## Audit = Domain Event (immutable record)

```
RiskApproved / RiskConditional / RiskRejected / RiskHalted
   → snapshot (exposure/daily/drawdown) + triggered limit + rationale
   → Monitoring (Telegram alert: RiskRejected, RiskHalted) + Audit Trail projection
```

| Event | Payload |
|-------|---------|
| RiskApproved | signal, sizing, exposure-after-reserve, snapshot |
| RiskConditional | signal, original+modified sizing, qaysi budjet cheklov |
| RiskRejected | signal, qaysi gate, gate qiymati vs limit |
| RiskHalted | qaysi system stop (kill/daily/drawdown/disconnect) |

---

## Audit REPLAY talab qiladimi? — YO'Q (ADR-003 mosligi)

**Hujum:** "Risk audit event-sourced bo'lishi kerakmi (event log = truth, exposure replay'dan tiklanadi)?"

**Javob: YO'Q — ADR-003 saqlanadi.**

| Dalil | Tushuntirish |
|-------|--------------|
| Exposure truth = Account state (broker reconciled) | EM-1: exposure positions'dan hisoblanadi, event log'dan emas. Replay = phantom-truth (E2 #6 bilan bir xil) |
| RiskDecision = stateless funksiya | RP-2: decision = f(snapshot). Reproduce uchun snapshot kerak (audit'da bor), event replay emas |
| Recovery | Restart'da: Account reconcile (E1) → exposure/daily/drawdown qayta hisoblanadi (broker truth'dan). Event replay shart emas |
| Audit roli | "Nega?" savoliga javob (record) — **truth manbai emas** |

> **ADR-003 yana mustahkamlanadi:** risk audit = immutable record (observability), event sourcing emas. Exposure/daily/drawdown state'dan tiklanadi, event log'dan emas.

---

## Audit co-commit (E2 RR-1 bilan)

```
RiskDecision state ta'siri (exposure reserve) + audit event
   → BIR XIL atomik local commit (transactional outbox)
   → keyin at-least-once dispatch Monitoring'ga
```
- Reserve commit OK, lekin audit emit fail → audit teshigi. Co-commit buni yopadi (RR-1).

---

## Invariant'lar (Risk Audit)

| # | Invariant | Asos |
|---|-----------|------|
| RA-1 | Har RiskDecision (4 outcome ham) audit event chiqaradi | PP-007, RD-2 |
| RA-2 | Audit: kim/qaysi rule/qaysi exposure/qaysi limit — to'liq rationale | PP-007, I-007 |
| RA-3 | Audit = immutable record; replay talab qilmaydi (ADR-003) | ADR-003 |
| RA-4 | **Two-class (ADR-006):** Exposure + daily-loss broker-RECONCILED (snapshot+deal-history'dan qayta hisoblanadi); **Drawdown HWM = durable local-authoritative** (persisted, restart'da RAISE-only, current equity'ga reset EMAS). Event log'dan emas (ADR-003) | ADR-006, EM-1, E1 |
| RA-5 | Audit event risk-state o'zgarishi bilan co-commit (transactional outbox) | E2 RR-1 |

---
*Keyingi: [E3_RISK_FAILURE_MODE_MATRIX](E3_RISK_FAILURE_MODE_MATRIX.md).*
