# E1 / Story 3b — Exit / Flatten Order Lifecycle

**Loyiha:** VektoriX · **Epic:** E1 — Broker Truth Validation · **Status:** DRAFT v1 (2026-06-20)
**Manba:** E1 Pressure Test #7 — entry-only Story 3 jiddiy gap qoldirgan edi. **Exit order'lar TESKARI failure semantikaga ega.**
**Bog'liq:** [E1_ORDER_LIFECYCLE_SPEC](E1_ORDER_LIFECYCLE_SPEC.md) (entry), PP-006/DL-011 (Human Override / flatten), I-004 (RETIRING)

> ⚠️ **Eng muhim farq:** entry order UNKNOWN → resend = *duplicate* (yomon, lekin yangi exposure). Exit order UNKNOWN → resend = **REVERSAL** (qarama-qarshi tomon ochiladi — falokat). Shuning uchun exit'ning o'z idempotency va recovery qoidalari kerak.

---

## Nega exit ALOHIDA spec

```
ENTRY order resend xatosi:   EXIT order resend xatosi:
  duplicate LONG               close LONG yuborildi (UNKNOWN)
  (2× exposure)                aslida yopilgan edi
                               resend → yangi SHORT ochiladi
                               = POSITION REVERSAL (teskari tomon!)
```

Entry'da "ikkilanish xavfsizroq tomon" (resubmit qilmaslik). Exit'da ham **resubmit qilmaslik** — lekin sabab boshqacha: reversal kapitalni teskari yo'nalishda riskga qo'yadi.

---

## Exit order state machine

```
   (Human Override /flatten  YOKI  adaptive exit  YOKI  RETIRING)
                    │
                    ▼
            ┌───────────────┐  exit idempotency key = f(target_ticket)
            │ CLOSE_APPROVED │  (deterministik, ticket'ga bog'langan)
            └───────┬────────┘
                    │ submit (close)
                    ▼
            ┌────────────────┐
            │ CLOSE_SUBMITTING│
            └───┬────────┬────┘
       [ack:closed]  [timeout/disconnect]
            ▼            ▼
       ┌────────┐  ┌──────────────┐
       │ CLOSED │  │ CLOSE_UNKNOWN│  ◄── resend QILMA (reversal xavfi)
       └────────┘  └──────┬───────┘
        (terminal)        │ [reconnect / RECONCILING]
                          ▼
              broker history'da target_ticket close deal bormi?
              ├─ HA (yopilgan)        → CLOSED
              ├─ YO'Q, position ochiq → POSITION_STILL_OPEN
              │       └─ close faqat shu tasdiqdan KEYIN resubmit
              └─ partial close          → CLOSE_PARTIAL → qolganini qayta close
```

---

## State definitions

| State | Ma'no | Terminal? | Reversal xavfi? |
|-------|-------|-----------|------------------|
| **CLOSE_APPROVED** | Yopish qarori (override/adaptive/retiring); exit key yaratildi | ❌ | — |
| **CLOSE_SUBMITTING** | `close_position` yuborildi, javob kutilmoqda | ❌ | — |
| **CLOSED** | Tasdiqlangan yopildi (ack yoki history) | ✅ | — |
| **CLOSE_UNKNOWN** | Javob kelmadi — yopildimi yoki yo'qmi noma'lum | ❌ | 🔴 **HA** — bu yerda resend = reversal |
| **POSITION_STILL_OPEN** | History tasdiqladi: yopilmagan | ❌ | resubmit ruxsat (tasdiqdan keyin) |
| **CLOSE_PARTIAL** | Qisman yopildi | ❌ | qolgan qism uchun davom |

---

## Exit idempotency — reversal'ning oldini olish

