# P0 Exit Report — Environment & Contracts Discovery

**Loyiha:** VektoriX · **Phase:** P0 (Environment & Contracts Discovery) · **Status:** EXIT REVIEW (2026-06-21)
**Review board:** Adversarial architecture review — implementer EMAS, kod yo'q.
**Asos:** VEK-1..VEK-8 (8 validation hujjati) + ADR-001..008 + E1..E5 + 09/12/15.

---

## 1. Executive summary

P0 — VektoriX'ning **Environment & Contracts Discovery** fazasi — sakkizta validation hujjati orqali **broker chegarasi, persistence substrate, control surface, environment/secrets, load farazlari va deploy strategiyasini** muzlatdi. Faza markaziy savoliga javob berdi: *real MT5/broker fakti arxitekturani buzmasdan kontraktga aylanadimi?* — **HA.**

Eng muhim natija: **yetti mustaqil validation hujjatining hammasi — biri ham — yangi Aggregate Root yoki yangi Core Bounded Context'ni majburlamadi.** ADR-001..007 **faqat aniqlashtirildi** (nol revision); bitta **additive infra ADR (ADR-008)** qo'shildi (persistence substrate). Bu — "validate before code" metodologiyasining maqsadli natijasi: P0 kontraktni qotirdi, struktura ixtiro qilmadi.

VEK-1 (MT5 API audit) tasdiqladi: **MT5'da native idempotency yo'q** → ADR-007'ning "double-execution residual irreducible" modeli to'g'ri, va idempotency app-side bo'lishi shart. VEK-2 buni BrokerPort kontraktiga sindirdi (SubmitResult + UNKNOWN_REASON taxonomy + position_id linkage). VEK-3..7 esa persistence, control, environment, load va deploy chegaralarini xuddi shu fakt'lar ustiga qurdi.

**Verdikt: READY WITH CONDITIONS — Readiness 90/100.** Arxitektura va kontraktlar implementatsiyaga **tayyor va muzlatilgan**. Shartlar — barchasi **qiymat-tasdiqlash**, kontrakt-o'zgartirish EMAS: (a) 12 bandlik live-validation backlog (NLV-01..12) demo MT5 ulangach bajarilishi, (b) Azure key rotatsiyasi (hygiene), (c) 3 ta CRITICAL operatsion topilma P1'da honored bo'lishi.

---

## 2. Discovery topilmalari (xulosa)

| Hujjat | Markaziy topilma | Natija |
|--------|------------------|--------|
| **VEK-1** MT5 Capability Audit | Native idempotency YO'Q; UNKNOWN ikki flavor; stable position_id; positions_get None≠() | ADR-007 tasdiq; F-A..G refinement |
| **VEK-2** BrokerPort Validation | Port kontrakt VEK-1 fakt'larini to'liq sindiradi (BP-1..8); SimBroker = same Port | Kontrakt FREEZE |
| **VEK-3** Persistence Validation | Event store KERAK EMAS; write-ahead UNKNOWN durability kritik; SQLite→Postgres | **ADR-008** (additive); PER-1..5 |
| **VEK-4** Control Surface Audit | M&C = supporting context; broker truth buzilmaydi; silent-circuit emission talabi | CS-1..9 FREEZE; MT-8 |
| **VEK-5** Environment Inventory | Co-located deploy unit; secrets/rotation; HWM backup = kapital nazorati; Azure key exposed | NLV-01..12 backlog; F5-4/F5-7 |
| **VEK-6** Load Assumptions | MVP capacity blocker YO'Q (10-20x headroom); multi-account = post-MVP scaling devori | CAP envelope FREEZE |
| **VEK-7** Deploy Strategy | Stop-then-start deploy (two-writer oynasini istisno); Windows MVP; CI offline SimBroker | BD-F1..10; Track A/B/C |
| **VEK-8** Consolidation | 0 yangi aggregate/BC; 7 ADR clarified + 1 additive; 12/12 exit kriteriya | Sintez FREEZE |

---

## 3. Arxitektura refinement'lari

**ADR clarify'lar (revision EMAS):**
- **ADR-003** — storage'da qotirildi: state-snapshot recovery, audit log ≠ event store, transactional outbox co-commit (ADR-008 orqali).
- **ADR-004** — write-ahead `SUBMIT_ATTEMPTED` (crash-mid-submit durability); single-writer + cadence model; command ledger = Account-owned precedent.
- **ADR-006** — Drawdown HWM storage = scalar, lekin **durability KRITIK**; DB backup = kapital-saqlash nazorati; restart RAISE-only.
- **ADR-007** — idempotency tag = magic + short comment_tag + position_id linkage; DiscoveredTickets VO = key row'iga embed (alohida jadval EMAS).
- **ADR-001/002/005** — validated (M&C supporting context; co-located deploy unit; position_id attribution).

