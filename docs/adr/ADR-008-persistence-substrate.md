# ADR-008 — Persistence substrate (SQLite-MVP → Postgres; transactional outbox; state-snapshot recovery; Account single-writer)

**Status:** ✅ Accepted · **Sana:** 2026-06-21 · **Bog'liq:** ADR-003 (state-based, ES emas), ADR-004 (OrderIntent durable), ADR-006 (Drawdown HWM durable), ADR-007 (DiscoveredTickets VO), E1 RC-7 (reconcile atomik)
**Manba:** P0 / VEK-3 Persistence Architecture Validation (adversarial review board).
**Tabiati:** **Additive infra-level ADR.** ADR-001..007'ni **o'zgartirmaydi** — ADR-003 state-based modelining *storage manifestatsiyasini* qotiradi. **Yangi Aggregate Root yo'q, yangi Core Bounded Context yo'q.**

---

## Context

ADR-003 aggregatlarni **state-based** deb belgiladi (event sourcing EMAS; haqiqat brokerda, lokal event log'da emas). Lekin u **durable storage substrate**ni ochiq qoldirdi: qaysi engine, recovery qanday, audit log qayerda, Account'ga bir vaqtda kim yozadi. VEK-3 bu bo'shliqni P0'da yopadi — aks holda P1 implementatsiyasi taxminga asoslanadi.

Asosiy savol: *state-based aggregatlar + broker-authoritative truth modelini qaysi minimal, korrupsiyaga chidamli persistence substrate qo'llab-quvvatlaydi — ADR-003'ni buzmasdan?*

Cheklov konteksti (09/12/15): single founder, **1 Account**, **1 process**, scalping cadence (eval ~2s), 1–10 strategiya. MT5 = lokal IPC bridge → Core+Adapter+terminal **bitta deploy unit** (VEK-5 F5-2).

## Decision

1. **Event Store YO'Q.** Aggregat holati **hech qachon lokal event log'dan rebuild qilinmaydi**. Lokal event log = ADR-003 aynan rad etgan phantom-truth'ni qaytarish. Recovery = `read last-committed state` + `broker reconcile()` — **replay yo'q**.

2. **Snapshot = current-state per aggregate** (periodic fold checkpoint EMAS). Har commit aggregatning joriy holatini upsert qiladi, optimistic `version` bilan. Recovery: durable state'ni o'qish → broker'dan reconcile → projeksiyani yangilash. ADR-006 ikki-klass: restart'da `peak_equity` **RAISE-only** (`max(persisted_peak, current_equity)`), reset emas.

3. **Write-ahead UNKNOWN durability (PER-1, kritik).** `SUBMIT_ATTEMPTED` marker + idempotency tag (magic + short-unique comment_tag) **`order_send`'dan OLDIN** durable commit qilinadi (ADR-004 OL-1', VEK-2 BP-4). Bu — butun layer'ning eng kritik invarianti: crash-mid-submit'da ham intent durable bo'lib qoladi va reconcile lookup uni hal qiladi.

4. **Transactional outbox = audit/integration log (PER-3).** Domain Event'lar aggregat state bilan **bir tranzaksiyada** `outbox` jadvalga yoziladi (co-commit), so'ng at-least-once relay qilinadi. Bu **append-only** va **immutable**, lekin **event store EMAS**: recovery'da o'qilmaydi, truth'ga ta'sir qilmaydi, yo'qolsa trading truth yo'qolmaydi (broker + state snapshot saqlanadi). Audit ≠ alert: audit Core-durable (RR-1), alert droppable downstream.

5. **Account single-writer (PER-4).** Bir Account'ga bir vaqtda faqat bitta yozuvchi. MVP = **single-process serialized transaction** (actor/queue + DB tx). Scale = Postgres advisory lock / Account lease. Bu deploy protokoliga bog'lanadi (VEK-7: **stop-then-start**, rolling EMAS — two-writer oynasini istisno qilish uchun).

6. **Stack: SQLite (WAL, `synchronous=FULL`) MVP → Postgres (interface-compatible migration path).** Redis **KERAK EMAS** (defer). Repository interface engine-agnostik bo'ladi → migratsiya kontraktni buzmaydi. SQLite vs Postgres yakuniy tanlovi single-writer concurrency mexanizmiga bog'liq (TASK-007), lekin outbox + durable monotone peak ikkalasi ham SQLite'da ishlaydi.

7. **Reconcile atomik (PER-5, E1 RC-7).** Bir reconcile session = bitta all-or-nothing tx; qisman natija discard. Qaytarib bo'lmas broker side-effect (dedup-flatten, ADR-007) har doim write-ahead (RC-7'dan tashqari carve-out).

## Consequences

**Ijobiy:**
- ADR-003 storage darajasida **qotiriladi** — P1 implementatsiyasi (TASK-003/007) taxminsiz boshlanadi.
- Beshta durable invariant (PER-1..5) mavjud ADR'lardan kelib chiqadi; yangi domen qarori emas.
- MVP stack minimal va operatsion jihatdan oddiy (bitta fayl DB, bitta process).
- Drawdown HWM durability (ADR-006) + DB backup = **kapital-saqlash nazorati** sifatida rasmiylashadi (VEK-5 F5-7): backup'siz restart → peak yo'qoladi → circuit jim qayta qurollanadi (legacy #7).

**Salbiy / cheklov:**
- Single-process single-writer = **multi-account scaling devori** (VEK-6 F3): N account → N process (deployment topology, post-MVP). Domen model o'zgarmaydi.
- SQLite → Postgres migratsiyasi P1+ da rejalashtirilishi kerak (interface-compatible, lekin nol bo'lmagan ish).
- Outbox relay at-least-once → consumer idempotent bo'lishi shart (alert dedup).

**ADR-001..007'ga ta'sir:** Faqat **clarify** — ADR-003 (storage manifestatsiyasi), ADR-004 (write-ahead durability), ADR-006 (HWM scalar + backup), ADR-007 (DiscoveredTickets VO = key row'iga embed, alohida jadval EMAS). Hech biri revision qilinmaydi.

> ⚠️ **Review board flag:** Agar kelajakda persistence analizi alohida `AuditStore`/`EventLog` **aggregat** yoki **yangi BC** talab qilsa — bu **CRITICAL FINDING** sifatida eskalatsiya qilinadi, jim kiritilmaydi. VEK-3'da bunday talab **topilmadi** — outbox = aggregat'ga embed infra jadval, aggregat emas.

## Alternatives

- **Event sourcing (RAD).** Aggregat = fold(event_log). ADR-003'ni teskari oqimda buzadi (lokal log = truth), recovery'ni murakkablashtiradi (snapshot+version+replay), va broker-authoritative model bilan ziddiyatda (broker'da equity time-series yo'q → fold ishlamaydi). UNKNOWN resolution event replay bilan emas, broker key-lookup bilan hal bo'ladi.
- **Postgres MVP'dan boshlab (RAD-for-now).** To'g'ri, lekin single-account single-process MVP uchun ortiqcha operatsion yuk; SQLite WAL yetarli. Postgres = scale-time, interface saqlanadi.
- **Redis/Kafka outbox relay (defer).** Single-process'da in-process relay yetarli; tashqi broker MVP murakkabligini oshiradi.
- **Audit log'ni Telegram chegarasidan keyin (RAD).** Dropped alert = dropped audit bo'lardi (VEK-4 MT-11). Audit Core-durable, alert'dan upstream.