| Qoida | Tafsilot |
|-------|----------|
| **Ticket-bound key** | Exit idempotency key = target broker **ticket**'ga bog'langan deterministik qiymat (entry'dagi intent-id emas) |
| **CLOSE_UNKNOWN bloklaydi** | CLOSE_UNKNOWN resolve bo'lmaguncha **hech qanday resend yo'q** (OL-2 exit uchun) |
| **History-first resolution** | Resend faqat broker history "target_ticket hali ochiq" desa (close deal yo'q) |
| **Reversal guard** | Close order hech qachon "yangi position ochish" ga aylanmaydi — agar target ticket yo'q bo'lsa, close **bekor qilinadi**, yangi order EMAS |

---

## CLOSE_UNKNOWN resolution (RECONCILING'da)

```
Har CLOSE_UNKNOWN uchun, broker'da target_ticket bo'yicha:
  ├─ history'da close deal bor     → CLOSED (yopilgan, trade_record yoz)
  ├─ position hali ochiq (deal yo'q)→ POSITION_STILL_OPEN → close resubmit ruxsat
  ├─ qisman close deal              → CLOSE_PARTIAL → qolganini close
  └─ ticket umuman yo'q             → ANOMALY (kutilmagan) → human alert, resend YO'Q
```

> Bu Reconciliation Case B/E mashinasini **command yo'nalishida** qayta ishlatadi (Story 2).

---

## RETIRING-under-HALT deadlock yechimi (#7)

**Muammo:** I-004 — ochiq pozitsiya bilan to'g'ridan ARCHIVED yo'q (RETIRING orqali). Lekin agar Account HALTED/ANOMALY bo'lsa (ConnectionState ≠ CONNECTED), close order ketmaydi → RETIRING tiqilib qoladi.

**Yechim:**
```
RETIRING + Account HALTED  →  RETIRING_BLOCKED (yangi sub-holat)
   ├─ pozitsiyalar broker-side SL/TP'da himoyalangan (kapital xavfsiz)
   ├─ human override mumkin (brokerda qo'lda yopish — PP-006)
   └─ ConnectionState CONNECTED bo'lgach → RETIRING davom etadi (close yuboriladi)
```

| Yangi holat | Ma'no |
|-------------|-------|
| **RETIRING_BLOCKED** | RETIRING boshlandi, lekin Account HALTED — close yuborilmaydi. Pozitsiya broker-side stops'da. Human override yoki reconnect kutiladi |

> Tiqilib qolish emas — **bounded kutish**: reconnect → CONNECTED → RETIRING davom etadi. Yoki human brokerda yopadi.

---

## Invariant'lar (Exit)

| # | Invariant | Bog'liq |
|---|-----------|---------|
| EX-1 | Exit idempotency key = target ticket'ga bog'langan; CLOSE_UNKNOWN resolve bo'lmaguncha resend yo'q | #7 reversal guard |
| EX-2 | Close order hech qachon yangi position ochishga aylanmaydi (target yo'q bo'lsa → bekor) | #7 reversal guard |
| EX-3 | CLOSE_UNKNOWN faqat broker history "ochiq" tasdig'idan keyin resubmit | RC-1 (history-confirmed) |
| EX-4 | RETIRING + HALTED → RETIRING_BLOCKED (deadlock yo'q); pozitsiya broker-side stops'da | I-004, PP-006 |
| EX-5 | Har exit holat o'zgarishi Domain Event (`CloseSubmitted/Closed/CloseUnknown/RetiringBlocked`) | PP-007 |

---

## 5 asosiy savolga javob (Exit qismi)

| Savol | Exit javobi |
|-------|-------------|
| 1. Disconnect (close paytida)? | CLOSE_SUBMITTING → **CLOSE_UNKNOWN** (resend YO'Q — reversal xavfi) |
| 2. Reconnect? | RECONCILING'da history → CLOSED / POSITION_STILL_OPEN |
| 3. Brokerda bor, lokalda yo'q | (entry Case A) |
| 4. Lokalda bor, brokerda yo'q | CLOSE_UNKNOWN → history close deal → CLOSED (tasdiqlangan) |
| 5. Close ketdi, javob yo'q | **CLOSE_UNKNOWN** — reversal guard, history-first resolution |

---
*E1 Pressure Test #7 javobi. Entry (Story 3) + Exit (3b) = to'liq order semantikasi.*
