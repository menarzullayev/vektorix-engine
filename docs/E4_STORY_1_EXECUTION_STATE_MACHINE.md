# E4 / Story 1 — Execution State Machine

**Loyiha:** VektoriX · **Epic:** E4 — Execution Spine Validation · **Status:** DRAFT v1 (2026-06-21)
**Asos:** ADR-004 (OrderIntent = Account-owned Entity, local-authoritative), ADR-005 (attribution), E1 Order/Exit Lifecycle, PP-005
**Cheklov:** Kod yo'q. Failure-path first.

> Execution State Machine = OrderIntent (ADR-004) Entity'ning holat mashinasi. Markaziy savol: *"Har failure-path'da brokerda order bilan nima bo'lganini tizim to'g'ri tushuntira oladimi?"* E1 order lifecycle'ni kiritgan; E4 uni double-execution/ghost-fill/idempotency bosimi ostida sinaydi.

---

## States

| State | Ma'no | Truth | Terminal? |
|-------|-------|-------|-----------|
| **CREATED** | OrderIntent yaratildi (Risk APPROVED/CONDITIONAL), submit qilinmagan | Local-authoritative (ADR-004) | ❌ |
| **SUBMITTING** | `send_order` chaqirildi; **SUBMIT_ATTEMPTED write-ahead** (E1 OL-1') | Local (broker hali bilmaydi) | ❌ |
| **ACKNOWLEDGED** | Broker qabul qildi (qabul tasdig'i) | Broker | ❌ |
| **WORKING** | Pending order live (limit/stop), fill kutilmoqda | Broker | ❌ |
| **PARTIALLY_FILLED** | Qisman bajarildi | Broker | ❌ |
| **FILLED** | To'liq bajarildi → Position | Broker | ✅ (→Position) |
| **CANCELLED** | Fill'dan oldin bekor qilindi | Broker | ✅ |
| **REJECTED** | Broker rad etdi | Broker | ✅ |
| **EXPIRED** | Order muddati tugadi / UNKNOWN → execute bo'lmagan | Broker | ✅ |
| **UNKNOWN** | Javob yo'q (timeout/disconnect) — natija noma'lum | ❓ (irreducible) | ❌ |
| **RECOVERED** | UNKNOWN broker truth'dan hal qilindi → actual state'ga map | Broker (idempotency lookup) | ✅ (→ actual) |

> **MVP eslatma:** entry orderlar = MARKET (IOC) → odatda CREATED→SUBMITTING→{FILLED/PARTIALLY_FILLED/REJECTED/UNKNOWN}. ACKNOWLEDGED/WORKING = pending order (server-side SL/TP) uchun.

---

## State diagram

```
   CREATED ──submit──► SUBMITTING
                          │
       ┌──────────┬───────┼────────┬──────────────┐
   [ack:accept] [ack:fill] [reject] [timeout/disconnect]
       ▼          │         ▼            ▼
  ACKNOWLEDGED    │     REJECTED      UNKNOWN ◄─── irreducible uncertainty
       │          │     (terminal)       │
   [working]      │                  [reconnect / RECONCILING:
       ▼          │                   idempotency-key lookup]
   WORKING        │                       │
    │  │          │          ┌────────┬───┴────┬─────────┬──────────┐
[fill][partial]   │      [pos/deal] [working] [reject]  [nothing]  (still UNKNOWN
    │  ▼          │          ▼         ▼         ▼         ▼         if broker down)
    │ PARTIALLY_FILLED       ▼      WORKING   REJECTED  EXPIRED         │
    │  │  │                RECOVERED ──maps──► FILLED/WORKING/...       │
    ▼  ▼  ▼                                                            │
   FILLED ──► Position (ADR-004/005)                          (HALT, no resubmit)
       │
   [cancel before fill] ──► CANCELLED
```

---

## Transition matrix (asosiy)

| From → To | Trigger | Invariant |
|-----------|---------|-----------|
| CREATED → SUBMITTING | submit (write-ahead SUBMIT_ATTEMPTED) | EX4-1 (write-ahead) |
| SUBMITTING → ACKNOWLEDGED | broker accept | — |
| SUBMITTING → FILLED/PARTIALLY_FILLED | broker fill (market) | EX4-2 |
| SUBMITTING → REJECTED | broker reject | terminal |
| SUBMITTING → **UNKNOWN** | timeout / disconnect | EX4-3 (hech qachon "failed" deb taxmin emas) |
| ACKNOWLEDGED → WORKING | pending order live | — |
| WORKING → FILLED/PARTIALLY_FILLED | fill | — |
| WORKING → CANCELLED | cancel (fill'dan oldin) | EX4-4 (cancel race) |
| PARTIALLY_FILLED → FILLED | qolgan fill | — |
| PARTIALLY_FILLED → CANCELLED | qolgan bekor | — |
| UNKNOWN → RECOVERED | RECONCILING idempotency lookup | EX4-5 |
| RECOVERED → FILLED/WORKING/REJECTED/EXPIRED | actual state aniqlandi | EX4-6 |
| UNKNOWN → UNKNOWN | broker hali unreachable | EX4-7 (resubmit YO'Q, HALT) |

**Forbidden:**
- UNKNOWN → CREATED/SUBMITTING (resubmit) — resolve bo'lmaguncha (EX4-7, double-execution himoyasi)
- Har terminal → har qanday (immutable)
- SUBMITTING → CREATED (orqaga) — SUBMIT_ATTEMPTED yozilgan

---

## Invariantlar (Execution State Machine)

| # | Invariant | Asos |
|---|-----------|------|
| EX4-1 | Submit'dan OLDIN SUBMIT_ATTEMPTED (key + timestamp) durable yoziladi | E1 OL-1', F2 |
| EX4-2 | FILLED → Position strategy_instance_id bilan (ADR-005) | ADR-004/005 |
| EX4-3 | timeout/disconnect → UNKNOWN (hech qachon "failed" emas) | anti-ghost |
| EX4-4 | Cancel fill'dan oldin emas → CANCELLED; fill bo'lib qolgan bo'lsa cancel rad (broker authoritative) | cancel race |
| EX4-5 | UNKNOWN faqat broker idempotency-key lookup orqali hal qilinadi (local'da bilib bo'lmaydi) | ADR-003 (broker=truth) |
| EX4-6 | RECOVERED actual broker state'ga map qilinadi; lokal taxmin emas | EX4-5 |
| EX4-7 | UNKNOWN order resolve bo'lmaguncha resubmit YO'Q (double-execution himoyasi) | E1 OL-2, anti-double |
| EX4-8 | Har state o'zgarishi audit event (co-commit, E2 RR-1) | PP-007 |
| **EX4-9** | OrderIntent UNKNOWN → reserved exposure **HELD** (UNKNOWN failure emas); release faqat RECOVERED→EXPIRED/REJECTED. (Released-then-fill = over-leverage'ni oldini oladi) | E4 PT R6 (#6), E3 RD-5 |
| **EX4-10** | **Exit-direction states (E1 3b) E4'da ham amal qiladi:** CLOSE_SUBMITTING / CLOSE_UNKNOWN / POSITION_STILL_OPEN / CLOSE_PARTIAL / CLOSED. Flatten va dedup-remediation EXIT'lar — reversal guard (E1 EX-1/EX-2) bilan, entry semantikasi EMAS | **E4 PT R1 CRITICAL (#7), E1 3b** |
| **EX4-11** | Duplicate (1 key → N position) → **FILLED_DEDUPED** terminal + DiscoveredTickets VO + deterministik selection (ADR-007) | E4 PT R2 (#1), ADR-007 |

> **E4 Pressure-Test refinements:** (R1 CRITICAL) E4 dastlab E1 3b exit-direction states'ni tashlagan edi → EX4-10 bilan qaytarildi (flatten/dedup = exit, reversal guard). (R2) duplicate → EX4-11/ADR-007. (R6) UNKNOWN reserve held → EX4-9.

---

## Failure semantics (xulosa)

```
"Brokerda nima bo'ldi?" savoliga javob:
  ACK keldi    → biламиз (broker truth)
  ACK yo'q     → UNKNOWN → faqat broker idempotency lookup hal qiladi
  Local replay → HECH QACHON javob emas (ADR-003: "OrderSubmitted" replay execute'ni isbotlamaydi)
```

> **Irreducible:** ACK kelmasa, lokal **hech qachon** order holatini bila olmaydi. Yagona truth = broker (idempotency key bilan). UNKNOWN — bu noaniqlikning halol modeli.

---
*Keyingi: [E4_STORY_2_ORDER_LIFECYCLE_SPEC](E4_STORY_2_ORDER_LIFECYCLE_SPEC.md).*