**Yangi ADR:**
- **ADR-008 (additive infra)** — Persistence substrate: SQLite-MVP→Postgres, transactional outbox, state-snapshot recovery, Account single-writer. **Core'ga teginmaydi; yangi aggregate/BC EMAS** (ADR-006/007 bilan bir xil pattern).

> To'liq matritsa: [VEK-8 §1-2](VEK-8_Consolidation.md).

---

## 4. Qolgan live-validation'lar (shartlar #1)

12 bandlik backlog (NLV-01..12, master: [VEK-5 §8](VEK-5_Environment_Inventory.md)). **Hech biri kontraktni o'zgartirmaydi** — har biri aniq qiymat/xulqni tasdiqlaydi. Demo MT5 ulangach (VEK-5 topology tanlangach) ketma-ket bajariladi; har band → checkpoint.

**Ustuvor 4 (HIGH — kontrakt mexanikasi):**
| NLV | Tasdiqlaydi | Bog'liq kontrakt |
|-----|-------------|------------------|
| **NLV-06** | order_send timeout: None vs TIMEOUT vs CONNECTION | BP-2 UNKNOWN_REASON taxonomy |
| **NLV-09** | Broker server-time offset (UTC'dan) | BP-3 ServerTimeWindow (anti-stale reconcile) |
| **NLV-10** | `positions_get` None vs () real demo'da | BP-1 anti-phantom (UNREACHABLE≠FLAT) |
| **NLV-08** | (Faqat Wine tanlansa) Wine IPC fail None mi crash mi | F-A flavor deployment-darajada |

Qolgan 8 (MED/LOW): NLV-01/02/03/04/05/07/11/12 — broker/symbol identity, filling modes, comment truncation, netting/hedging, smoke-safety, order_check.

> **Muhim:** VEK-2 da'vosi — *"live-confirmation Port semantikasini o'zgartirmaydi"* — barcha 7 validation hujjatida saqlanadi. Backlog kontraktni **tasdiqlaydi**, qayta yozmaydi.

---

## 5. Residual risklar

| # | Risk | Daraja | Mitigatsiya | Bloklaydimi? |
|---|------|--------|-------------|--------------|
| RR-1 | order_send UNKNOWN xulqi real broker'da hujjatdan farq qilishi (NLV-06) | 🟠 HIGH | BP-2 taxonomy konservativ (resubmit YO'Q until reconcile); demo smoke | ❌ — kontrakt fail-safe |
| RR-2 | `positions_get` None/() farqi demo'da boshqacha (NLV-10) | 🟠 HIGH | BP-1 fail-closed (None→UNREACHABLE→HALT, hech qachon FLAT) | ❌ — anti-phantom default |
| RR-3 | Server-time offset noto'g'ri → fresh deal o'tib ketadi (NLV-09, legacy xato sinfi) | 🟠 HIGH | BP-3 broker-time window (naive UTC EMAS); Clock infra | ❌ — dizayn TZ-aware |
| RR-4 | Multi-account scaling = single-process devori (VEK-6 F3) | 🟡 MED | Post-MVP; N account → N process; domen model o'zgarmaydi | ❌ — deployment topology |
| RR-5 | Azure key compromised (transcript exposure, F5-4) | 🔴 CRITICAL (hygiene) | **DARHOL rotate**; VektoriX trading creds emas (TTS) | Hygiene-blocking |
| RR-6 | HWM backup'siz restart → circuit jim qayta qurollanadi (F5-7) | 🔴 CRITICAL (kapital) | Durable monotone peak co-commit + DB snapshot; restore+reconcile | ❌ (P1 backup procedure) |
| RR-7 | Wine IPC F-A farqini buzishi (VEK-5 F5-3) | 🟠 HIGH (faqat B) | MVP = native Windows (A/C); Wine → NLV-08 majburiy | ❌ — default riskni nolga |

> **Eng kuchli assumption — netting vs hedging (NLV-03):** agar demo hedging chiqsa, F-D position_id linkage **baribir to'g'ri ishlaydi** (u aynan conflation-free yozilgan). Kontrakt buzilmaydi; faqat MVP "order≈position" soddaligi yo'qoladi. Bu — kontrakt-chidamliligining isboti.

---

## 6. ADR o'zgarishlari (rasmiy)

