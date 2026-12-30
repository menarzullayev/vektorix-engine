# ADR-004 — OrderIntent = Account-owned persisted Entity (local-authoritative until reconciled)

**Status:** ✅ Accepted · **Sana:** 2026-06-20 · **Bog'liq:** ADR-002, ADR-003, E1 Pressure Test (#4, #6), OL-1, F4/F7
**Manba:** E1 Architectural Pressure Test — bu ADR pressure test natijasida **majburan** chiqdi (red-team #4).

---

## Context

E1 pressure test ikki narsani aniqladi:
1. **#4** — Order'ning UNKNOWN holati + submit'dan oldingi idempotency persistence (OL-1) crash'dan (F7) omon qolishi kerak. ADR-002 Order'ni Execution App-Layer'dagi **o'tkinchi (transient)** deb taqdim etgan edi — lekin reconciliation in-flight order'larni **co-equal source** sifatida ko'radi (Case E), va UNKNOWN→FILLED resolution **Position yozadi**. O'tkinchi obyekt crash'da yo'qoladi → ghost/phantom order.
2. **#6** — ADR-003 "local = broker truth projection" deydi. Lekin order **intent** (submit'dan oldin / ack'gacha) — broker'da counterpart **yo'q**. U **lokal-authoritative**: faqat biz bilamiz, broker hali bilmaydi. Demak "hamma lokal holat = projection" noto'g'ri.

## Decision

**OrderIntent = Account aggregati ichidagi durable Entity** (Capital module).

```
Account (AR)
 ├─ Position[]          (projection — broker truth, ADR-003)
 ├─ OrderIntent[]       (← YANGI: durable Entity, identity = idempotency key)
 │     state machine: APPROVED→SUBMITTING→{WORKING/FILLED/PARTIALLY_FILLED/
 │                     REJECTED/UNKNOWN/EXPIRED/CLOSED_PARTIAL}
 ├─ ConnectionState
 └─ Reconciliation
```

**Truth qoidasi (ADR-003 nuance):**
```
local = broker state'ning reconciled projection'i
        ISTISNO: in-flight OrderIntent — reconcile bo'lguncha LOKAL-AUTHORITATIVE
```
- `APPROVED` → birinchi broker ack/reconcile: OrderIntent **lokal-authoritative** (broker hali bilmaydi).
- Ack/reconcile'dan keyin: broker truth g'olib (FILLED→Position projection, ADR-003).

**Joylashuv:** OrderIntent — **yangi aggregat yoki BC EMAS**, balki Account ichidagi Entity. Reconciliation order'lar + position'larni **bir xil Account** ichida hal qiladi → cross-aggregate transaction yo'q, modular-monolith seam (ADR-002) saqlanadi.

## Consequences

- ✅ **ADR-002 kengaytirildi, REVISION EMAS** — Account endi OrderIntent[] + Position[] egadi (bir xil Capital module).
- ✅ **ADR-003 nuance + MUSTAHKAMLANDI** — intent-vs-projection farqi aniq; ES baribir rad etiladi (broker history = authoritative log).
- ✅ **F4/F7 to'g'ri recovery** — write-ahead OrderIntent + idempotency lookup → ghost/phantom yo'q.
- ✅ OL-1 kuchaytiriladi (OL-1'): `send_order` **urinilgani** crash'dan oldin durable yoziladi (`SUBMIT_ATTEMPTED` marker), shunda crash'dan keyin "broker'ga yetgan bo'lishi mumkin" intent "umuman yuborilmagan"dan farqlanadi.
- ⚠️ Account aggregati endi order persistence egadi — lekin bu uning mavjud "reconciliation" mas'uliyati doirasida.

## Alternatives

- **Order = Execution'da transient:** rad etildi — F7 crash'da yo'qoladi (ghost/phantom).
- **Order = alohida Aggregate:** rad etildi — Position projection bilan cross-aggregate transaction, seam buziladi.
- **Event Sourcing:** rad etildi (ADR-003) — broker history authoritative log; lokal "OrderSubmitted" replay execute'ni isbotlamaydi.
