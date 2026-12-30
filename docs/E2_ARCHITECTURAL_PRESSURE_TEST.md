# E2 / Artefact 6 — Architectural Pressure Test

**Loyiha:** VektoriX · **Epic:** E2 — Strategy Lifecycle Validation · **Status:** DRAFT v1 (2026-06-20)
**Metod:** 7-rolli adversarial red-team (`wpgdf6z55`). Mustaqil architectorlar ADR-001/002/003/004'ni va lifecycle izchilligini buzishga harakat qildi.
**Savol:** Strategy Instance lifecycle modeli bosim ostida turadimi? Yangi Aggregate / BC majbur bo'ladimi?

---

## Red-team natijalari (7 rol)

| # | Rol | forcesChange | Verdikt | Severity | findingType |
|---|-----|--------------|---------|----------|-------------|
| 1 | DDD critic | REFINEMENT | ✅ PASS | HIGH | position→strategy attribution yo'q |
| 2 | Lifecycle critic | REFINEMENT | ✅ PASS | MEDIUM | FAILED origin leak |
| 3 | Reliability engineer | REFINEMENT | ✅ PASS | **CRITICAL** | per-instance flat predicate |
| 4 | Distributed systems | REFINEMENT | ✅ PASS | HIGH | Gate-2 ConnectionState precondition yo'q |
| 5 | Trading architect | REFINEMENT | ✅ PASS | **CRITICAL** | FAILED→ARC reconcile-gate yo'q |
| 6 | Event consistency | REFINEMENT | ✅ PASS | MEDIUM | audit co-commit (ADR-003 **mustahkam**) |
| 7 | Adversarial reviewer | REFINEMENT | ✅ PASS | HIGH | RETIRING_BLOCKED orphan-state |

> 🟢 **7/7 PASS. Hech bir STRUCTURAL break. Hech bir yangi Aggregate Root yoki Bounded Context majbur bo'lmadi.** ADR-001/002/003/004 hammasi turdi.

---

## ADR holati — bosim ostida

| ADR | Holat | Dalil |
|-----|-------|-------|
| ADR-001 (yagona Core) | ✅ VALIDATED | Hech bir hujum yangi BC majbur qilmadi |
| ADR-002 (modular monolith) | ✅ VALIDATED | Strategy↔Capital seam buzilmadi — koordinatsiya snapshot + Execution App-Layer orqali mediated |
| ADR-003 (state-based, ES yo'q) | ✅ **MUSTAHKAMLANDI** | #6: lifecycle recovery event log TALAB QILMAYDI (RR-2 toza state'dan tiklaydi). Order-side break (ADR-004) bu yerda takrorlanmaydi |
| ADR-004 (OrderIntent Entity) | ✅ VALIDATED + kengaytiriladi | #1/#3: OrderIntent strategy_instance_id tag oladi (atribut, ADR-005) |

---

## Topilgan refinement'lar (kod yozishdan OLDIN yopiladi)

