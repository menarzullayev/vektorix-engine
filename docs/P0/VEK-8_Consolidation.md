# VEK-8 — P0 Consolidation

**Loyiha:** VektoriX · **Phase:** P0 — Environment & Contracts Discovery · **Linear:** [VEK-8](https://linear.app/narzullayevme/issue/VEK-8) · **Status:** DRAFT v1 (2026-06-21)
**Cheklov:** Kod yo'q. Adversarial review board — sintez bandi.
**Asos:** VEK-1..VEK-7 (barcha P0 validation docs) + ADR-001..008 + E1..E5 + 09/12/15.

> VEK-8 = P0'ning **sintez bandi**. U yangi tahlil qilmaydi — VEK-1..7'ning barcha topilmalarini bitta joyga yig'adi va to'rt savolga rasmiy javob beradi: (1) qaysi ADR'lar o'zgardi/qo'shildi? (2) qaysi spetsifikatsiyalar aniqlandi? (3) yangi struktura (Aggregate/BC) majburlandi-mi? (4) qaysi savollar ochiq qoladi (live-validation backlog)? Bu hujjat freeze qilingach, P0_EXIT_REPORT readiness verdikti chiqariladi.

---

## 0. TL;DR

> 1. **0 yangi Aggregate Root, 0 yangi Core Bounded Context** — yetti validation hujjatining hammasi buni mustaqil tasdiqladi. Exit kriteriya bajarildi.
> 2. **1 yangi ADR: ADR-008** (persistence substrate) — **additive infra**, ADR-001..007'ni o'zgartirmaydi.
> 3. **ADR-001..007 = faqat CLARIFIED** (revision yo'q). 7 ADR × clarify nuqtalari quyida matritsada.
> 4. **3 ta CRITICAL hygiene/operatsion topilma** (yangi struktura emas): F5-4 Azure key rotation, F5-7/F10 Drawdown HWM backup = kapital nazorati, VEK-4 silent-circuit emission talabi.
> 5. **Yangi invariantlar (BP-1..8, PER-1..5, CS-1..9, CAP-*) hammasi mavjud ADR'lardan kelib chiqadi** — yangi domen qarori emas, durable/contract manifestatsiyasi.
> 6. **12 bandlik live-validation backlog (NLV-01..12)** izolyatsiya qilindi — hech biri kontraktni o'zgartirmaydi, faqat aniq qiymat/xulqni tasdiqlaydi (demo ulangach).

---

## 1. ADR impact matritsasi

| ADR | P0 ta'siri | Tabiati | Manba | Yangi struktura? |
|-----|-----------|---------|-------|------------------|
| **ADR-001** (single Core BC) | M&C = supporting context, projection-only; Core truth mutate qilinmaydi | ✅ VALIDATED / clarify | VEK-4 | ❌ |
| **ADR-002** (modular monolith) | Deploy unit = Core+Adapter+MT5 terminal **co-located** (lokal IPC bridge) | clarify | VEK-5 F5-2, VEK-7 | ❌ |
| **ADR-003** (state-based, ES emas) | Storage'da qotirildi: snapshot recovery, audit log ≠ event store, outbox co-commit, anti-phantom | clarify → **ADR-008** | VEK-3, VEK-4 | ❌ |
| **ADR-004** (OrderIntent durable) | Write-ahead `SUBMIT_ATTEMPTED`; single-writer + cadence; command ledger = Account-owned precedent | clarify | VEK-2 BP-4, VEK-3 PER-1, VEK-4 TC-6, VEK-6 F1 | ❌ |
| **ADR-005** (strategy attribution) | position_id linkage (conflation emas) attribution'ni mustahkamlaydi | validated | VEK-2 F-D | ❌ |
| **ADR-006** (two-class risk, HWM durable) | HWM storage = scalar, lekin **durability KRITIK**; DB backup = kapital nazorati; restart RAISE-only | clarify (operatsion) | VEK-3, VEK-5 F5-7, VEK-6 F10 | ❌ |
| **ADR-007** (duplicate-fill) | Idempotency tag = magic + short comment_tag + position_id; DiscoveredTickets = key row'iga embed; flatten write-ahead carve-out | clarify | VEK-1 F-B, VEK-2 BP-3, VEK-3 | ❌ |
| **ADR-008** (persistence substrate) | 🆕 **YANGI** — SQLite→Postgres, outbox, snapshot recovery, single-writer | **additive infra** | VEK-3 §10 | ❌ (infra, Core'ga teginmaydi) |

> **Xulosa:** 7 ADR clarified, 1 ADR additive. **Nol revision, nol yangi aggregate/BC.** ADR-008 ADR-006/007 bilan bir xil pattern: "yangi aggregate/BC EMAS".

---

## 2. Spetsifikatsiya impact matritsasi (VEK-1 refinement'lar qayerga tushdi)

| VEK-1 refinement | Tavsif | Singdirilgan joy | ADR clarify |
|------------------|--------|------------------|-------------|
| **F-A** | UNKNOWN ikki flavor (None vs TIMEOUT/CONNECTION) | VEK-2 SubmitResult + UNKNOWN_REASON taxonomy (BP-2); E4 EX4-3 | ADR-004/007 |
| **F-B** | Idempotency = magic + short comment_tag + position_id (comment yolg'iz ishonchsiz) | VEK-2 BP-3/BP-4; VEK-3 PER-1; ADR-007 OL aniqlash | ADR-007 |
| **F-C** | Settling cursor yo'q → ServerTimeWindow query (server-time) | VEK-2 reconciliation lookup (BP-3); E4 ER4-7; VEK-5 NLV-09 (offset) | E4/ADR-007 |
| **F-D** | Stable position_id linkage (order==position conflation emas) | VEK-2 BP-5; VEK-5 F5-11 (netting/hedging chidamliligi) | ADR-005/007 |
| **F-E** | order_check pre-validation → UNKNOWN surface kichrayadi | VEK-2 BP-6; VEK-5 NLV-12 | yangi imkoniyat |
| **F-F** | Filling-mode negotiation (symbol_info bitmask) | VEK-2 BP-7; VEK-5 NLV-04 | — |
| **F-G** | Partial fill (DONE_PARTIAL) handling | VEK-2 SubmitResult (PARTIALLY_FILLED); E4 | E4 tasdiq |

| E-epic refinement | P0'da qayerda qotirildi |
|-------------------|-------------------------|
| E1 (ConnectionState, Reconciliation RC-7) | VEK-2 BP-1, VEK-3 PER-5, VEK-6 cadence |
| E2 (multi-strategy flat predicate) | VEK-2 BP-5 (position_id), ADR-005 |
| E3 (exposure reserve/commit/release) | VEK-3 exposure_ledger (RP-7), VEK-6 |
| E4 (execution spine, UNKNOWN) | VEK-2 (butun kontrakt), VEK-3 PER-1 |
| E5 (control + monitoring) | VEK-4 (butun kontrakt, CS-1..9, MT-8 silent-circuit) |

---

## 3. Yangi invariantlar tekshiruvi (hammasi mavjud ADR'lardan kelib chiqadi)

| Invariant to'plami | Soni | Manba ADR | Yangi domen qarori? |
|--------------------|------|-----------|---------------------|
| **BP-1..8** (BrokerPort) | 8 | ADR-004/007 + VEK-1 F-A..G | ❌ — Port semantikasi, broker-truth manifestatsiyasi |
| **PER-1..5** (Persistence) | 5 | ADR-003/004/006/007 | ❌ — durable storage manifestatsiyasi |
| **CS-1..9** (Control surface) | 9 | ADR-001/003/004/006/007 | ❌ — supporting context kontrakti (E5 7/7 refinement) |
| **CAP-* / F1..F11** (Load) | — | ADR-003/004/006 | ❌ — capacity envelope, deployment topology |
| **BD-F1..F10** (Deploy) | 10 | ADR-002/004 | ❌ — build/deploy protokoli |

> **Tekshiruv natijasi:** ~37 yangi invariant/finding — **hech biri yangi Aggregate Root, yangi Core BC yoki yangi domen qaror talab qilmaydi.** Hammasi mavjud ADR-001..007'ning durable/contract/operatsion proyeksiyasi. Bu — "validate before code" metodologiyasining kutilgan natijasi: P0 **kontraktni qotiradi**, yangi struktura ixtiro qilmaydi.

---

## 4. CRITICAL topilmalar (struktura emas — hygiene/operatsion/emission)

| # | Topilma | Tabiati | Choralar | Bloklaydimi? |
|---|---------|---------|----------|--------------|
| **C-1** | **Silent circuit** — cap realized-close bilan kesilsa RiskHalted event yo'q → /status circuit ko'rsatmaydi (legacy #7 monitoring qatlamida) | Emission talabi (yangi struktura emas) | VEK-4 MT-8: circuit-transition event + /status decomposed-by-cause + peak freshness | P1 implementatsiya (E5 task) |
| **C-2** | **Drawdown HWM backup = kapital nazorati** — peak_equity broker'da yo'q; backup'siz restart → circuit jim qayta qurollanadi | Operatsion (ADR-006 majburlash) | VEK-3/5/6: durable monotone peak co-commit + periodic DB snapshot; restore+reconcile recovery | P1 (backup procedure) |
| **C-3** | **Azure key transcript'da exposed** → compromised | Hygiene incident (VektoriX trading creds emas) | VEK-5 F5-4: **Azure key DARHOL rotate**; `.env.example` shablon | Hygiene-blocking (MVP-blocking emas) |

> Uchchalasi ham **mavjud ADR-004/006 precedent va config/operatsion qatlam ostida** joylanadi. **Hech biri yangi ADR / aggregate / BC talab qilmaydi.**

---

## 5. Ochiq savollar katalogi (live-validation backlog — NLV-01..12)

> Markaziy manba: **VEK-5 §8** (master backlog). Demo ulangach ketma-ket bajariladi; har NLV → bitta checkpoint. **Hech biri kontraktni o'zgartirmaydi** — faqat aniq qiymat/xulqni tasdiqlaydi.

| NLV | Savol | Bog'liq kontrakt | Risk |
|-----|-------|------------------|------|
| NLV-01 | Broker aniq qaysi (Exness/XM)? | config label | 🟢 LOW |
| NLV-02 | Symbol nomi/suffix (XAUUSDm vs GOLD)? | instrument map | 🟡 MED |
| NLV-03 | Demo netting yoki hedging? | F-D (chidamli, conflation yo'q) | 🟡 MED |
| NLV-04 | Symbol qaysi filling_modes ruxsat? | BP-7 (negotiate) | 🟡 MED |
| NLV-05 | Broker comment'ni truncate qiladimi? | BP-3 (comment_tag best-effort) | 🟡 MED |
| **NLV-06** | order_send timeout'da None vs TIMEOUT vs CONNECTION? | BP-2 (UNKNOWN_REASON) | 🟠 **HIGH** |
| NLV-07 | order_send Python-side timeout uzunligi ta'siri | adapter config | 🟡 MED |
| NLV-08 | (Variant B/Wine bo'lsa) Wine IPC barqarorligi — fail None mi crash mi? | F-A flavor (deployment) | 🔴 HIGH (faqat B) |
| **NLV-09** | Broker server time offset (UTC'dan)? | BP-3 window (Clock E1) | 🟠 **HIGH** |
| **NLV-10** | `positions_get` None vs () real demo'da? | BP-1 (anti-phantom) | 🟠 **HIGH** |
| NLV-11 | Demo min lot / lot step / margin (smoke micro-lot) | smoke safety | 🟡 MED |
| NLV-12 | order_check demo'da haqiqatan pre-validate qiladimi? | BP-6 (UNKNOWN surface) | 🟡 MED |

> **Bog'liq backlog'lar:** VEK-6 LV-1..6 (load: positions_get None/(), deal volume, IPC latency, window TZ, flapping reconcile, order_send latency) va VEK-7 LV-1..4 (deploy: Wine IPC, broker comment/filling, timeout window, netting/hedging) — hammasi NLV-01..12 ga maps qilinadi. **Yagona izolyatsiya qilingan backlog: NLV-01..12.**
>
> **Ustuvor 4 (HIGH):** NLV-06 (UNKNOWN taxonomy), NLV-09 (server-time window), NLV-10 (anti-phantom), NLV-08 (faqat Wine tanlansa). Bular kontrakt **mexanikasini** tasdiqlaydi — semantikasini emas.

---

## 6. P0 exit kriteriya tekshiruvi (12 band)

| # | Exit kriteriya | Holat | Dalil |
|---|----------------|-------|-------|
| 1 | BrokerPort kontrakt muzlatildi | ✅ | VEK-2 (BP-1..8, SubmitResult/UNKNOWN taxonomy) |
| 2 | Persistence validatsiya qilindi | ✅ | VEK-3 (PER-1..5, ADR-008) |
| 3 | Control surface validatsiya qilindi | ✅ | VEK-4 (CS-1..9, MT-8 silent-circuit) |
| 4 | Environment inventory to'liq | ✅ | VEK-5 (topology, secrets, rotation, backup) |
| 5 | Load farazlari hujjatlandi | ✅ | VEK-6 (CAP envelope, F1..F11) |
| 6 | Deploy strategiyasi hujjatlandi | ✅ | VEK-7 (Track A/B/C, stop-then-start, BD-F1..10) |
| 7 | Consolidation bajarildi | ✅ | bu hujjat (VEK-8) |
| 8 | Ochiq savollar kataloglandi | ✅ | §5 (NLV-01..12) |
| 9 | Live-validation backlog izolyatsiya qilindi | ✅ | §5; VEK-5 §8 master |
| 10 | Hal qilinmagan arxitektura ziddiyati yo'q | ✅ | §1-3; nol ADR revision |
| 11 | Yangi Aggregate Root yo'q | ✅ | §3; 7 hujjat mustaqil tasdiqladi |
| 12 | Yangi Core Context yo'q | ✅ | §1 ADR-001 validated; M&C = supporting |

> **12/12 bajarildi.** P0_EXIT_REPORT readiness verdikti uchun tayyor.

---

*Manba: VEK-1..7 + ADR-001..008 + E1..E5 + 09/12/15. Kod yozilmadi.*
