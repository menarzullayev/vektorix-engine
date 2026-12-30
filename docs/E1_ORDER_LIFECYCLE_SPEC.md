# E1 / Story 3 — Order Lifecycle Specification

**Loyiha:** VektoriX · **Epic:** E1 — Broker Truth Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** PP-005 (Risk → Execution), ADR-002 (Execution = App Layer), [E1_CONNECTION_STATE_SPEC](E1_CONNECTION_STATE_SPEC.md), [E1_RECONCILIATION_SPEC](E1_RECONCILIATION_SPEC.md)
**Cheklov:** Kod yo'q — faqat order state machine, idempotency, recovery semantikasi.

> Order Lifecycle — Execution (Application Layer) jarayonining holat mashinasi. Markaziy savol: *"Order yuborildi, lekin javob kelmadi — nima bo'ladi?"* Javob: **UNKNOWN holati MAJBURIY.**

---

## Nega UNKNOWN holati KERAK (qat'iy asoslash)

Order yuborildi (`broker.send_order`), lekin javob kelmadi (timeout / disconnect). Faqat 3 mantiqiy ehtimol:

```
A) Broker order'ni OLMADI         → position YO'Q
B) Broker OLDI, EXECUTE qildi      → position BOR (lekin biz bilmaymiz)
C) Broker OLDI, REJECT qildi       → position YO'Q
```

Biz qaysi biri ekanini **bilmaymiz**. Ikki noto'g'ri taxmin halokatli:

| Noto'g'ri taxmin | Oqibat |
|------------------|--------|
| "Fail bo'ldi" deb hisoblash (B holat) | **Naked position** — brokerda real, lokalda yo'q → boshqarilmaydi (legacy ghost) |
| "Resubmit qilaman" (B holat) | **Duplicate position** — ikki marta ochiladi (legacy E-007) |
| "Success bo'ldi" deb hisoblash (A/C holat) | **Phantom position** — lokalda bor, brokerda yo'q |