### 🔴 R1 (CRITICAL) — Position→Strategy attribution (#1, #3)
**Muammo:** N→1 (multi-strategy per Account). RETIRING S1 **faqat S1'ning** pozitsiyalarini yopishi kerak — co-hosted S2'nikini emas (catastrophic wrong-close). Lekin hech bir spec Position/OrderIntent'ni uni ochgan Strategy Instance'ga bog'lamaydi. T22'ning "barcha pozitsiya flat" predikati **javobsiz**.
**Yechim → ADR-005:** OrderIntent (ADR-004) + Position projection (D-2) `strategy_instance_id` tag oladi (Execution paytida o'rnatiladi). Flat-check = Account snapshot orqali filtrlangan o'qish (seam bo'ylab, reach-in emas). T22/L-5/RETIRING exit **per-instance** qayta yoziladi.
**ADR:** none buzilmaydi (atribut mavjud Entity'da).

### 🔴 R2 (CRITICAL) — FAILED→ARCHIVED reconcile-gate (#5)
**Muammo:** T25 (FAILED→ARCHIVED) "pozitsiya yo'q" predikati **ishonchsiz snapshot'da** baholansa → naked position (ARCHIVED qilingan, lekin brokerda ochiq).
**Yechim → L-10:** T25 faqat Account CONNECTED + broker-confirmed flat bo'lsa. UNKNOWN/disconnected → **default-deny**: pozitsiya OPEN deb hisoblanadi → RETIRING (T24). RR-5 (reconcile-before-lifecycle) termination fork'larga kengaytiriladi.

### 🟠 R3 (HIGH) — Gate-2 ConnectionState precondition (#4)
**Muammo:** PAPER_COMPLETE→LIVE (T14) RECONNECTING/RECONCILING Account'ga promote qilishi mumkin → strategiya stale snapshot'da LIVE (E1 I-017 buzilishi).
**Yechim:** Gate-2'ga 4-shart: `Account.ConnectionState == CONNECTED` (commit paytida). Yangi invariant: ConnectionState HALT = Account event → hosted Strategy Instance'lar HALTED'ga (cross-aggregate HALT projection).

### 🟠 R4 (HIGH) — RETIRING_BLOCKED orphan-state (#7)
**Muammo:** RETIRING_BLOCKED faqat prose "Sub-holat (E1)" eslatma — canonical ro'yxatda yo'q, matrix qatori yo'q.
**Yechim:** RETIRING_BLOCKED → first-class (12-holat YOKI RETIRING'ning durable sub-atributi) + matrix qatorlari (RETIRING→RETIRING_BLOCKED on ConnectionState≠CONNECTED; →RETIRING on reconnect; →RETIRED on human manual close). "11 holat" → "12 holat".

### 🟡 R5 (MEDIUM) — FAILED origin leak (#2)
**Muammo:** T21/T12/T18 origin-siz FAILED'ga collapse; HALTED'da origin bor, FAILED'da yo'q → audit zaif (L-8).
**Yechim:** FAILED `failed_from` atribut oladi (HALTED origin'ga simmetrik).

### 🟡 R6 (MEDIUM) — Audit co-commit (#6)
**Muammo:** state-write OK, lekin audit event emit fail bo'lsa (yoki teskari) → audit trail to'liqsiz (L-8/PP-007) — crash oynasida.
**Yechim:** transactional outbox — audit event state-write bilan **bir xil atomik local commit**da yoziladi, keyin at-least-once dispatch. RR-1 tuzatiladi. **ADR-003 mustahkamlandi** (ES emas — state recovery to'liq).

---

## YAKUNIY VERDIKT

> ## ⚠️ CONDITIONAL PASS → (gap closure'dan keyin) ✅ FULL PASS
>
> **Core arxitektura (ADR-001/002/003/004) VALIDATED** — strukturali qayta ko'rish KERAK EMAS; yangi aggregate/BC yo'q.
>
> 7/7 red-team PASS. ADR-003 yana mustahkamlandi (lifecycle recovery event log talab qilmaydi).
>
> **6 refinement kod yozishdan oldin yopiladi** (2 CRITICAL): R1 (strategy attribution → ADR-005), R2 (FAILED reconcile-gate → L-10), R3 (Gate-2 ConnectionState), R4 (RETIRING_BLOCKED first-class), R5 (FAILED origin), R6 (audit co-commit).

**E2 muvaffaqiyati:** lifecycle modeli bosim ostida turdi, VA 2 ta CRITICAL gap (multi-strategy wrong-close, naked-position-on-FAILED) **kod yozishdan oldin** topildi. Aynan E2'ning vazifasi.

---
*Manba: adversarial workflow wpgdf6z55 (7 rol, 505k token). Har verdikt E2 spec'lariga manba bilan asoslangan. Kod yozilmadi.*
