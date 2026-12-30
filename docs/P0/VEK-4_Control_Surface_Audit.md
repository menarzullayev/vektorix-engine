# VEK-4 — Telegram Control Surface Audit

**Loyiha:** VektoriX · **Phase:** P0 · **Linear:** [VEK-4](https://linear.app/narzullayevme/issue/VEK-4) · **Status:** DRAFT v1 (2026-06-21)
**Cheklov:** Kod yo'q. Adversarial review board.

**Asos:** [VEK-1 MT5 Capability Audit](VEK-1_MT5_CAPABILITY_AUDIT.md), [VEK-2 BrokerPort Validation](VEK-2_BrokerPort_Validation.md), E5 validation suite (Monitoring Truth Model · Human Override · Alert Lifecycle · Telegram Control Surface · Failure Matrix · 7-rol Pressure Test), [12_ARCHITECTURE](../12_ARCHITECTURE.md), [09_DOMAIN_MODEL](../09_DOMAIN_MODEL.md), ADR-001/003/004/006/007, [E1 Exit/Flatten Lifecycle](../E1_EXIT_ORDER_LIFECYCLE_SPEC.md), [15_IMPLEMENTATION_PLAN](../15_IMPLEMENTATION_PLAN.md) (EPIC-05).

> VEK-4 = E5 control + monitoring surface'ining **P0 kontrakt-muzlatishi**. VEK-2 BrokerPort yozuv chegarasini muzlatgani kabi, VEK-4 **Monitoring & Control supporting context**'ining chegarasini muzlatadi: monitoring = read projection (enforcement YO'Q), control = Core command (broker'ni bevosita mutate qilmaydi). Markaziy adversarial savol: **Telegram control surface broker truth'ni buza oladimi, yoki Founder'ni noaniqlikni yashirib noto'g'ri qarorga olib kela oladimi?** Verdikt: **YO'Q — agar quyidagi 9 kontrakt-band muzlatilsa.** Yangi Aggregate Root yo'q, yangi Core BC yo'q, yangi ADR yo'q (E5 7/7 REFINEMENT, STRUCTURAL break yo'q).

---

## Yakuniy verdikt

> **Monitoring & Control = supporting context — strukturali jihatdan sog'lom (HIGH confidence, E5 7-rol red-team tasdiqladi).** U Core truth'ni mutate qilmaydi (MT-6), override broker'ni bevosita mutate qilmaydi (HO-1), projection write-path yo'q (ADR-001/003). ADR-001..007 hammasi VALIDATED — **CRITICAL FINDING yo'q** (yangi aggregate/BC/ADR talabi chiqmadi).
>
> Lekin audit **bitta arxitektura sinfini** qayta tasdiqladi: **noaniqlikni yashirish = Founder'ni noto'g'ri qarorga olib keladi.** Eng o'tkir — **SILENT CIRCUIT** (legacy #7 bo'shlig'i monitoring qatlamida qayta tug'ilishi): circuit ochiq, lekin /status ko'rsatmaydi → Founder live deb o'ylab kapital qo'shadi. Bu **enforcement bug emas — visibility bug**, va u 3-qatlamli (config/enforcement/monitoring) failure'ning monitoring qatlami. VEK-4 buni MT-8 bilan yopadi.
>
> Quyida **9 kontrakt-band** (CS-1..CS-9) muzlatiladi, **8 broker-truth-violation imkoniyati** enumeratsiya qilinadi va har biri bloklanganini ko'rsatadi, **monitoring-vs-control chegarasi** isbotlanadi.

---

## VEK-4 savollariga javob

| # | Savol | Javob | Confidence |
|---|-------|-------|------------|
| a | Monitoring Core truth'ni o'zgartira oladimi? | **YO'Q.** Projection-only; faqat Domain Events iste'mol qiladi (Open Host / Published Events, ADR-001). Yashirin write-path yo'q (MT-6). Read model eventual, lag mumkin — lekin Core'ga yozilmaydi | 🟢 HIGH |
| b | Control komanda broker'ni bevosita mutate qiladimi? | **YO'Q.** Komanda → M&C → **Core App-Layer handler** → risk/execution/reconciliation yo'li. HALT=lokal kill-switch; FLATTEN=E1 3b exit order (broker truth'ni hurmat qiladi, CLOSE_UNKNOWN guard). Hech qachon `mt5.close`'ni to'g'ridan-to'g'ri chaqirmaydi (HO-1) | 🟢 HIGH |
| c | "Halt yo'q" ko'rsatish silent circuit'ni yashirishi mumkinmi? | **YO'Q (MT-8 bilan).** Core circuit-transition Domain Event chiqaradi (cap-crossing, per-signal RiskHalted emas); /status halt-state'ni **4 mustaqil sababga** ajratadi (kill-switch \| connection \| daily \| drawdown) | 🟢 HIGH |
| d | FLATTEN "Executed" deb noto'g'ri da'vo qila oladimi? | **YO'Q (AL-7 bilan).** FlattenInitiated (qabulda) ≠ FlattenConfirmed (faqat broker-confirmed flat = RETIRED). Residual open/RETIRING_BLOCKED count doim ko'rsatiladi | 🟢 HIGH |
| e | Telegram replay/impersonation control'ni buza oladimi? | **YO'Q (TC-6 bilan).** Admin gate **sender user-id**'ga (chat_id emas); **server-minted nonce**; durable per-Account **command ledger** (Account-owned, ADR-004 precedent) | 🟡 MEDIUM (live nonce/identity flow tasdiqlanmagan) |
| f | Monitoring o'zi o'lib, sukunatni "sog'lik" deb ko'rsata oladimi? | **YO'Q (MT-10 bilan).** Liveness Core-anchored (projection-subscriber'dan mustaqil), dead-man's-switch; freshness = **Core event time**; sequence-gap detection | 🟡 MEDIUM |
| g | Telegram down bo'lsa Founder himoyasiz qoladimi? | **Qisman — eksplitsit MVP cheklov (P3/TC-5).** Telegram = yagona control surface (DL-019). Lekin Core mustaqil himoya: auto-halt on disconnect + server-side stops. Alt control (web/CLI) = post-MVP | 🟢 HIGH (cheklov ochiq) |
| h | Alert storm CRITICAL'ni ko'mib yuborishi mumkinmi? | **YO'Q (AL-2/AL-4 bilan).** CRITICAL hech qachon suppress/dedup qilinmaydi; alohida priority/kanal; ack'gacha escalate | 🟢 HIGH |

---

## Monitoring & Control surface kontrakti (yakuniy)

```
Monitoring & Control (SUPPORTING context — ADR-001; projection-only write-path YO'Q)

  INBOUND control (Telegram → M&C → CORE App-Layer command handler):
    /status   → STATUS  (read projection — freshness-stamped, MT-1/MT-9)
    /halt     → HALT    (Account kill-switch SET — lokal, broker'ga tegmaydi)
    /resume   → RESUME  (kill-switch CLEAR — faqat CONNECTED+reconciled)
    /flatten  → FLATTEN (HALT + reconcile + bounded 2-pass exit — E1 3b)

  OUTBOUND monitoring (CORE Domain Events → M&C → projection + alert + audit):
    subscribe(Domain Events)  → Projection  (read model — eventual, lag mumkin)
                              → Alert dispatch (Telegram — unreliable, best-effort)
                              → Audit Trail   (Core-side durable — MT-11, audit≠alert)

  LIVENESS (Core-anchored, projection-subscriber'dan MUSTAQIL — MT-10):
    dead-man's-switch  → sukunatda escalate (sequence-gap detection)
```

> **Adapter-agnostik prinsip (BrokerPort kabi):** control komanda hech qachon broker-specifik chaqiruvga aylanmaydi. U Core command (`HaltAccount`, `ResumeAccount`, `FlattenAccount`, `QueryStatus`) — Core App Layer uni risk/execution/reconciliation invariantlari orqali ishlaydi. **Broker mutatsiyasi faqat Execution App Layer + BrokerPort orqali** (VEK-2), hech qachon M&C'dan to'g'ridan-to'g'ri.

---

## Komanda taksonomiyasi (Core command sifatida)

| Komanda | Tur | Core command | Broker effekti | Precondition | Idempotent? | Auth |
|---------|-----|--------------|----------------|--------------|-------------|------|
| `/status` | read | `QueryStatus` | **yo'q** (read projection) | allowlist (read) | ✅ | sender user-id allowlist |
| `/halt` | control | `HaltAccount` | **yo'q** (lokal kill-switch SET) | authorized; **har holatda** (CONNECTED shart emas) | ✅ (allaqachon halted → no-op) | allowlist + **admin gate (user-id)** |
| `/resume` | control | `ResumeAccount` | **yo'q** (lokal kill-switch CLEAR) | authorized; **CONNECTED + reconciled** (E1 I-017) | ✅ | allowlist + admin gate |
| `/flatten` | control | `FlattenAccount` | **bilvosita** (E1 3b exit order, ticket-bound, reversal-guarded) | authorized; FLATTEN avval **HALT** | ✅ (allaqachon flat → no-op; ticket-bound exit duplicate close'ni bloklaydi) | allowlist + admin gate |

> **Kafolat:** birorta ham komanda BrokerPort yozuv-metodini (`submit/modify/cancel`) M&C'dan to'g'ridan-to'g'ri chaqirmaydi. `/flatten` ham Core Execution App Layer'ga `FlattenAccount` command yuboradi — u E1 3b exit lifecycle'ni (CLOSE_APPROVED → CLOSE_SUBMITTING → {CLOSED \| CLOSE_UNKNOWN}) ishga soladi. Demak control = **command intent**, broker mutatsiya = **Core'ning ishi**.

---

## FLATTEN — eng nozik komanda (broker-truth chegarasi)

`/flatten` yagona komanda bo'lib, bilvosita broker side-effect chiqaradi. Shu sababli u adversarial diqqat markazida. Kontrakt = **HALT + reconcile + bounded 2-pass exit**, hech qachon "Executed" deb erta da'vo qilmaydi.

```
/flatten qabul qilindi
   │
   ▼
[1] HALT first        →  kill-switch SET (yangi entry to'xtaydi — in-flight window'ni yopadi)
   │
   ▼
[2] reconcile         →  ConnectionState CONNECTED bo'lsa: broker snapshot olinadi
   │                      (NOT CONNECTED → RETIRING_BLOCKED; broker-side stops himoya; reconnect'da davom)
   ▼
[3] exit (E1 3b)      →  har target ticket uchun: CLOSE_APPROVED → CLOSE_SUBMITTING
   │                      ├─ ack:closed       → CLOSED
   │                      └─ timeout/disconn  → CLOSE_UNKNOWN (resend YO'Q — reversal guard)
   ▼
[4] 2-pass (bounded)  →  E4 F7: in-flight UNKNOWN entry flatten'dan KEYIN materializatsiya bo'lishi mumkin
   │                      → keyingi RECONCILING flatten-discovered position'ni topadi → re-flatten (1 marta)
   ▼
[5] FlattenConfirmed  →  FAQAT barcha target broker-confirmed flat bo'lganda (= RETIRED)
                          residual open / RETIRING_BLOCKED / CLOSE_UNKNOWN count doim ko'rsatiladi (AL-7)
```

| Flatten-failure | Detection | M&C ko'rsatishi | Broker-truth himoyasi |
|-----------------|-----------|------------------|------------------------|
| In-flight UNKNOWN entry (E4 F7) | Reconcile flatten'dan keyin topadi | "FlattenInitiated — N residual, 2-pass kutilmoqda" | 2-pass adopt + re-flatten; phantom yo'q |
| ConnectionState ≠ CONNECTED | E1 ConnectionState | "RETIRING_BLOCKED — close bloklangan, broker-side stops faol" | Reconnect'da davom; naked exit yo'q |
| CLOSE_UNKNOWN (close ketdi, ack yo'q) | E1 3b | "CLOSE_UNKNOWN — N ticket, history kutilmoqda" | Reversal guard: history tasdig'isiz resend YO'Q (EX-1) |
| Allaqachon flat | Idempotency (HO-4) | "no-op — flat" | Duplicate close yo'q (ticket-bound, EX-1) |

> **Eng nozik adversarial nuqta (R2 — FALSE FLATTEN):** legacy-uslubda `FlattenExecuted` (WARN) **command qabulida** chiqar edi — pozitsiyalar hali ochiq. Founder "flat" deb o'ylab kuzatishni to'xtatar edi. VEK-4 buni **AL-7 bilan muzlatadi:** "Executed" terminologiyasi taqiqlangan; faqat `FlattenInitiated` (qabul) va `FlattenConfirmed` (broker-confirmed = RETIRED). Bu **P1/MT-6** (monitoring authoritative emas) ning amaliy qo'llanilishi — M&C broker tasdiqlamagan completion'ni da'vo qila olmaydi.

---

## /status dekompozitsiyasi (MT-8/MT-9 — silent circuit'ni yopish)

Legacy /status "connected, halt yo'q, UNKNOWN=0" ko'rsatar edi — bu **monolitik halt-flag** edi. Adversarial topilma: cap **realized close** bilan (signallar orasida) kesib o'tilsa, **hech qanday RiskHalted event yo'q** (per-signal baholanadi, RD-6) → circuit jim ochiladi → /status'da ko'rinmaydi. VEK-4 /status'ni **mustaqil sabablar bo'yicha dekompozitsiya qiladi.**

```
/status (freshness-stamped — MT-1)
├─ Freshness:      last-update ts (Core event time, MT-10) · ConnectionState · staleness banner
├─ HALT STATE (4 mustaqil sabab — MT-8/HO-7):
│    ├─ kill-switch:       SET/CLEAR  (manual HALT — RESUME tozalaydi)
│    ├─ ConnectionState:   CONNECTED/DEGRADED/RECONCILING/UNREACHABLE
│    ├─ daily-circuit:     OPEN/CLOSED  (cap-crossing event manbai)
│    └─ drawdown-circuit:  OPEN/CLOSED/REARMED + peak_equity freshness (ADR-006)
├─ RISK (Account-truth — ADR-006):
│    ├─ exposure:    Σ reserved (broker-RECONCILED) vs total_exposure_cap
│    ├─ daily-loss:  Σ realized P&L (broker-RECONCILED) vs daily cap
│    └─ drawdown:    peak_equity − equity (DURABLE local-authoritative) + peak freshness/staleness
├─ POSITIONS (per-row — MT-9):
│    └─ har row: {ticket, strategy_instance_id, verified-status: VERIFIED/UNVERIFIED/UNKNOWN, last-reconciled ts}
└─ IN-FLIGHT:
     └─ OrderIntent UNKNOWN count (eksplitsit, collapse YO'Q — MT-2) · CLOSE_UNKNOWN count
```

| /status garantiyasi | Invariant | Nimani bloklaydi |
|---------------------|-----------|-------------------|
| Halt-state 4 mustaqil sabab (monolitik flag emas) | MT-8, HO-7 | **Silent circuit** (legacy #7 monitoring qatlamida) |
| peak_equity freshness ko'rsatiladi | MT-8, ADR-006 | **Silent drawdown rearm** (RF13 — restart'da peak reset jim) |
| Har position-row verified-status + last-reconciled | MT-9 | **Stale-but-confident row** (DEGRADED'da SL urilgan position OPEN ko'rinishi) |
| UNKNOWN count eksplitsit, hech qachon collapse emas | MT-2 | UNKNOWN'ni "muvaffaqiyatli"ga aylantirish (E4 halolligini buzish) |
| Freshness = Core event time (projector wall-clock emas) | MT-10 | "Kimning soati?" — stale-stamp ambiguity |

> **Muhim nuance (R4 — cause-blind RESUME):** RESUME faqat **manual kill-switch**'ni tozalaydi. Agar daily/drawdown circuit hali ochiq bo'lsa, RESUME **silent no-op emas** — u "resumed, lekin daily circuit hali ochiq" deb **qolgan faol stop'larni report qiladi** (HO-7). Founder "trading tiklandi" deb noto'g'ri o'ylamaydi.

---

## Alert lifecycle kontrakti (CRITICAL never-suppressed)

```
Domain Event (Core) ──► generation ──► dedup ──► suppression(?) ──► dispatch (Telegram)
                                                       │ (INFO/WARN only)
                                       escalation (CRITICAL + ack yo'q) ──► takror
                                                       ▼
                                               acknowledgement (Founder)
```

| Alert | Severity | Suppress? | Escalate? | Dedup key |
|-------|----------|-----------|-----------|-----------|
| ConnectionLost | 🔴 CRITICAL | ❌ **never** | ✅ ack'gacha | account |
| UnknownExecutionState | 🔴 CRITICAL | ❌ **never** | ✅ | order-key |
| ReconciliationMismatch (ANOMALY) | 🔴 CRITICAL | ❌ **never** | ✅ | account+case |
| **CircuitOpened** (daily/drawdown) | 🔴 CRITICAL | ❌ **never** | ✅ | account+circuit |
| FlattenInitiated / FlattenConfirmed | WARN | ❌ | ❌ | command-id |
| PositionOpened/Closed · RiskRejected | INFO/WARN | dedup/throttle | ❌ | ticket / signal+reason |

| Qoida | Invariant | Adversarial maqsad |
|-------|-----------|---------------------|
| CRITICAL hech qachon suppress qilinmaydi; ack'gacha escalate | AL-2 | Storm CRITICAL'ni ko'mmasligi (eng katta E5 xavf) |
| Storm'da CRITICAL alohida priority/kanal | AL-4 | INFO noise CRITICAL'ni yashirmaydi |
| Audit Core-side durable (RR-1 outbox), alert'dan downstream EMAS | AL-7/MT-11 | **dropped alert ≠ dropped audit** (R7) |
| Telegram unavailable → safety bog'liq emas | AL-5/MT-7 | Xavfsizlik delivery'ga bog'lanmaydi (P3) |

> **audit ≠ alert (MT-11):** Alert droppable (best-effort, unreliable Telegram). Lekin audit **Core-side durable** (E2 RR-1 transactional outbox), alert dispatch chegarasidan **oldin** (downstream emas). Demak Telegram drop bo'lsa ham audit trail buzilmaydi — "kim /flatten qildi" savoliga doim javob bor (PP-007).

---

## ADVERSARIAL: broker-truth-violation enumeratsiyasi (har biri bloklangan)

Adversarial review board control surface orqali broker truth'ni buzishning **8 yo'lini** enumeratsiya qildi. Har biri **arxitektura darajasida** (politsiya emas) bloklanadi.

| # | Hujum vektori | Mexanizm | Nega bloklanadi | Invariant |
|---|---------------|----------|------------------|-----------|
| V1 | M&C broker'ni bevosita mutate qiladi (`mt5.close`) | Control handler BrokerPort'ni M&C'dan chaqiradi | **Imkonsiz** — handler Core App Layer'da; M&C faqat command yuboradi (no write-path) | HO-1, MT-6 |
| V2 | FLATTEN naked reversal ochadi (close→yangi short) | CLOSE_UNKNOWN'da resend | Reversal guard: history tasdig'isiz resend YO'Q; target yo'q → close bekor (yangi order EMAS) | EX-1/EX-2, HO-3 |
| V3 | RESUME stale holatda trading'ni ochadi | Kill-switch clear NOT CONNECTED'da | RESUME faqat **CONNECTED + reconciled** (E1 I-017); aks holda rad | HO-2, MF12 |
| V4 | FLATTEN duplicate close (2× exit) | At-least-once delivery + resend | Ticket-bound exit key + idempotency (allaqachon flat → no-op) | EX-1, HO-4 |
| V5 | Override UNKNOWN'ni "resolved"ga collapse qiladi | Status UNKNOWN'ni yashiradi | UNKNOWN eksplitsit, collapse taqiqlangan; override UNKNOWN'ni yashirmaydi | HO-6, MT-2 |
| V6 | In-flight entry flatten'dan keyin phantom position qoldiradi | E4 F7 race | HALT (window yopiladi) + reconcile + bounded 2-pass adopt+re-flatten | HO-3, MF13 |
| V7 | Monitoring projection Core state'ni "tuzatadi" (yozadi) | Yashirin write-back | Projection read-only; Core truth faqat broker-reconciled (ADR-003); M&C yozmaydi | MT-6, ADR-003 |
| V8 | Replay/impersonation soxta /flatten yuboradi | Forward/copy message; guruh chat 2-shaxs | Server-minted nonce + sender user-id admin gate + durable command ledger | TC-6, MF6/MF7 |

> **Xulosa:** 8/8 vektor **arxitektura darajasida** bloklanadi — M&C qatlamida broker'ga to'g'ridan-to'g'ri yo'l yo'q. Har broker side-effect Core App Layer (Execution/reconciliation) orqali o'tadi, u VEK-2 BrokerPort kontrakti va E1/E4 exit/UNKNOWN semantikasini hurmat qiladi. **Override hech qachon broker/local divergence yoki phantom/naked position keltirib chiqarmaydi** (HO-1 + E1 3b reversal guard).

---

## Monitoring-vs-Control chegarasi (isbot)

```
                MONITORING (READ)                         CONTROL (COMMAND)
   ─────────────────────────────────────    ─────────────────────────────────────
   Yo'nalish:   Core ──events──► M&C           M&C ──command──► Core App Layer
   Authority:   ❌ projection (eventual, lag)   ❌ M&C; ✅ Core handler enforces
   Truth:       Core (broker-reconciled)        Core invariants (risk/exec/reconcile)
   Enforcement: YO'Q (oyna, dvigatel emas)      Core (kill-switch/exit/reconcile)
   Broker:      hech qachon tegmaydi            faqat bilvosita (FLATTEN→E1 3b exit)
   Failure:     stale → eskirgani ko'rinadi      Telegram down → Core auto-halt+stops
```

| Tasdiq | Dalil |
|--------|-------|
| Monitoring = read projection, enforcement YO'Q | MT-6/MT-7: Core-enforced safety (auto-halt, server-side stops) monitoring delivery'ga bog'liq emas; monitoring o'chsa Core xavfsizlikni saqlaydi |
| Control = Core command, M&C enforce qilmaydi | HO-1: handler Core App Layer; M&C faqat command intent yetkazadi; authorization+replay-check Core-side command ledger'da (TC-6) |
| Monitoring never replaces enforcement | P1/MT-6: kapitalga ta'sir qiluvchi qarorlar Core'da; monitoring = oyna |
| Audit ≠ alert (forensic durability) | MT-11: audit Core-durable (RR-1), alert best-effort projection |

---

## NO new aggregate / BC / ADR — tasdiq

E5 7-rol red-team (`w0ovak05v`, 595k token) **7/7 REFINEMENT** berdi, STRUCTURAL break yo'q. VEK-4 buni P0 kontrakt sifatida tasdiqlaydi:

| Talab | Holat | Joylashuv |
|-------|-------|-----------|
| Yangi Aggregate Root? | ❌ **YO'Q** | Command Ledger = **Account-owned durable state** (ADR-004 OrderIntent precedent); peak_equity freshness = Account (ADR-006) |
| Yangi Core BC? | ❌ **YO'Q** | M&C = mavjud **supporting context** (ADR-001); projection-only |
| Yangi ADR? | ❌ **YO'Q** | Barcha refinement (MT-8..11, HO-7, AL-7, TC-6) mavjud strukturalar ichida; ADR-001/003/004/006/007 **CLARIFIED, o'zgartirilmagan** |
| Circuit-transition events | Domain Event catalog'ga qo'shildi | ADR-003 (audit/integration event) — `DailyLoss/Drawdown CircuitOpened/Closed/Rearmed` |
| Command ledger durability | Account aggregati ichida | ADR-004 precedent (durable Account-owned state, transactional outbox RR-1) |

> **CRITICAL FINDING tekshiruvi:** Agar VEK-4 tahlili yangi aggregate/BC/ADR talab qilsa edi, bu CRITICAL bo'lib flag qilinardi. **Talab chiqmadi** — barcha 7 refinement Account aggregati + supporting context + Domain Event catalog ichiga sig'di. Bitta nozik nuqta tasdiqlandi: **circuit-transition event'lar cap-crossing'da chiqishi shart** (per-signal RiskHalted yetmaydi) — bu E3/ADR-006 enforcement'ga **emission talabi** qo'shadi, lekin yangi struktura emas (ADR-003 event sifatida).

---

## Kontrakt-bandlar (CS-1..CS-9 — FREEZE)

| # | Kontrakt | Asos |
|---|----------|------|
| **CS-1** | M&C = supporting context, projection-only; Core truth'ni mutate qilmaydi (write-path YO'Q) | MT-6, ADR-001/003 |
| **CS-2** | Control komanda = Core App-Layer command; broker'ni bevosita mutate qilmaydi (FLATTEN→E1 3b exit) | HO-1 |
| **CS-3** | FLATTEN = HALT + reconcile + bounded 2-pass exit; CLOSE_UNKNOWN reversal guard | HO-3, EX-1/EX-2, E4 F7 |
| **CS-4** | FlattenInitiated (qabul) ≠ FlattenConfirmed (broker-confirmed flat); "Executed" taqiqlangan; residual count ko'rsatiladi | AL-7, MT-6 |
| **CS-5** | /status halt-state'ni 4 mustaqil sababga ajratadi (kill-switch \| connection \| daily \| drawdown) + peak freshness; circuit cap-crossing event chiqaradi | MT-8, HO-7, ADR-006 |
| **CS-6** | Per-row freshness/verified-status; UNKNOWN hech qachon collapse emas; hech bir Core state reconciliation holatidan ishonchliroq emas | MT-9, MT-2 |
| **CS-7** | CRITICAL alert hech qachon suppress qilinmaydi; ack'gacha escalate; storm'da alohida priority | AL-2/AL-4 |
| **CS-8** | Audit Core-side durable (RR-1 outbox), alert dispatch'dan downstream EMAS; liveness Core-anchored (MT-10), freshness=Core event time | MT-11, MT-10 |
| **CS-9** | Auth: admin gate **sender user-id** (chat_id emas); **server-minted nonce**; durable per-Account command ledger (Account-owned) | TC-6, MF6/MF7 |

---

## Findings (review board format)

| Finding | Evidence | Architectural impact | ADR impact | Risk | Recommendation | Confidence | Needs-live? |
|---------|----------|----------------------|------------|------|----------------|------------|-------------|
| **SILENT CIRCUIT** — cap realized-close bilan (signallar orasida) kesilsa, RiskHalted event yo'q → /status circuit'ni ko'rsatmaydi → Founder live deb o'ylab kapital qo'shadi (legacy #7 monitoring qatlamida) | E5 PT R1 (3 agent #1/#4/#7); RD-6 per-signal baholash | Circuit-transition **emission talabi** (cap-crossing event-producing); /status 4-sabab dekompozitsiya. **Yangi struktura YO'Q** | ADR-003 (event catalog'ga circuit event) + ADR-006 **CLARIFIED** | 🔴 **CRITICAL** | MT-8 freeze: Core circuit-transition event + /status decomposed-by-cause + peak freshness | 🟢 HIGH | NO |
| **FALSE FLATTEN** — "Executed" command qabulida chiqadi, pozitsiya hali ochiq → Founder flat deb kuzatishni to'xtatadi | E5 PT R2 (#1) | FlattenInitiated≠Confirmed; residual count majburiy | ADR-001/003 CLARIFIED | 🔴 **CRITICAL** | AL-7 freeze: "Executed" taqiqlangan; faqat broker-confirmed=RETIRED | 🟢 HIGH | NO |
| **Stale-but-confident position row** — DEGRADED'da broker-side SL position'ni yopsa, projection OPEN ko'rsatadi (uncertainty marker yo'q) | E5 PT R3 (#1/#4) | Per-row freshness + UNVERIFIED marker (umumiy banner emas) | — | 🟠 HIGH | MT-9 freeze: per-row verified-status + last-reconciled | 🟢 HIGH | DEGRADED'da broker SL timing: **YES** (broker-specific) |
| **Cause-blind RESUME** — HALT/RESUME bitta kill-switch flag'ga yozadi; RESUME circuit ochiqligida silent no-op | E5 PT R4 (#2/#4/#5); RD-6 alohida flag | Decomposed stop; RESUME qolgan stop'larni report qiladi | ADR-006 CLARIFIED | 🟠 HIGH | HO-7 freeze: RESUME faqat manual kill-switch; qolgan faol stop report | 🟢 HIGH | NO |
| **Command replay/impersonation** — client nonce forward/copy o'tadi; chat_id-keyed admin gate guruh chatda 2-shaxsni o'tkazadi (legacy #10) | E5 PT R5 (#5); audit #10 | Command ledger = Account-owned durable (ADR-004 precedent) | ADR-004 precedent (yangi ADR EMAS) | 🟠 HIGH | TC-6 freeze: server-minted nonce + sender user-id + durable ledger | 🟡 MED | Telegram sender-id stabilligi + nonce challenge flow: **YES** |
| **Shared-failure silent blindness** — heartbeat/freshness/alert/projection birga o'lib, sukunat "sog'lik" deb o'qiladi; heartbeat o'zi vouch qilayotgan kanal ustidan | E5 PT R6 (#3/#6) | Liveness projection-subscriber'dan mustaqil; freshness=Core event time; sequence-gap | — | 🟠 HIGH | MT-10 freeze: Core-anchored dead-man's-switch | 🟡 MED | Liveness anchor independence (infra) live'da: **YES** |
| **Audit downstream of droppable boundary** — alert droppable, lekin audit "immutable" da'vo; agar audit Telegram chegarasidan keyin → dropped alert=dropped audit | E5 PT R7 (#7) | Audit Core-side durable (RR-1 outbox), alert'dan upstream | ADR-003 CLARIFIED (audit=Core durable) | 🟠 HIGH | MT-11 freeze: audit≠alert; Core-durable co-commit | 🟢 HIGH | NO |
| **Telegram = yagona control surface** — Telegram down'da Founder qo'lda override qila olmaydi | DL-019; TC-5/MF9 | Eksplitsit MVP cheklov; Core mustaqil himoya (auto-halt+stops); alt control post-MVP | — | 🟡 MEDIUM | Eksplitsit qabul; post-MVP web/CLI alt-control backlog'ga | 🟢 HIGH | NO |
| **Monitoring & Control kontrakti VEK-2/E5 fakt'larni to'liq sindiradi** (CS-1..9); yangi aggregate/BC/ADR YO'Q | E5 7/7 REFINEMENT; ADR-001/003/004/006/007 | Supporting context chegarasi muzlatildi; command ledger Account-owned | ADR-001/003/004/006/007 **CLARIFIED** (o'zgarmaydi) | 🟡 MEDIUM | Kontrakt FREEZE (CS-1..9) | 🟢 HIGH | NO |

---

## 🔴 NEEDS-LIVE-CONFIRMATION (MT5 demo + Telegram secrets bilan, VEK-5'dan keyin)

Bular faqat real Telegram + MT5 demo bilan tasdiqlanadi (Port semantikasini o'zgartirmaydi — faqat aniq xulqni tasdiqlaydi):

1. **DEGRADED'da broker-side SL timing** — position yopilishi va lokal projection lag oynasi (MT-9 UNVERIFIED window aniqligi; broker-specific).
2. **Telegram sender user-id stabilligi** — admin gate'ni `sender_id`'ga keyed qilish (chat_id emas, TC-6a) target Bot API/MTProto'da ishonchli `from_user.id` beradimi (guruh/forward/anonim-admin holatlari).
3. **Server-minted nonce/challenge flow** — control komanda uchun challenge-response Telegram round-trip latency va UX (TC-6b); ACK-timeout STALE chegarasi.
4. **Liveness anchor independence** — Core-anchored dead-man's-switch infra'da projection-subscriber'dan haqiqatan mustaqil ekanini (umumiy process/host o'limida ham escalate) tasdiqlash (MT-10).
5. **2-pass flatten bounded'ligi live'da** — in-flight UNKNOWN entry materializatsiya oynasi MT5 demo'da real timing bilan (E4 F7; VEK-1 NEEDS-LIVE #1 order_send timeout'ga bog'liq).

> Bular **VEK-5 (Telegram control channel design + MT5 demo)** smoke-test'da yopiladi. Hech biri CS-1..9 kontraktini o'zgartirmaydi.

---

## DoD holati

| DoD bandi (scope bullet) | Holat |
|--------------------------|-------|
| Bot command surface (/status /halt /resume /flatten) | ✅ — komanda taksonomiyasi (Core command, broker effekti, precondition, idempotency, auth) |
| Human override flow (command → Core App-Layer handler → never direct broker mutation, HO-1) | ✅ — V1 bloklangan; HO-1/CS-2; broker mutatsiya faqat Core App Layer (VEK-2) |
| Flatten = HALT + reconcile + bounded 2-pass exit | ✅ — 5-bosqich diagramma; FlattenInitiated≠Confirmed (CS-3/CS-4); E1 3b reversal guard |
| Alert acknowledgement + escalation (CRITICAL never-suppressed) | ✅ — AL-2/AL-4/CS-7; alert severity matritsasi; escalation ack'gacha |
| Circuit visibility (MT-8 — Core circuit-transition events; /status decomposed by cause) | ✅ — SILENT CIRCUIT CRITICAL finding; CS-5; 4-sabab dekompozitsiya |
| Risk visibility (/status Account-truth exposure/daily/drawdown + peak_equity freshness, ADR-006) | ✅ — /status RISK bo'limi; two-class (RECONCILED vs DURABLE); peak freshness |
| Operator UX (freshness-stamped, UNKNOWN explicit, per-row verified, MT-9) | ✅ — MT-1/MT-2/MT-9; CS-6; per-row verified-status + last-reconciled |
| Liveness independence (MT-10) | ✅ — Core-anchored dead-man's-switch; freshness=Core event time; sequence-gap (CS-8) |
| Audit ≠ alert (MT-11) | ✅ — audit Core-durable (RR-1), alert downstream EMAS (CS-8) |
| ADVERSARIAL: broker-truth-violation enumeratsiya + har biri bloklangan | ✅ — V1..V8 (8/8 arxitektura darajasida bloklangan) |
| Monitoring-vs-control chegarasi (monitoring=read projection no-enforcement; control=Core command) | ✅ — chegara isboti jadvali; MT-6/MT-7/HO-1 |
| NO new aggregate/BC (M&C = supporting context) | ✅ — E5 7/7; CRITICAL FINDING yo'q; command ledger Account-owned (ADR-004 precedent) |

> **Kontrakt FREEZE-ga tayyor** — CS-1..9 muzlatildi. 5 live-confirmation bandi (NEEDS-LIVE) Monitoring & Control semantikasini o'zgartirmaydi (faqat aniq Telegram/broker xulqini tasdiqlaydi). Yangi Aggregate Root yo'q, yangi Core BC yo'q, yangi ADR yo'q — ADR-001/003/004/006/007 **CLARIFIED**, o'zgartirilmagan. E5 EPIC-05 (P9) task'lari (E5-T1..T8) bu kontraktga to'liq bog'langan.

---
*Manba: VEK-1 + VEK-2 + E5 validation suite (6 spec + 7-rol pressure test w0ovak05v) + ADR-001/003/004/006/007. Kod yozilmadi.*
