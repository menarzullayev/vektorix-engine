# E1 / Story 5 — Architectural Pressure Test

**Loyiha:** VektoriX · **Epic:** E1 — Broker Truth Validation · **Status:** DRAFT v1 (2026-06-20)
**Metod:** 7-agentli adversarial red-team (`wwvnzh3ko`). Mustaqil architectorlar ADR-001/002/003'ni **buzishga** harakat qildi (authoring bias'ni bartaraf qilish uchun).
**Savol:** E1 spec'lari ostida ADR-001/002/003 hali ham to'g'rimi? Yangi Aggregate / BC / Domain Service / Shared Kernel majbur bo'lib qoldimi?

---

## Red-team natijalari (7 hujum)

| # | Hujum burchagi | forcesChange | Verdikt | ADR @risk |
|---|----------------|--------------|---------|-----------|
| 1 | partial-fill ↔ reconcile race | REFINEMENT | ✅ PASS | none |
| 2 | multi-strategy exposure (RECONCILING'da) | REFINEMENT | ✅ PASS | none |
| 3 | ConnectionState ownership (shared MT5 terminal) | NO | ✅ PASS | none |
| 4 | **Order ownership (UNKNOWN + idempotency persistence)** | STRUCTURAL | ⚠️ FAIL | ADR-002 |
| 5 | Reconciliation as Process/Saga | REFINEMENT | ✅ PASS | none |
| 6 | **Event Sourcing tension (ADR-003)** | REFINEMENT | ✅ PASS (ADR-003 **mustahkamlandi**) | none |
| 7 | **cross-spec: exit/close order undefined** | STRUCTURAL | ⚠️ FAIL | ADR-001 |

---

## Architect adjudication (2 ta "FAIL"ni tekshirish)

Red-team "FAIL" deb belgilagan ikkita topilmani **strukturali break mi yoki additive gap mi** ekanini aniqlayman. Mezon: *yangi Aggregate yoki Bounded Context majbur bo'lsa* → STRUCTURAL (ADR revision, E1 FAIL). *Mavjud aggregat ichida yangi Entity/VO/spec kerak bo'lsa* → additive (ADR holds).

### #4 — Order ownership → **additive, ADR-002 SURVIVES (ADR-004 kerak)**
Red-team: OrderIntent durable persisted Entity bo'lishi kerak (UNKNOWN + pre-persist idempotency F7 crash'dan omon qoladi), va u Account ichida yashashi kerak (`Account.orderIntents[]`, Position[] yonida).

**Adjudikatsiya:** Bu **yangi aggregat yoki BC EMAS** — bu mavjud **Account aggregati ichidagi yangi Entity**. Red-team o'zi tasdiqlaydi: "homed as an owned collection inside the Account aggregate... keeps the no-cross-module-reach-in seam intact." Demak ADR-002 (modular monolith, Account = Capital module) **buzilmaydi — kengaytiriladi**. Bu #1/#2/#5 bilan bir xil sinf: Account ichida yangi element.

