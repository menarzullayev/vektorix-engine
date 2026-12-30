# E1 / Story 2 — Reconciliation Specification

**Loyiha:** VektoriX · **Epic:** E1 — Broker Truth Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** ADR-003 (broker = truth), D-5, I-010/I-011, AC-7, [E1_CONNECTION_STATE_SPEC](E1_CONNECTION_STATE_SPEC.md)
**Cheklov:** Kod yo'q — faqat algoritm, klassifikatsiya, qaror qoidalari.

> Reconciliation = Account Aggregate'ning lokal projection'ini broker truth bilan moslashtirish. **RECONCILING** holatida ishlaydi (Story 1). Asosiy qoida: **broker yutadi — LEKIN faqat snapshot ISHONCHLI (to'liq) bo'lsa.**

---

## Asosiy printsiplar

1. **Broker = source of truth** (D-5). Mismatch'da broker holati g'olib.
2. **Snapshot completeness gate** (I-011): reconciliation faqat **to'liq, ishonchli** broker snapshot'ida yopadi/o'zgartiradi. Qisman/shubhali snapshot → **hech narsa yopilmaydi**, ANOMALY → alert. *(Legacy bu gate'ni o'tkazib yuborgani uchun phantom closure bo'lgan.)*
3. **In-flight intent saqlanadi**: lokal'da bor, lekin hali brokerda ko'rinmagan (yangi yuborilgan order, UNKNOWN) — Story 3 idempotency lookup bilan hal qilinadi, ko'r-ko'rona yopilmaydi.
4. **Resolution audit'lanadi**: har reconciliation harakati Domain Event (PP-007).

---

## Reconciliation sources

| Source | Broker'dan | Lokal projection | Reconcile maqsadi |
|--------|-----------|------------------|-------------------|
| **Positions** | ochiq pozitsiyalar (ticket, symbol, volume, side, SL/TP, open price) | Account.positions[] | Eng kritik — exposure & phantom closure |
| **Orders** | pending/working orders + history deals | in-flight order intents (Story 3) | UNKNOWN order'larni hal qilish |
| **Balance** | account balance | Account.balance | Realized P&L tekshiruvi |
| **Equity** | account equity | Account.equity | Unrealized + exposure tekshiruvi |
| **Margin** | margin / margin level / free margin | Account.margin | Risk gate kirish (I-009) |

> Balance/Equity/Margin — broker'dan **to'g'ridan-to'g'ri** olinadi (scalar, kam munozarali). Positions/Orders — **mismatch klassifikatsiyasi** kerak (pastda).

---

## Reconciliation oqimi (RECONCILING holatida)

```
1. Broker'dan to'liq snapshot ol: positions + orders + deals(history) + balance/equity/margin
2. SNAPSHOT COMPLETENESS GATE:
     snapshot to'liq & ishonchli emasmi?  ──► ANOMALY → alert → CONNECTED'ga O'TMA (Story 1 T8/T7)
3. Har position/order uchun mismatch klassifikatsiya (Case A–E)
4. Har case uchun Resolution qo'lla (broker = truth, in-flight saqlanadi)
5. Balance/Equity/Margin yangila
6. Barcha mos & hal qilingan bo'lsa → outcome = CONSISTENT → CONNECTED (Story 1 T3)
     aks holda (hal qilib bo'lmaydigan anomaly) → ANOMALY → halt + human alert
```

---

## Mismatch case'lari — Detection / Classification / Resolution

### Case A — Broker'da position bor, lokalda YO'Q
| | |
|---|---|
| **Detection** | `broker_position.ticket ∉ local.positions` |
| **Classification** | Discovered position. Sabablar: (a) bizning order UNKNOWN edi va aslida fill bo'lgan; (b) restart'dan keyin lokal yo'qolgan; (c) broker-side / qo'lda ochilgan |
| **Resolution** | **ADOPT** — broker truth. Lokal projection yarat. So'ng **linkage**: idempotency key / magic / comment orqali Strategy Instance'ga bog'la. Bog'lansa → strategiyaga biriktir. Bog'lanmasa → `UNLINKED/ORPHAN` deb belgilab, **human alert** (PP-006). Auto-flatten YO'Q (kapital qarori). Risk engine uni **exposure** sifatida sanaydi (I-012) |

### Case B — Lokalda position bor, brokerda YO'Q  *(⚠️ PHANTOM CLOSURE ZONASI)*
| | |
|---|---|
| **Detection** | `local_position.ticket ∉ broker.positions` |
| **Classification** | **Faqat ishonchli snapshot'da** "broker-side closed" deb klassifikatsiya. Aks holda → noaniq |
| **Resolution** | **Ikki gate:** (1) **Snapshot completeness** — snapshot to'liq & ishonchlimi? Yo'q → **YOPMA**, defer, ANOMALY. (2) **History confirmation** — broker history'da shu ticket uchun close deal bormi? **Bor** → legitim close: lokal'ni closed deb belgila, trade_record yoz, P&L qayd et. **Yo'q** (position shunchaki "yo'qolgan", close deal yo'q) → **ANOMALY**, yopma, human alert. *(Legacy aynan shu yerda: bo'sh snapshot'ni close deb hisoblagan.)* |

### Case C — Volume mismatch (broker volume ≠ lokal)
| | |
|---|---|
| **Detection** | `broker_position.volume ≠ local_position.volume` (bir xil ticket) |
| **Classification** | Partial close / partial fill broker-side sodir bo'lgan |
| **Resolution** | **Broker yutadi** — lokal volume'ni broker'ga moslab to'g'irla. Delta uchun history deal'ni topib **partial close trade_record** yoz. P&L qayd et |