| Harakat | ADR | Tabiati |
|---------|-----|---------|
| **Qo'shildi** | ADR-008 (persistence substrate) | Additive infra — Core o'zgarmaydi |
| Clarified | ADR-003, 004, 006, 007 | Storage/durability/idempotency manifestatsiyasi |
| Validated | ADR-001, 002, 005 | O'zgarishsiz tasdiq |
| **Revision** | — | **YO'Q** (nol) |
| **Yangi Aggregate Root** | — | **YO'Q** (nol) |
| **Yangi Core BC** | — | **YO'Q** (nol) |

---

## 7. Readiness score

| O'lcham | Vazn | Ball | Izoh |
|---------|------|------|------|
| Kontraktlar muzlatildimi (BrokerPort, persistence, control) | 30 | 30 | VEK-2/3/4 FREEZE; BP-1..8, PER-1..5, CS-1..9 |
| ADR koherentligi (0 revision, 1 additive) | 20 | 20 | Nol ziddiyat; ADR-008 additive |
| Yangi struktura yo'qligi (aggregate/BC) | 15 | 15 | 7 hujjat mustaqil tasdiqladi |
| Environment/deploy/load aniqligi | 15 | 14 | VEK-5/6/7 to'liq; OS variant yakuniy demo'da |
| Live confirmation holati | 15 | 7 | 12 NLV ochiq (4 HIGH) — demo ulanishi kerak |
| Operatsion hygiene (secrets, backup) | 5 | 4 | Azure key rotate kutilmoqda; backup procedure P1 |
| **JAMI** | **100** | **90** | |

> **Readiness: 90/100.** Arxitektura/kontrakt darajasi maksimal (deyarli); yagona sezilarli kamchilik — **live confirmation hali bajarilmagan** (demo MT5 ulanmaган). Bu kutilgan: P0 *kontraktni* muzlatadi, *qiymatlarni* esa demo tasdiqlaydi. Ball 100 emas, chunki 4 HIGH live-band (NLV-06/08/09/10) kontrakt **mexanikasini** real broker'da hali ko'rmadi.

---

## 8. Tavsiya

> ## ✅ READY WITH CONDITIONS
>
> VektoriX arxitekturasi va P0 kontraktlari **implementatsiyaga tayyor**. P1 (Execution Spine) boshlanishi mumkin — quyidagi shartlar bilan:

**Shartlar (P0→P1 gate):**
1. **Live-validation backlog (NLV-01..12)** demo MT5 ulangach bajarilishi — ayniqsa HIGH 4 (NLV-06/08/09/10). Har band checkpoint; hech biri kontraktni o'zgartirmaydi (faqat tasdiqlaydi). *Bu P1 kodini bloklamaydi — parallel bajariladi, lekin live smoke gate P1 "done"dan oldin yopilishi shart.*
2. **Azure key DARHOL rotate** (F5-4 hygiene incident) — VektoriX trading creds emas, lekin bir owner/host.
3. **3 CRITICAL operatsion topilma P1'da honored:** silent-circuit emission (MT-8), Drawdown HWM durable backup (F5-7), single-writer deploy protokoli (stop-then-start, BD-F1).
4. **OS variant qaroriga ko'ra** (Windows A/C tavsiya): agar Wine (B) tanlansa, NLV-08 majburiy va F-A taxonomy deployment-darajada qayta validatsiya.

**Nima uchun NOT READY emas:** nol arxitektura ziddiyati, nol yangi struktura, nol ADR revision, barcha kontraktlar muzlatilgan. Qolgan ish — *tasdiqlash*, *yangidan loyihalash emas*.

**Nima uchun to'liq READY emas:** 4 HIGH live-band real broker'da hali ko'rilmagan; ular kontrakt **mexanikasini** (UNKNOWN taxonomy, anti-phantom, server-time window) tasdiqlaydi. Demo ulanmaguncha bu residual risk ochiq (lekin barcha kontraktlar fail-safe default bilan yozilgan, shuning uchun riskni HALT/UNREACHABLE tomonga buradi).

---

## 9. P0 exit kriteriya (12/12)

✅ BrokerPort kontrakt muzlatildi · ✅ Persistence validatsiya · ✅ Control surface validatsiya · ✅ Environment inventory · ✅ Load farazlari · ✅ Deploy strategiyasi · ✅ Consolidation · ✅ Ochiq savollar kataloglandi · ✅ Live-validation backlog izolyatsiya · ✅ Hal qilinmagan arxitektura ziddiyati yo'q · ✅ Yangi Aggregate Root yo'q · ✅ Yangi Core Context yo'q.

> **12/12 bajarildi.** P0 yopildi. Keyingi: **P1 — Execution Spine** (TASK-001..008), live-validation backlog parallel.

---

*Manba: VEK-1..8 + ADR-001..008 + E1..E5 + 09/12/15. Kod yozilmadi. Review board verdikti.*