**Lekin haqiqiy yangi qaror bor:** ADR-003 "local = broker truth projection" deydi. Order **intent** (submit'dan oldin) — broker'da counterpart yo'q, u **lokal-authoritative**. Ya'ni hamma lokal holat "projection" emas. Bu nuance eksplitsit qaror talab qiladi → **ADR-004**.

### #7 — Exit/close order undefined → **additive spec gap, ADR-001 SURVIVES (Story 3b kerak)**
Red-team: Story 3 faqat **entry** order'larni modellaydi. Exit/close order'larning failure semantikasi **teskari**: UNKNOWN-keyin-resend = position **REVERSAL** (qarama-qarshi tomon ochiladi), duplicate emas. Plus RETIRING-under-HALT deadlock (I-004: ochiq pozitsiya bilan archive yo'q, lekin HALT'da close order ketmaydi → tiqilib qolish).

**Adjudikatsiya:** Bu **yangi BC EMAS** — exit order'lar bir xil Core context ichida. Bu **spec to'liqsizligi** (Story 3 faqat yarmini qamragan). ADR-001 (yagona core context) **buzilmaydi**. Lekin bu **jiddiy va bloklovchi gap**: reversal = to'g'ridan-to'g'ri kapital yo'qotish. → **Story 3b (Exit/Flatten Order Lifecycle)** + RETIRING-under-HALT yechimi kerak.

---

## ADR holati — bosim ostida

| ADR | Holat | Dalil |
|-----|-------|-------|
| **ADR-001** (yagona Core Context) | ✅ **VALIDATED** | Hech bir hujum yangi BC majbur qilmadi. #7 spec gap (context ichida), BC emas |
| **ADR-002** (modular monolith) | ✅ **VALIDATED + kengaytiriladi** | #4 OrderIntent'ni Account ichiga qo'shadi (seam buzilmaydi). Yangi aggregat/BC yo'q |
| **ADR-003** (state-based, ES yo'q) | ✅ **VALIDATED + MUSTAHKAMLANDI** | #6 to'g'ridan-to'g'ri hujum qildi → ES **noto'g'ri** bo'lardi: "OrderSubmitted"ni replay qilish broker execute qilganini isbotlamaydi; authoritative log allaqachon brokerda. Lokal event log = phantom-truth xatosini qayta keltiradi |

> 🟢 **Hech bir ADR rad etilmadi. Hech bir yangi Aggregate yoki Bounded Context majbur bo'lmadi.** Foundation arxitekturasi bosim ostida turdi.

---

## E1 surfaced — kod yozishdan OLDIN yopilishi shart

### A. Yangi qaror (decision)
| | Tafsilot |
|---|---------|
| **ADR-004** | OrderIntent = Account ichidagi **persisted Entity** (Capital module, `Account.orderIntents[]`). Submit'dan oldin **lokal-authoritative** (broker projection emas); fill'dan keyin broker truth. ADR-003'ni nuance bilan to'ldiradi: "local = projection" → "local = projection of broker state, EXCEPT in-flight intent which is local-authoritative until reconciled" |

### B. Yangi spec (completeness gap)
| | Tafsilot |
|---|---------|
| **Story 3b — Exit/Flatten Order Lifecycle** | Entry'ga simmetrik, lekin **teskari failure semantika**. Exit idempotency = target ticket'ga bog'langan deterministik key. UNKNOWN close → resend faqat broker history close deal'ni tekshirgandan keyin (reversal'ni oldini olish). OL-2/OL-3 exit uchun ham kengaytiriladi |
| **RETIRING-under-HALT** | I-004 deadlock yechimi: HALT/ANOMALY'da RETIRING → `RETIRING_BLOCKED` + human override; tiqilib qolgan pozitsiya broker-side SL/TP'da qoladi |

### C. Within-Account refinements (mavjud spec'larga, arzon)
| Refinement | Joy | Yangi invariant |
|------------|-----|------------------|
| **Reconciliation Session** VO — per-item progress + atomik CONSISTENT commit | Account (Capital) | **RC-7**: hech narsa CONSISTENT'gacha commit qilinmaydi; T8 re-drop barcha interim ishni tashlaydi |
| **Exposure Ledger** VO — reserved/committed budget | Account | **I-017**: ConnectionState ≠ CONNECTED bo'lsa Risk Policy snapshot olmaydi; birinchi snapshot barcha Case-A adopt'larni o'z ichiga oladi |
| **ReconciliationOutcome/Report** VO — gate result + per-case log + CONSISTENT\|ANOMALY | Account / App Layer | (RC-6 audit payload) |
| **Write-ahead SUBMIT_ATTEMPTED** marker — OL-1 kuchaytirish | Order Lifecycle | OL-1': send_order urinilganini crash'dan oldin durable yoz (F7) |
| Reconciliation = sanctioned App-Layer coordinator (stateless Risk Policy va forward-only Execution'dan farqli) | 12_ARCHITECTURE / ADR-002 addendum | (arch-test: reconciliation aggregat internals import qilmaydi) |

---

## YAKUNIY HISOBOT

### 1. Topilgan eng katta risklar
- 🔴 **Exit-order reversal** (#7): UNKNOWN close ko'r-ko'rona resend = qarama-qarshi position. Kapital yo'qotish vektori. Story 3 buni qamramagan edi.
- 🔴 **RETIRING-under-HALT deadlock** (#7): ochiq pozitsiya + HALT = chiqib bo'lmaydigan holat.
- 🟠 **OrderIntent durability** (#4/#6): submit-attempted crash'dan oldin yozilmasa → ghost yoki phantom order (F7).
- 🟠 **Mid-reconcile exposure transient** (#1/#2): atomik commit bo'lmasa → vaqtinchalik cap breach.

### 2. Foundation'da noto'g'ri qaror topildimi?
**Yo'q — strukturali xato yo'q.** Hech bir ADR rad etilmadi, hech bir yangi Aggregate/BC majbur bo'lmadi. Topilganlar — **to'liqsizliklar** (exit order, OrderIntent uyi), strukturali xatolar emas.

### 3. Qaysi ADR mustahkamlandi?
- **ADR-003** — eng kuchli. To'g'ridan-to'g'ri ES hujumi ADR-003'ni **tasdiqladi**: event sourcing bu yerda *noto'g'ri* bo'lardi (broker = authoritative log).
- **ADR-001/002** — bosim ostida turdi (yangi BC/aggregat majbur bo'lmadi).

### 4. Qaysi ADR xavf ostida?
**Hech biri rad etilmadi.** ADR-002 **kengaytiriladi** (ADR-004 additiv — OrderIntent entity), lekin **revision emas**.

### 5. E1 — PASS yoki FAIL?

> ## ⚠️ CONDITIONAL PASS
>
> **Core arxitektura (ADR-001/002/003) VALIDATED** — kod yozishdan oldin strukturali qayta ko'rish KERAK EMAS.
>
> **LEKIN E1 hali "code-ready" emas.** Kod yozishdan oldin yopilishi shart:
> 1. **ADR-004** (OrderIntent = Account-owned Entity; ADR-003 nuance)
> 2. **Story 3b** (Exit/Flatten Order Lifecycle + RETIRING-under-HALT)
> 3. Within-Account refinements (RC-7, I-017, OL-1', Reconciliation Session / Exposure Ledger / ReconciliationOutcome VO)
>
> Bularsiz kod yozish = #7 (reversal) va #4 (ghost order) risklarini implementatsiyaga olib o'tish.

**Bu eng yaxshi mumkin bo'lgan E1 natijasi:** arxitektura bosim ostida turdi, VA pressure test 2 ta real gap'ni (exit reversal, OrderIntent durability) **kod yozishdan oldin** topdi. Aynan E1'ning vazifasi.

---

## ✅ GAP CLOSURE (2026-06-20) — E1 endi FULL PASS

Topilgan gap'lar yopildi:

| Gap | Yechim | Holat |
|-----|--------|-------|
| #4 OrderIntent uyi | [ADR-004](adr/ADR-004-orderintent-account-entity.md) — OrderIntent = Account-owned Entity; ADR-003 nuance | ✅ |
| #7 Exit reversal | [E1_EXIT_ORDER_LIFECYCLE_SPEC](E1_EXIT_ORDER_LIFECYCLE_SPEC.md) (Story 3b) — teskari semantika, ticket-bound idempotency | ✅ |
| #7 RETIRING deadlock | Story 3b — RETIRING_BLOCKED + human override | ✅ |
| #1 reconcile atomicity | RC-7 + Reconciliation Session VO (Reconciliation Spec) | ✅ |
| #2 exposure transient | I-017 + Exposure Ledger (Reconciliation Spec) | ✅ |
| #6 OrderIntent durability | OL-1' write-ahead SUBMIT_ATTEMPTED (Order Lifecycle Spec) | ✅ |

> **E1 yakuniy verdikt: ✅ PASS (code-ready).** ADR-001/002/003 validated; ADR-004 additiv qo'shildi; barcha refinement mavjud aggregat/context ichida. **Kod yozishga o'tish mumkin** — lekin bu E1'ning maqsadi emas edi: E1 maqsadi arxitekturani failure-path ostida sinash edi, va u o'tdi.

---
*Manba: adversarial workflow wwvnzh3ko (7 architect, 470k token). Har verdikt E1 spec'lariga va ADR'larga manba bilan asoslangan. Kod yozilmadi.*
