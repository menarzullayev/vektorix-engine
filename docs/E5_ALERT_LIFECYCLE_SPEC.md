# E5 / Story 3 — Alert Lifecycle Specification

**Loyiha:** VektoriX · **Epic:** E5 — Monitoring & Control Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** ADR-003 (Domain Events), PP-007, E5 Monitoring Truth Model (P2: uncertainty yashirilmaydi)
**Cheklov:** Kod yo'q.

> Alert = Domain Event'dan hosil qilingan push notification. Markaziy savol: *alert dedup/escalation aniqmi, va kritik alert storm/suppression'da yo'qolmaydimi?*

---

## Alert lifecycle

```
Domain Event (Core) ──► Alert generation ──► dedup ──► suppression(?) ──► dispatch (Telegram)
                                                              │
                                          escalation (acknowledged emas + kritik)
                                                              ▼
                                                      acknowledgement (Founder)
```

| Bosqich | Ma'no |
|---------|-------|
| **Generation** | Domain Event → alert (severity + payload) |
| **Deduplication** | Bir xil (type + key) alert qisqa oynada bir marta (storm himoyasi) |
| **Suppression** | Past-priority alert batch/throttle (lekin CRITICAL hech qachon suppress qilinmaydi) |
| **Escalation** | Acknowledged emas + CRITICAL → takror/eskalatsiya |
| **Acknowledgement** | Founder ko'rdi/qabul qildi (CRITICAL uchun) |

---

## Alert turlari + severity + dedup/escalation

| Alert | Severity | Dedup key | Suppress? | Escalate? |
|-------|----------|-----------|-----------|-----------|
| **PositionOpened** | INFO | ticket | dedup | ❌ |
| **PositionClosed** | INFO | ticket | dedup | ❌ |
| **RiskRejected** | INFO/WARN | signal+reason | throttle (storm) | ❌ |
| **ConnectionLost** | 🔴 CRITICAL | account | ❌ never | ✅ (ack'gacha) |
| **ConnectionRecovered** | WARN | account | dedup | ❌ |
| **FlattenExecuted** | WARN | command-id | ❌ | ❌ |
| **DailySummary** | INFO | day | — (scheduled) | ❌ |
| **UnknownExecutionState** | 🔴 CRITICAL | order-key | ❌ never | ✅ |
| **ReconciliationMismatch** | 🔴 CRITICAL | account+case | ❌ never | ✅ |
| **CircuitOpened** (daily/drawdown HALT) | 🔴 CRITICAL | account+circuit | ❌ never | ✅ |

> **Qoida:** CRITICAL alert'lar (ConnectionLost, UnknownExecutionState, ReconciliationMismatch, CircuitOpened) **hech qachon suppress qilinmaydi** va acknowledge'gacha **escalate** qilinadi. Bu P2 (uncertainty yashirilmaydi) ning amaliy qo'llanilishi.

---

## Deduplication

```
dedup_key = (alert_type, entity_key)   oynada (mas: 60s)
   bir xil key → bir marta dispatch + counter ("×3")
```
- **Faqat INFO/WARN dedup/throttle** qilinadi (storm himoyasi).
- **CRITICAL dedup qilinmaydi** (har biri muhim) — lekin escalation bilan birlashtiriladi (takror eslatma).

---

## Suppression vs CRITICAL (eng muhim qoida)

| | INFO/WARN | CRITICAL |
|---|-----------|----------|
| Storm'da throttle/batch | ✅ | ❌ **HECH QACHON** |
| Dedup | ✅ | ❌ (escalation o'rniga) |
| Telegram unavailable | queue/drop (best-effort) | **Core-enforced safety bog'liq emas** (P3) |

> ⚠️ **Alert storm CRITICAL'ni yashirmasligi kerak.** Storm INFO/WARN'da bo'lsa, CRITICAL alohida kanal/priority bilan o'tadi. Bu E5'ning eng katta xavfi (kritik alert noise'da yo'qolishi).

---

## Telegram unavailable / delayed — xavfsizlik bog'liq emas (P3)

```
Telegram down/lag → alert dispatch fail
   ├─ alert queue (best-effort, keyin yuboriladi — lekin STALE belgilanadi)
   ├─ CRITICAL safety Core-enforced (auto-halt, server-side stops) — alert'ga bog'liq EMAS
   └─ Founder /status so'rasa: connection + queue holati ko'rinadi (MT-1)
```

> Alert **yetkazib berish kafolati emas** (unreliable channel). Xavfsizlik alert delivery'ga bog'liq bo'lsa — bu dizayn xatosi. Core mustaqil himoya qiladi (P3, MT-7).

---

## Invariantlar (Alert Lifecycle)

| # | Invariant | Asos |
|---|-----------|------|
| AL-1 | Alert = Domain Event'dan hosil (push projection, truth emas) | ADR-003, MT-6 |
| AL-2 | CRITICAL alert hech qachon suppress qilinmaydi; ack'gacha escalate | P2 |
| AL-3 | INFO/WARN dedup/throttle (storm himoyasi); CRITICAL dedup emas | storm |
| AL-4 | Alert storm CRITICAL'ni yashirmaydi (alohida priority/kanal) | P2, eng katta xavf |
| AL-5 | Telegram unavailable → safety bog'liq emas (Core-enforced); alert STALE belgilanadi | P3, MT-7 |
| AL-6 | UnknownExecutionState/ReconciliationMismatch CRITICAL — har doim alert | E4, MT-2/MT-4 |
| **AL-7** | **FlattenInitiated** (command qabulida) vs **FlattenConfirmed** (faqat broker-confirmed flat = RETIRED) — "Executed" hech qachon broker tasdig'idan oldin (residual ochiq/RETIRING_BLOCKED count ko'rsatiladi). **CircuitOpened/Closed/Rearmed** = Core circuit-transition event (MT-8), per-signal RiskHalted emas | E5 PT R2 CRITICAL + R1, MT-8 |

---
*Keyingi: [E5_FAILURE_MODE_MATRIX](E5_FAILURE_MODE_MATRIX.md).*