→ Yagona to'g'ri javob: **UNKNOWN** holati — "natija aniqlanmaguncha hech narsa taxmin qilma, resubmit qilma." Resolution faqat **idempotency lookup** orqali (reconnect/reconciliation'da).

---

## Order state diagram

```
   Signal ──(Risk Engine, Story: E3)──► RiskDecision
                                            │
                              [APPROVED]    │   [REJECTED] ──► (order yaratilmaydi)
                                            ▼
                                      ┌──────────┐  idempotency key generatsiya
                                      │ APPROVED │  (submit'dan OLDIN, persist)
                                      └────┬─────┘
                                           │ submit
                                           ▼
                                     ┌────────────┐
                                     │ SUBMITTING │
                                     └─────┬──────┘
                  ┌──────────────┬─────────┼───────────────┬──────────────┐
              [ack:accepted] [ack:reject] [timeout]   [disconnect]   [ack:filled]
                  ▼              ▼          ▼              ▼              ▼
             ┌─────────┐   ┌─────────┐  ┌─────────────────────┐    ┌────────┐
             │ WORKING │   │REJECTED │  │      UNKNOWN         │    │ FILLED │
             └────┬────┘   └─────────┘  └──────────┬──────────┘    └────────┘
          ┌───────┼────────┐  (terminal)  [reconciliation / idempotency lookup]
      [fill]  [partial]  [reject]                  │
          ▼       ▼          ▼          ┌──────────┼──────────┬───────────┐
      ┌────────┐┌──────────┐┌─────────┐ ▼          ▼          ▼           ▼
      │ FILLED ││PARTIALLY ││REJECTED │FILLED   REJECTED   EXPIRED   (still working)
      └────────┘│ _FILLED  │└─────────┘(adopt)  (no pos)  (no pos)  → WORKING
                └────┬─────┘
              [rest fills/cancel]
                    ▼
              FILLED / CLOSED_PARTIAL
```

---

## State definitions

| State | Ma'no | Terminal? | Position? |
|-------|-------|-----------|-----------|
| **APPROVED** | Risk tasdiqladi; idempotency key yaratildi & persist qilindi; hali submit qilinmagan | ❌ | Yo'q |
| **SUBMITTING** | `send_order` chaqirildi, javob kutilmoqda | ❌ | Noma'lum |
| **WORKING** | Broker qabul qildi (accepted), hali fill bo'lmagan (pending/limit) | ❌ | Yo'q (hali) |
| **FILLED** | To'liq fill — position ochildi | ✅ | **Bor** |
| **PARTIALLY_FILLED** | Qisman fill | ❌ | Qisman bor |
| **REJECTED** | Broker rad etdi | ✅ | Yo'q |
| **UNKNOWN** | Javob kelmadi (timeout/disconnect) — natija noma'lum | ❌ (resolve kutadi) | **Noma'lum** |
| **EXPIRED** | Idempotency lookup natijasi: hech qaerda yo'q → execute bo'lmagan | ✅ | Yo'q |
| **CLOSED_PARTIAL** | Qisman fill bo'ldi, qolgani bekor qilindi | ✅ | Qisman |

---

## Idempotency — duplicate submit'ning oldini olish

**Printsip:** har order intent submit'dan **OLDIN** deterministik **idempotency key** oladi va persist qilinadi.

```
idempotency_key = deterministik, unik (mas: order_intent_id / UUID)
   → brokerga comment / magic / client_order_id sifatida yuboriladi
   → lokal'da APPROVED holatida persist qilinadi (submit'dan OLDIN)
```

| Qoida | Tafsilot |
|-------|----------|
| **Pre-persist** | Key submit'dan oldin yoziladi → crash bo'lsa ham intent ma'lum |
| **Broker'ga embed** | Key broker order'da saqlanadi → keyin topish mumkin |
| **Lookup before resubmit** | UNKNOWN'ni resolve qilishda broker'da key bo'yicha qidiriladi |
| **No blind retry** | Resubmit faqat lookup "execute bo'lmagan" desa |

---

## Asosiy holatlar — qaror qoidalari

| Holat | Qaror |
|-------|-------|
| **duplicate submit** | Idempotency key + UNKNOWN-blocks-resubmit → bir intent ikki marta ketmaydi |
| **retry** | Faqat idempotency lookup "yo'q (execute bo'lmagan)" tasdiqlasa. Aks holda retry YO'Q |
| **idempotency key** | Submit'dan oldin yaratiladi, persist qilinadi, brokerga embed qilinadi |
| **broker timeout** | SUBMITTING → **UNKNOWN** (fail deb hisoblanmaydi) |
| **broker reject** | SUBMITTING → REJECTED (terminal, position yo'q) |
| **partial fill** | SUBMITTING/WORKING → PARTIALLY_FILLED → reconciliation Case C volume'ni hal qiladi |
| **reconnect'dan keyin recovery** | RECONCILING'da (Story 1/2) barcha UNKNOWN order'lar idempotency lookup bilan resolve qilinadi |

---

## UNKNOWN resolution (reconnect / RECONCILING'da)

```
Har UNKNOWN order uchun:
  broker'da idempotency_key bo'yicha qidir:
    ├─ position topildi      → FILLED (adopt — Reconciliation Case A bilan birlashadi)
    ├─ working order topildi → WORKING (hali ochiq)
    ├─ history reject deal   → REJECTED (position yo'q)
    └─ HECH QAYERDA yo'q     → EXPIRED (execute bo'lmagan) → endi resubmit ruxsat
```

---

## Invariant'lar (Order Lifecycle)

| # | Invariant | Bog'liq |
|---|-----------|---------|
| OL-1' | Har order intent submit'dan OLDIN idempotency key oladi va persist qilinadi. **Write-ahead:** `send_order` urinilgani (`SUBMIT_ATTEMPTED` marker + timestamp) crash'dan OLDIN durable yoziladi — shunda crash'dan keyin "broker'ga yetgan bo'lishi mumkin" intent "umuman yuborilmagan"dan farqlanadi (F7) | anti-duplicate, anti-ghost (ADR-004) |
| OL-2 | UNKNOWN order resolve bo'lmaguncha **resubmit qilinmaydi** | RC-3, anti-duplicate |
| OL-3 | Timeout/disconnect → UNKNOWN (hech qachon "fail" deb hisoblanmaydi) | anti-ghost |
| OL-4 | Order faqat CONNECTED'da yuboriladi (DEGRADED'da reduce-only) | CS-2/CS-3 |
| OL-5 | Har order holat o'zgarishi Domain Event chiqaradi (`OrderSubmitted/Filled/Rejected/Unknown`) | PP-007 |
| OL-6 | FILLED order → position Capital module'da ochiladi (reconciled projection) | ADR-003, D-5 |

---

## 5 asosiy savolga javob (Order Lifecycle qismi)

| Savol | Order Lifecycle javobi |
|-------|------------------------|
| 1. Disconnect (submit paytida)? | SUBMITTING → **UNKNOWN** |
| 2. Reconnect? | RECONCILING'da UNKNOWN → idempotency lookup → FILLED/REJECTED/EXPIRED |
| 3. Brokerda bor, lokalda yo'q | UNKNOWN order aslida FILLED edi → Case A adopt |
| 4. Lokalda bor, brokerda yo'q | Reconciliation Case B (order lifecycle emas — position darajasi) |
| 5. **Order ketdi, javob yo'q** | **UNKNOWN holati** — taxmin yo'q, resubmit yo'q; idempotency lookup bilan resolve |

---
*Keyingi: [E1_FAILURE_MODE_MATRIX](E1_FAILURE_MODE_MATRIX.md) — barcha failure-path'lar bir jadvalda.*