### Case D — SL/TP mismatch (broker SL/TP ≠ lokal)
| | |
|---|---|
| **Detection** | `broker_position.sl/tp ≠ local_position.sl/tp` |
| **Classification** | (a) bizning modify qo'llanmagan/qisman; (b) broker-side / qo'lda o'zgartirilgan |
| **Resolution** | **Broker yutadi** (server-side stops authoritative). Lokal SL/TP'ni broker'ga moslab yangila. Agar bu bizning kutilgan modify'ga zid bo'lsa → **alert** (modify ishonchsizligi belgisi) |

### Case E — Unknown order state (yuborildi, natija noma'lum)
| | |
|---|---|
| **Detection** | Lokal'da `order.state == UNKNOWN` (Story 3) |
| **Classification** | Idempotency key orqali broker'da qidiriladi: position / pending order / history deal |
| **Resolution** | **Idempotency lookup** (Story 3): topilsa → order FILLED, position'ni adopt (Case A bilan birlashadi). Topilmasa (hech qaerda yo'q) → order EXECUTE bo'lmagan → REJECTED/EXPIRED deb belgila, **resubmit faqat shu tasdiqdan keyin** ruxsat. *Hech qachon UNKNOWN'ni ko'r-ko'rona resubmit qilma* |

---

## Reconciliation outcome'lari

| Outcome | Ma'no | Keyingi |
|---------|-------|---------|
| **CONSISTENT** | Hamma case hal qilindi, mos | → CONNECTED (T3) |
| **ADOPTED** | Yangi position(lar) qabul qilindi | → davom, CONSISTENT bo'lsa CONNECTED |
| **CLOSED/ADJUSTED** | Position yopildi/to'g'irlandi (tasdiqlangan) | → davom |
| **ANOMALY** | Snapshot ishonchsiz YOKI tushuntirib bo'lmaydigan mismatch | → **halt + human alert**; CONNECTED'ga o'TMA |

---

## Reconciliation Session — atomicity (E1 Pressure Test #1/#5)

Bir RECONCILING oynasida bir nechta item (UNKNOWN order'lar + mismatch position'lar) bo'lishi mumkin. Bularni izchil hal qilish uchun **Reconciliation Session** — Account ichidagi tranzient VALUE OBJECT:

| Element | Ma'no |
|---------|-------|
| **Reconciliation Session** (VO, Account ichida) | Hal qilinishi kerak item'lar ro'yxati (UNKNOWN orders + mismatch positions) + har birining interim statusi (resolved/pending) + yagona terminal: CONSISTENT \| ANOMALY |
| **ReconciliationOutcome/Report** (VO) | gate natijasi + per-case resolution log (ADOPTED/CLOSED/ADJUSTED) + terminal + anomaly sababi. T3 (CONNECTED) yoki halt qaroriga input; RC-6 audit event payload'i. (RiskDecision Risk Policy uchun qanday bo'lsa, ReconciliationOutcome reconciliation uchun shunday) |

> Reconciliation = **sanctioned App-Layer coordinator** (12_ARCHITECTURE'dagi uchinchi App-Layer mas'uliyat) — stateless Risk Policy va forward-only Execution'dan farqli. U aggregat internals'iga kirmaydi (seam, ADR-002).

## Invariant'lar (Reconciliation)

| # | Invariant | Bog'liq |
|---|-----------|---------|
| RC-1 | Position **faqat** ishonchli snapshot + history close deal tasdig'i bilan yopiladi | I-010/I-011, AC-7 |
| RC-2 | Mismatch'da broker holati g'olib (broker = truth) | D-5, ADR-003 |
| RC-3 | UNKNOWN order ko'r-ko'rona resubmit qilinmaydi — avval idempotency lookup | Story 3, anti-duplicate |
| RC-4 | Bog'lanmagan discovered position auto-flatten qilinmaydi — human alert | PP-006 |
| RC-5 | Reconciliation tugamaguncha CONNECTED yo'q (trading HALTED) | CS-1/CS-3 |
| RC-6 | Har resolution Domain Event chiqaradi (audit) | PP-007 |
| **RC-7** | Hech narsa CONSISTENT'gacha Account projection'ga commit qilinmaydi. T8 re-drop barcha interim ishni **tashlaydi**; keyingi RECONCILING yangi snapshot'dan qayta ishlaydi (atomik, all-or-nothing) | Pressure Test #1, CS-1 |
| **I-017** | ConnectionState ≠ CONNECTED bo'lsa Risk Policy **snapshot olmaydi**; RECONCILING→CONNECTED'dan keyingi birinchi snapshot barcha Case-A adopt va Case-E resolution'larni o'z ichiga oladi (stale-snapshot oynasi yopiladi). Exposure tekshiruvi (I-012/I-013) per-item emas, **session oxirida** ishlaydi | Pressure Test #2, audit #6 |

---

## 5 asosiy savolga javob (Reconciliation qismi)

| Savol | Reconciliation javobi |
|-------|------------------------|
| 1. Disconnect? | (Story 1) — reconciliation reconnect'dan keyin ishlaydi |
| 2. Reconnect? | To'liq snapshot → completeness gate → Case A–E → CONSISTENT/ANOMALY |
| 3. Brokerda bor, lokalda yo'q | **Case A** — adopt + link/alert |
| 4. Lokalda bor, brokerda yo'q | **Case B** — ikki gate (completeness + history); tasdiqsiz YOPMA |
| 5. Order ketdi, javob yo'q | **Case E** — idempotency lookup; topilmasa resubmit faqat tasdiqdan keyin |

---
*Keyingi: [E1_ORDER_LIFECYCLE_SPEC](E1_ORDER_LIFECYCLE_SPEC.md) — UNKNOWN order va idempotency.*
