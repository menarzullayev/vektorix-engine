# E4 / Story 5 — Execution Truth Model

**Loyiha:** VektoriX · **Epic:** E4 — Execution Spine Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** ADR-003 (broker=truth, local=projection), ADR-004 (OrderIntent local-authoritative until reconciled), D-5
**Cheklov:** Kod yo'q.

> E4'ning kontseptual yuragi: **execution truth qayerda yashaydi?** Bu butun Execution Spine'ning asosi.

---

## Truth xaritasi

| Nima | Truth qayerda | Lokal roli | Asos |
|------|---------------|------------|------|
| **Order truth** (order mavjudmi, qabul qilindimi) | **Broker** (orders + deal history) | OrderIntent = INTENT (lokal-authoritative submit'gacha/reconcile'gacha) | ADR-004 |
| **Fill truth** (fill bo'ldimi, qaysi narxda) | **Broker** (deal/execution record) | Lokal = projection | ADR-003, D-5 |
| **Position truth** | **Broker** (positions) | Position = reconciled projection (D-2) | ADR-003, D-2 |
| **Local truth** | OrderIntent state + reserved exposure | **Faqat intent uchun lokal-authoritative** (broker hali bilmaydi) | ADR-004 |
| **Broker truth** | Orders, deals, positions, account | **Authoritative** — hamma narsa uchun yakuniy | D-5 |

```
INTENT (lokal-authoritative)  ──submit──►  REALITY (broker-authoritative)
  OrderIntent.CREATED/SUBMITTING            ACK/fill/deal/position
  "biz nima qilmoqchimiz/urindik"           "brokerda nima haqiqatan bo'ldi"
              │                                       │
              └──────── idempotency key (ko'prik) ────┘
                        reconcile = intent'ni reality bilan birlashtirish
```

> **Asosiy printsip:** Lokal **INTENT** uchun authoritative ("biz urinib ko'rdik"); **broker REALITY** uchun authoritative ("nima bo'ldi"). Idempotency key — ikkalasini bog'lovchi ko'prik. Reconcile — intent'ni reality'ga map qilish.

---

## UNKNOWN qachon yuz beradi?

```
UNKNOWN = intent submit qilindi, lekin reality NOMA'LUM
   sabab: ACK kelmadi (timeout / disconnect / crash submit paytida)
```

| UNKNOWN sababi | |
|----------------|--|
| Submit timeout | send_order javob bermadi |
| Disconnect mid-submit | transport uzildi |
| Crash mid-submit | jarayon o'ldi (SUBMIT_ATTEMPTED yozilgan) |

**UNKNOWN — irreducible:** non-idempotent broker bilan, ACK kelmasa, lokal **hech qachon** order holatini mustaqil bila olmaydi. Bu noaniqlikning **halol modeli** — yashirmaslik, balki eksplitsit state qilish.

**UNKNOWN'dan yagona chiqish = broker truth (idempotency key lookup).** Local replay EMAS (ADR-003: "OrderSubmitted" replay execute'ni isbotlamaydi).

---

## Qachon reconcile MAJBURIY?

| Trigger | Sabab |
|---------|-------|
| Har **UNKNOWN**'dan keyin | Intent reality bilan moslanishi shart |
| Har **disconnect → reconnect** (ConnectionState RECONCILING) | Disconnect paytida reality o'zgargan bo'lishi mumkin |
| **Startup** (E1) | Lokal projection eskirgan |
| **Periodic** (CONNECTED'da background) | Drift erta aniqlanadi |
| ConnectionState ≠ CONNECTED → CONNECTED o'tishidan oldin | Trading reconciled bo'lgandan keyin (E1 CS-1) |

> Reconcile = intent va reality o'rtasidagi har qanday divergensiyani broker truth bo'yicha hal qilish. **Trading faqat CONNECTED + reconciled holatda** (E1 I-017).

---

## Truth darajalari (xulosa diagrammasi)

```
┌─────────────────────────────────────────────────────────┐
│ BROKER TRUTH (authoritative)                             │
│   orders · deals(fills) · positions · account            │
│        ▲ reconcile (key lookup)        │ projection      │
│        │                               ▼                 │
│ LOCAL PROJECTION (reconciled)                            │
│   Position[] · filled OrderIntent · committed exposure   │
├─────────────────────────────────────────────────────────┤
│ LOCAL-AUTHORITATIVE INTENT (ADR-004)                     │
│   OrderIntent CREATED/SUBMITTING · reserved exposure     │
│   "biz nima qilmoqchimiz" — broker hali bilmaydi         │
│        │ submit → UNKNOWN agar ACK yo'q                  │
└─────────────────────────────────────────────────────────┘
```

---

## Invariantlar (Execution Truth)

| # | Invariant | Asos |
|---|-----------|------|
| ET4-1 | Order/Fill/Position truth = Broker (authoritative) | ADR-003, D-5 |
| ET4-2 | OrderIntent = lokal-authoritative faqat INTENT uchun (submit'gacha/reconcile'gacha) | ADR-004 |
| ET4-3 | UNKNOWN = ACK yo'q → reality noma'lum; faqat broker key-lookup hal qiladi | EX4-5 |
| ET4-4 | Local replay HECH QACHON execution truth bermaydi (ES yo'q) | ADR-003 |
| ET4-5 | Reconcile majburiy: UNKNOWN/reconnect/startup'dan keyin; trading faqat reconciled'da | E1 I-017 |
| ET4-6 | Idempotency key = intent↔reality ko'prigi (attribution, ADR-005) | OL4-2 |

---
*Keyingi: [E4_EXECUTION_PRESSURE_TEST](E4_EXECUTION_PRESSURE_TEST.md) — 7-rol red-team.*
