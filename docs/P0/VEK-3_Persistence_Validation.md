# VEK-3 — Persistence Architecture Validation

**Loyiha:** VektoriX · **Phase:** P0 · **Linear:** [VEK-3](https://linear.app/narzullayevme/issue/VEK-3) · **Status:** DRAFT v1 (2026-06-21)
**Cheklov:** Kod yo'q. Adversarial review board.

**Asos:** [VEK-1 MT5 Capability Audit](VEK-1_MT5_CAPABILITY_AUDIT.md) (F-A…F-G) · [VEK-2 BrokerPort Validation](VEK-2_BrokerPort_Validation.md) (BP-1..8) · [12_ARCHITECTURE](../12_ARCHITECTURE.md) · [09_DOMAIN_MODEL](../09_DOMAIN_MODEL.md) · ADR-001..007 · [15_IMPLEMENTATION_PLAN](../15_IMPLEMENTATION_PLAN.md) (TASK-003/007, Persistence model)

> Bu hujjat **persistence arxitekturasini validatsiya qiladi** — ADR-003 state-based modelining durability mexanikasini. U yangi domen qaror chiqarmaydi; mavjud ADR-003/004/005/006/007'ni **durable storage darajasiga** proyeksiya qiladi va **freeze-ga tayyor P0 kontrakt** beradi. Markaziy savol: *state-based aggregatlar + broker-authoritative truth modelini qaysi minimal, korrupsiyaga chidamli persistence substrate qo'llab-quvvatlaydi?*

---

## TL;DR — yakuniy verdikt

> 1. **Event Store KERAK EMAS** (HIGH). ADR-003 state-based; broker = truth. Lokal event log = phantom-truth reintroduction (ADR-003 aynan rad etgan). Audit trail = **append-only log via transactional outbox**, event sourcing EMAS.
> 2. **Snapshot = current-state per aggregate** (HIGH). Recovery = `read local state` + `broker reconcile`, **replay YO'Q**. ADR-006 ikki-klass: peak_equity restart'da RAISE-only.
> 3. **UNKNOWN durability = write-ahead** (CRITICAL). `SUBMIT_ATTEMPTED` marker + idempotency tag **order_send'dan OLDIN** durable commit (OL-1', ADR-004). Bu — butun persistence layer'ning eng kritik invariantni (PER-1).
> 4. **Stack = SQLite (MVP) → Postgres (interface-compatible migration path)** (HIGH). Single founder, single account, single-process. Redis **KERAK EMAS** (defer).
> 5. **Single-writer per Account = serialized transaction (single-process actor/queue + DB tx)** (HIGH for MVP). Advisory lock = Postgres'ga migration'da.
> 6. **ADR-008 (additive, infra-level) YARATILSIN** — bu **yangi aggregate/BC EMAS**, balki ADR-003'ni storage-substrate darajasiga qotiruvchi infra ADR. Core domen o'zgarmaydi.

Hech qayerda **yangi Aggregate Root, yangi Core Bounded Context, yoki ADR-001..007'ga revision** talab qilinmaydi. Bitta carve-out (transactional outbox) va bitta candidate (ADR-008 infra) bundan mustasno — ikkalasi ham **additive**, Core'ga teginmaydi.

---

## 0 — Doirani ramkalash: persistence nimani saqlaydi?

Persistence layer **faqat lokal-authoritative yoki reconciled-projection state**ni saqlaydi. Broker truth (positions, deals, account scalars) **lokal DB'da master EMAS** — u har reconcile'da qayta o'qiladi. Bu ADR-003'ning to'g'ridan-to'g'ri oqibati.

| Kategoriya | Misol | Persistence roli | Truth manbai |
|-----------|-------|------------------|--------------|
| **DURABLE LOCAL-AUTHORITATIVE** | OrderIntent (pre-ack), `peak_equity` (HWM), CommandLedger nonce/sequence, Strategy execution state (acted POI/signal), Strategy lifecycle state, RunResult VO | **Master** — faqat shu yerda yashaydi, broker bilmaydi | LOKAL (ADR-004/006/005) |
| **RECONCILED PROJECTION** | Position[], account equity/balance/margin, exposure (Σ), daily-loss (Σ realized) | **Cache/snapshot** — broker'dan qayta hisoblanadigan ko'rinish | BROKER (ADR-003) |
| **AUDIT / INTEGRATION** | Domain Events (StrategyStateChanged, OrderSubmitted, CircuitOpened…) | **Append-only log** (immutable) | — (truth EMAS, ADR-003) |
| **EPHEMERAL** | Tick/bar stream, in-memory reconcile working set | Persist qilinmaydi (yoki TTL) | Market Data (transient) |

> 🔑 **Asosiy ajratish (ADR-004 nuance):** persistence layer ikki rejimda ishlaydi. Pre-ack OrderIntent uchun u **system of record** (broker counterpart yo'q). Position uchun u **system of reference** (broker = record). Bitta DB, ikki semantik — bu ADR-003/004'ning durable proyeksiyasi, yangi qaror emas.

---

## 1 — Event Store kerakmi? → **YO'Q** (ADR-003 qotiriladi)

### Argument: lokal event log = phantom-truth reintroduction

ADR-003 allaqachon event sourcing'ni rad etgan: *"haqiqat brokerda, lokal event log'da emas"*. VEK-3 buni **storage darajasida** isbotlaydi — event store qo'shish ADR-003'ni teskari oqimda buzadi.

```
Event-sourced model (RAD ETILGAN):
  aggregate_state = fold(event_log)        ← lokal log truth
  recovery        = replay(event_log)

VektoriX model (ADR-003, QABUL QILINGAN):
  aggregate_state = last_committed_snapshot ← lokal state (reconciled)
  recovery        = read(snapshot) + broker_reconcile()   ← broker truth g'olib
```

| Savol | Event-sourced javobi | VektoriX (state-based) javobi | Nega state-based g'olib |
|-------|----------------------|-------------------------------|--------------------------|
| Position #123 disconnect'da SL urildi | Event log "OPEN" deydi (eskirган) | Snapshot stale, **reconcile broker'dan yangilaydi** | Phantom closure fix (I-010/I-011, AC-7) |
| `peak_equity` qayerda? | Event'lardan fold | Durable scalar (ADR-006) | Broker'da equity time-series yo'q — fold ham ishlamaydi |
| UNKNOWN order resolve | "OrderSubmitted" event replay | **Broker key-lookup** (ServerTimeWindow) | Lokal "OrderSubmitted" replay execute'ni isbotlamaydi (ADR-004) |
| Recovery murakkabligi | Snapshot + event + versioning + replay | `SELECT current_state` + reconcile | MVP uchun bitta model (ADR-003 consequence) |

> **Verdikt:** Event Store qo'shish = ADR-003 violation (CRITICAL agar kiritilsa). VEK-3 buni storage-level invariant sifatida qotiradi: **aggregat holati hech qachon lokal event log'dan rebuild qilinmaydi.**

### Audit trail ≠ event store

Bir nozik nuqta: ADR-003 "Domain Events emit qilinadi" deydi va ular **append-only log**'da saqlanadi (PP-007, MT-11). Bu **event store'ga o'xshaydi lekin u EMAS**:

| Xususiyat | Event Store (ES, RAD) | Audit Log (VektoriX, QABUL) |
|-----------|----------------------|------------------------------|
| Maqsad | State rebuild manbai | Forensics + integration + monitoring feed |
| O'qiladimi recovery'da? | HA (replay) | **YO'Q** (faqat inson/monitoring o'qiydi) |
| Aggregat holatiga ta'siri | To'liq (truth) | **Yo'q** (side-record) |
| Schema | Per-event-type, versioned | Bitta `audit_log` jadval: `(seq, ts, aggregate_id, event_type, payload_json, correlation_id)` |
| O'chiriladimi? | Hech qachon (truth) | Retention policy (forensic window) bo'lishi mumkin |

> Audit log **immutable append-only**, lekin u **derived projection** — agar yo'qolsa, trading truth yo'qolmaydi (broker + state snapshot saqlanadi). Bu uni event store'dan **fundamental ravishda farqlaydi**.

---

## 2 — Snapshot strategiyasi: current-state per aggregate

### Qaror: har aggregat = bitta "last committed state" row(lar)i, versioned by optimistic counter

VektoriX'da "snapshot" event-sourcing ma'nosida (periodic fold checkpoint) EMAS. U **aggregatning joriy holati** — har commit overwrite/upsert qiladi.

```
Account aggregate (Capital module) durable footprint:
  account                  (id, equity_snapshot, balance_snapshot, margin_snapshot,
                            peak_equity ★DURABLE, conn_state, version, reconciled_at)
  order_intent[]           (key PK ★IDENTITY, state, strategy_instance_id, idem_tag,
                            discovered_tickets_json, position_id?, version, ts)
  position[]               (broker_ticket PK, position_id, strategy_instance_id,
                            entry, sl, tp, vol, reconciled_at)   ← PROJECTION
  exposure_ledger          (reserve/commit/release rows — atomic, RP-7)
  command_ledger           (nonce PK, sequence, admin_user_id, cmd, ts)   ← TC-6
  reconciliation_session   (session_id, started_at, outcome, ★see §5)

Strategy Instance aggregate (Strategy module) durable footprint:
  strategy_instance        (id, lifecycle_state, params_json, account_ref, version)
  run_result[]             (immutable VO rows: mode, metrics_json, params_snapshot, sealed_at)
  execution_state          (acted signals/POI — restart idempotency, E-007)
```

### Recovery = read state + reconcile (no replay)

```
ON RESTART:
  1. load aggregate snapshots         (SELECT current state — O(1) per aggregate)
  2. E1 Capital recovery FIRST        (broker reconcile — §7)
       - positions_get → reconcile Position projection
       - account_info → recompute exposure, daily-loss (broker-RECONCILED class)
       - peak_equity = max(persisted_peak, current_equity)   ★RAISE-only (ADR-006)
       - in-flight OrderIntent (SUBMIT_ATTEMPTED/UNKNOWN) → key-lookup (ADR-004/007)
  3. E2 Lifecycle recovery SECOND     (Strategy state restored from snapshot)
  4. resume operation
```

| Aspekt | Qaror | ADR asos |
|--------|-------|----------|
| Snapshot granularity | Per aggregate (Account, Strategy Instance) | ADR-002 (modular monolith) |
| Snapshot frequency | Har state-mutation (commit = snapshot) | ADR-003 |
| Recovery mexanizmi | Read snapshot + broker reconcile | ADR-003 + I-010/I-011 |
| `peak_equity` recovery | RAISE-only: `max(persisted, current)` | **ADR-006** (durable local-auth) |
| Concurrency control | Optimistic version counter per aggregate | §8 |
| Replay | **YO'Q** | ADR-003 |

> 🔴 **Stale snapshot guard (I-017/EM-5):** snapshot'dagi equity/position **CONNECTED bo'lmaganда authoritative deb hisoblanmaydi**. Recovery RECONCILING fazadan o'tadi; reconcile tugaguncha snapshot "last-known, unverified" deb belgilanadi. `peak_equity` faqat CONNECTED+reconciled equity'dan ratchet qilinadi (ADR-006 §3).

---

## 3 — UNKNOWN persistence: write-ahead SUBMIT_ATTEMPTED (OL-1')

Bu **butun persistence layer'ning eng kritik bandi**. Agar bu noto'g'ri bo'lsa → ghost/phantom order (forensic audit #4, legacy CRITICAL sinfi).

### Invariant PER-1 (write-ahead before submit)

```
submit(req):
  ── DURABLE BARRIER ──────────────────────────────────────────
  1. COMMIT OrderIntent{ key, idem_tag(magic+short-unique-comment),
                         strategy_instance_id, state=SUBMIT_ATTEMPTED, req_snapshot }
     ↓ (fsync — bu commit broker call'dan OLDIN durable bo'lishi SHART)
  ── BROKER SIDE-EFFECT ───────────────────────────────────────
  2. order_check(req)         (F-E — UNKNOWN surface kamaytirish)
  3. order_send(req)          ← bu yerda crash bo'lsa: intent SUBMIT_ATTEMPTED qoladi
  ── DURABLE TRANSITION ───────────────────────────────────────
  4. COMMIT OrderIntent state ← {WORKING/FILLED/PARTIALLY_FILLED/REJECTED/UNKNOWN}
     + capture {order_ticket, deal_ticket, position_id} (F-D linkage)
```

### Nega bu kritik: crash window

```
        write-ahead          order_send          result-commit
  ──────────│───────────────────│──────────────────│──────────►
            │  ← CRASH HERE →    │  ← CRASH HERE →   │
            │                    │                   │
  intent yo'q          SUBMIT_ATTEMPTED bor      state bor
  (xavfsiz)            result yo'q               (resolved)
                       └─► restart: key-lookup MAJBURIY
                           (broker'ga yetgan bo'lishi MUMKIN — F-A TIMEOUT)
```

| UNKNOWN flavor (VEK-1 F-A) | Durable marker | Restart resolution | Duplicate riski |
|----------------------------|----------------|--------------------|-----------------|
| `NO_DISPATCH` (order_send → None) | SUBMIT_ATTEMPTED, result=None | key-lookup; topilmasa ehtiyot bilan retry | Past |
| `TIMEOUT` (retcode 10012) | SUBMIT_ATTEMPTED + UNKNOWN(TIMEOUT) | key-lookup; resubmit **YO'Q** | Yuqori |
| `CONNECTION_LOST` (10031) | SUBMIT_ATTEMPTED + UNKNOWN(CONN) | key-lookup | Yuqori |
| `CRASH_MID_SUBMIT` | SUBMIT_ATTEMPTED, transition yo'q | restart → key-lookup MAJBURIY | Yuqori |

> **PER-1 (persistence invariant):** `order_send`'ga chaqiruv hech qachon durable SUBMIT_ATTEMPTED commit'isiz bo'lmaydi. Idempotency tag (magic + short-unique-comment, F-B) write-ahead row'da persist bo'ladi — recovery key-lookup uni ishlatadi. Bu OL-1'ning durable manifestatsiyasi (ADR-004 Consequences).

> 🔴 **Single-process fsync caveat (Needs-live=NO, lekin Needs-bench):** SQLite WAL mode'da `synchronous=FULL` write-ahead commit'ning haqiqatan disk'ga yetishini kafolatlaydi. Agar OS crash'da fsync semantikasi buzilsa (masalan, tarmoq diskи) → PER-1 buziladi. MVP: lokal SSD + `synchronous=FULL`. Bu — config-level guarantee, kod emas.

---

## 4 — OrderIntent persistence (ADR-004 + ADR-007)

OrderIntent = durable Entity, **identity = idempotency key** (ADR-004). Persistence darajasida bu = `order_intent` jadval, PK = key.

### Durable schema (kontrakt, kod emas)

| Field | Tip (logical) | Manba | Eslatma |
|-------|---------------|-------|---------|
| `key` (PK) | idempotency key | ADR-004 | Identity = key |
| `idem_tag` | magic + short-unique-comment | F-B | Truncation-resistant; lookup uchun |
| `strategy_instance_id` | ref | **ADR-005** | Per-instance flat (L-11) |
| `state` | enum (9-holat) | ADR-004 | SUBMIT_ATTEMPTED→…→FILLED_DEDUPED |
| `discovered_tickets` | **DiscoveredTickets VO** (json) | **ADR-007** | 1 key → N ticket (duplicate) |
| `bound_position_id` | position_id? | F-D | Selection rule'dан keyin (T1 saqlangan) |
| `req_snapshot` | OrderRequest (json) | OL-1' | Recovery'da resubmit konteksti |
| `version` | int | §8 | Optimistic concurrency |
| `created_at` / `updated_at` | server time | F-C | ServerTimeWindow uchun |

### ADR-007 duplicate → bitta row, N ticket

ADR-007'ning kritik nuqtasi: **bitta OrderIntent row ikkita FILLED position'ga map BO'LMAYDI**. Buning o'rniga:

```
OrderIntent[key]  (BITTA durable row)
   ├─ state = FILLED_DEDUPED
   ├─ discovered_tickets = {T1, T2}    ← VO, key'ga embed (Account aggregat ichida)
   └─ bound_position_id = T1            ← selection rule (earliest deal ts)
                                          T2 → flatten (E1 3b exit, §5 carve-out)
```

> Bu data-model ziddiyatni (ADR-007 Context) hal qiladi: identity = key (bitta row), lekin `discovered_tickets` VO 1→N realityni eksplitsit qiladi. **Yangi jadval/aggregat YO'Q** — VO key row'iga embed bo'ladi (ADR-007 Consequences "yangi aggregate/BC EMAS").

---

## 5 — Reconciliation persistence (RC-7 + Reconciliation Session)

### Reconciliation Session = atomic, all-or-nothing (RC-7)

E1 RC-7: reconcile **atomik** — yarim-reconciled holat phantom truth keltiradi. Persistence darajasida bu = reconcile **bitta DB transaction**'da commit bo'ladi (yoki butunlay rollback).

```
Reconciliation Session (durable, lekin interim state DISCARD-able):
  1. BEGIN session (durable marker: session_id, started_at, conn=CONNECTED)
  2. broker snapshot olish (positions_get, account_info, history_deals_get)
  3. in-memory match: OrderIntent key-lookup, Position diff, exposure recompute
     ← bu INTERIM work — durable EMAS (RC-7 "interim discard")
  4. completeness gate: snapshot to'liqmi? (None ≠ empty — BP-1, I-011)
       - agar UNREACHABLE/incomplete → session ABORT, snapshot YOZILMAYDI
  5. COMMIT (atomic): Position projection + exposure + daily-loss + OrderIntent
            resolutions + peak_equity ratchet  ← HAMMASI bitta tx
  6. session outcome = OK | ANOMALY
```

### RC-7 atomicity vs ADR-007 remediation carve-out

ADR-007'ning eng nozik persistence nuqtasi — **dedup-flatten RC-7 all-or-nothing'dan TASHQARIDA durable yoziladi**:

| Ish turi | RC-7 ichida? | Durability | Sabab |
|----------|--------------|------------|-------|
| Position diff, exposure recompute | HA (atomik) | Session commit'da | Interim, rollback-safe |
| OrderIntent UNKNOWN→FILLED adopt | HA | Session commit'da | Reconciled projection |
| **Dedup-flatten close (T2)** | **YO'Q (carve-out)** | **Write-ahead, RC-7'dan tashqari** | Yuborilgan close = qaytarib bo'lmas side-effect (ADR-007 #3) |
| `peak_equity` ratchet | HA | Session commit'da (CONNECTED gate) | ADR-006 §3 |

```
Dedup-flatten carve-out (ADR-007):
  CLOSE_APPROVED/SUBMIT_ATTEMPTED(T2) durable COMMIT   ← RC-7 tx'dan TASHQARI
     ↓ (write-ahead — close ham order_send kabi qaytarib bo'lmas)
  broker close(T2)
     ↓ CLOSE_UNKNOWN bo'lsa → session outcome = ANOMALY
     ↓ keyingi RECONCILING'da 2-pass re-resolve (E1 3b + F7)
```

> **PER-2:** Reconciliation interim state durable EMAS (RC-7 discard); FAQAT yakuniy reconciled snapshot + qaytarib-bo'lmas side-effect write-ahead'lari durable. Bu ADR-004 (in-flight intent) va ADR-007 (remediation-exit) carve-out'larini bitta umumiy printsipga birlashtiradi: **"qaytarib bo'lmas broker side-effect har doim write-ahead; interim hisob-kitob hech qachon"**.

> 🟡 **Reconciliation Session durability darajasi (qaror):** session **outcome** (OK/ANOMALY) durable — ANOMALY → halt + alert (RC-1, AC-7) restart'da ham eslanishi shart. Lekin session **interim working-set** durable EMAS. ANOMALY holatida tizim restart'da "oldingi reconcile ANOMALY edi → avtomatik resume QILMA, 2-pass kut" bilshi kerak.

---

## 6 — Audit trail co-commit: transactional outbox (RR-1, MT-11)

### Muammo: dual-write (state + event) atomik bo'lishi shart

Agar state-write commit bo'lib, event emit fail bo'lsa (yoki teskari) → audit trail va haqiqat divergent. Legacy aynan bu (E-004: event jadval scaffolded lekin **o'lik**).

### Yechim: transactional outbox (audit ≠ alert)

```
SINGLE DB TRANSACTION:
  ┌─────────────────────────────────────────────┐
  │  1. UPDATE aggregate state (Account/Strategy) │
  │  2. INSERT INTO outbox (domain_event row)     │  ← bir xil tx, atomik
  └─────────────────────────────────────────────┘
         ↓ COMMIT (state + event birga yoki hech biri)
         ↓
  RELAY (alohida, at-least-once):
     outbox → Monitoring/Telegram (alert)   ← FAIL bo'lsa retry; audit YO'QOLMAYDI
```

| Tushuncha | Ta'rif | Kafolat |
|-----------|--------|---------|
| **Audit** | `outbox`'ga atomik insert (state bilan birga) | **Exactly-once** durable (co-commit) |
| **Alert** | outbox'dan Telegram'ga relay | **At-least-once** delivery (retry; dedup downstream) |
| **MT-11 ajratish** | audit (durable record) ≠ alert (best-effort notification) | Alert fail audit'ni buzmaydi |

> **PER-3 (MT-11):** Domain Event **state-write bilan bir xil transaction'da** outbox'ga yoziladi (RR-1 co-commit). Telegram delivery alohida relay — uning failure'i audit durability'sini buzmaydi. Bu legacy'ning "o'lik event bus"ini (E-004) arxitektura darajasida tuzatadi: event endi **state mutation bilan atomik bog'langan**, optional side-channel emas.

> Outbox relay single-process'da oddiy: background loop `SELECT unrelayed → deliver → mark relayed`. Redis/Kafka KERAK EMAS (§9). At-least-once → Monitoring side dedup (E5 MT-1 freshness-stamped projection allaqachon idempotent).

---

## 7 — Recovery path: Capital (E1) BEFORE Lifecycle (E2)

### Tartib majburiy: kapital truth avval

```
RESTART SEQUENCE (durable recovery):

  ┌─ PHASE 1: CAPITAL RECOVERY (E1) ───────────────────────────┐
  │  1a. load Account snapshot (equity/peak/conn/intents)        │
  │  1b. ConnectionState → RECONCILING (snapshot NOT authoritative│
  │      until reconciled — I-017)                               │
  │  1c. broker reconcile (positions_get, account_info, deals)   │
  │  1d. in-flight OrderIntent key-lookup (SUBMIT_ATTEMPTED/      │
  │      UNKNOWN → resolve via ServerTimeWindow, F-C)            │
  │  1e. peak_equity = max(persisted, current) ★RAISE-only       │
  │  1f. exposure/daily-loss recompute (broker-RECONCILED class) │
  │  1g. dedup check (1 key → N → ADR-007 FILLED_DEDUPED)        │
  └──────────────────────────────────────────────────────────────┘
                          ↓ (Capital truth o'rnatildi)
  ┌─ PHASE 2: LIFECYCLE RECOVERY (E2) ─────────────────────────┐
  │  2a. load Strategy Instance snapshots (lifecycle state)      │
  │  2b. execution_state restore (acted POI/signal — E-007)     │
  │  2c. per-instance position attribution (strategy_instance_id)│
  │  2d. resume signal generation (faqat CONNECTED+reconciled)   │
  └──────────────────────────────────────────────────────────────┘
```

| Nega Capital avval? | Dalil |
|---------------------|-------|
| Strategy LIVE bo'lsa, u Account exposure/risk holatига tayanadi | I-012/I-013 (per-Account exposure) |
| Strategy resume qilishdan oldin in-flight order'lar resolved bo'lishi shart | ADR-004 (ghost/phantom) |
| `peak_equity` ratchet Strategy risk-check'idan oldin tiklanishi shart | ADR-006 (drawdown circuit) |
| Per-instance flat (L-11) Position attribution'ga bog'liq | ADR-005 |

> **PER-4:** Recovery har doim Capital (E1) → Lifecycle (E2) tartibida. Strategy signal generatsiyasi **faqat** Capital reconcile tugagach va ConnectionState=CONNECTED+reconciled bo'lgach resume bo'ladi (I-017). Bu legacy'ning "restart → stale risk_state → duplicate position" sinfini (E-007) yopadi.

---

## 8 — Transaction boundaries + single-writer per Account

### Invariant manbai: I-013 / EM-3 / RR-4

I-013: yangi exposure ochish — Account budjetida bo'sh joy bo'lsagina (strategiyalar orasida **atomik tekshiruv**). Audit #6: batched signals stale snapshot → max_concurrent buzildi. Demak **Account = single-writer**.

### Mexanizm tanlovi (MVP)

| Mexanizm | Tavsif | MVP'ga mosligi | Tanlov |
|----------|--------|----------------|--------|
| **Serialized transaction (single-process actor/queue)** | Bitta Account uchun barcha mutation'lar bitta queue/actor orqali ketma-ket | ✅ Single founder, single account, single process — eng oddiy, deadlock yo'q | **★ TANLANDI (MVP)** |
| Postgres advisory lock (`pg_advisory_xact_lock(account_id)`) | DB-level lock per Account; multi-process safe | Postgres migration'da kerak bo'ladi | Defer (P-stack scaling) |
| Optimistic version (CAS) | `version` counter; conflict → retry | Single-writer ustiga **qo'shimcha** guard (defense-in-depth) | ★ Co-adopt (ikkalasi) |
| Pessimistic row lock (`SELECT FOR UPDATE`) | DB row lock | Multi-process'da; MVP'da ortiqcha | Defer |

### Tanlangan model: serialized actor + optimistic version (belt-and-suspenders)

```
Account write path (MVP):
  signals/commands → [ per-Account serial queue (actor) ] → single-writer
                          ↓
       BEGIN tx
         SELECT account WHERE id=? AND version=?     ← optimistic guard
         ... mutate (exposure reserve, order intent, position) ...
         UPDATE account SET ..., version=version+1
       COMMIT
```

| Aspekt | Qaror | Asos |
|--------|-------|------|
| Primary mexanizm | Per-Account serial queue (single-process actor) | I-013, EM-3 — MVP single-process |
| Secondary guard | Optimistic version counter | RR-4 — conflict detection |
| Transaction scope | **Bitta Account ichida** (cross-aggregate tx YO'Q) | ADR-002 seam, ADR-004 |
| Cross-aggregate (Strategy↔Account) | Tx YO'Q — seam orqali (Risk service / Execution app layer) | ADR-002 |

> 🔑 **Modular monolith dividend (ADR-002/004):** OrderIntent + Position + exposure HAMMASI **bitta Account aggregat ichida** → reconcile va exposure-check **bitta DB transaction**'da, cross-aggregate distributed transaction YO'Q. Bu ADR-004'ning eng katta persistence foydasi ("modular-monolith seam saqlanadi → cross-aggregate transaction yo'q").

> **PER-5:** Account = single-writer. MVP'da serial queue (actor) + optimistic version. Account mutation'lari atomik (single DB tx, single aggregate). Strategy↔Account hech qachon bir tx'da emas (ADR-002 seam). Postgres migration'da serial-queue → advisory lock bilan almashtiriladi (interface bir xil).

---

## 9 — Stack: Postgres vs SQLite; Redis kerakmi?

### MVP profil (qaror drayveri)

| Omil | Qiymat | Ta'sir |
|------|--------|--------|
| Foydalanuvchi | 1 founder | Multi-process/concurrency past |
| Account | 1 MT5 demo (keyin 1 live) | Single-writer trivial |
| Strategy | 5-10 parallel (bitta account) | In-process, bitta DB |
| Deployment | Single host, single process | Network DB shart emas |
| Write volume | Order/reconcile/audit — past throughput | SQLite WAL yetadi |
| Durability talab | fsync (PER-1 write-ahead) | SQLite `synchronous=FULL` |

### SQLite (MVP) → Postgres (migration path)

| Mezon | SQLite (MVP) | Postgres (scale) | Qaror |
|-------|--------------|------------------|-------|
| Single-writer | Native (file lock) — Account serial actor bilan mos | Advisory lock | **SQLite MVP** |
| Transactional outbox | ✅ (bir xil DB tx) | ✅ | Ikkalasi |
| Write-ahead fsync (PER-1) | `synchronous=FULL` + WAL | fsync default | ✅ SQLite yetadi |
| Concurrency (multi-process) | Cheklangan (single-writer) | Yaxshi | Postgres'ga defer |
| Operatsion og'irlik | Nol (embedded fayl) | Server kerak | SQLite MVP'ga ideal |
| JSON (discovered_tickets, payload) | `json1` extension | jsonb native | Ikkalasi |
| Migration narxi | — | Schema interface-compatible | Repository pattern bilan past |

> **Qaror:** **SQLite MVP, Postgres migration path.** Persistence repository interface (Port-kabi) DB-agnostic bo'lib qoladi — SQLite→Postgres almashish Adapter darajasida (A-006'ning persistence analogi). Schema ANSI-mos; SQLite-specific (json1) Postgres jsonb'ga toza map bo'ladi.

### Redis kerakmi? → **YO'Q (defer)**

| Redis use-case | VektoriX'da kerakmi? | Sabab |
|----------------|----------------------|-------|
| Distributed lock (single-writer) | ❌ | Single-process actor yetadi (PER-5) |
| Cache (hot state) | ❌ | Aggregat snapshot allaqachon in-memory (single-process) |
| Pub/sub (event relay) | ❌ | Outbox + in-process relay yetadi (§6) |
| Rate limiting / dedup | ❌ | Idempotency key DB'da (ADR-004) |
| Session/queue | ❌ | In-memory queue (single-process) |

> **Verdikt:** Redis = **DEFER**. Hech bir MVP use-case uni talab qilmaydi. Distributed/multi-process bosqichda (multi-account, multi-host) qayta ko'riladi. Premature Redis = ortiqcha failure mode (yana bir "broker emas" truth manbai — ADR-003 ruhiga zid agar state'ni saqlasa).

---

## 10 — ADR compliance matrisi

| ADR | Persistence ta'siri | Buzilmaydimi? | VEK-3 carve-out/clarify |
|-----|---------------------|---------------|--------------------------|
| ADR-001 (yagona Core BC) | Persistence = infra, yangi BC EMAS | ✅ | — |
| ADR-002 (modular monolith) | Account-scoped tx; cross-module reach-in yo'q | ✅ | Single DB, schema per module |
| **ADR-003** (state-based, ES emas) | **Event store YO'Q; snapshot=current state; audit=outbox** | ✅ **qotiriladi** | Audit log ≠ event store (§1) |
| ADR-004 (OrderIntent durable) | Write-ahead SUBMIT_ATTEMPTED; key=PK | ✅ | PER-1, OL-1' durable (§3) |
| ADR-005 (strategy_instance_id) | OrderIntent/Position row'da tag | ✅ | Per-instance flat schema (§4) |
| ADR-006 (two-class risk) | peak_equity durable scalar; RAISE-only recovery | ✅ | §2/§7 ratchet gate |
| ADR-007 (duplicate-fill) | DiscoveredTickets VO embed; flatten carve-out | ✅ | PER-2 carve-out (§5) |

> **Nol ADR violation. Nol yangi Aggregate Root. Nol yangi Core BC.** Persistence layer mavjud domen qarorlarining durable proyeksiyasi.

### ADR-008 kerakmi? → **HA, additive infra ADR**

| Savol | Javob |
|-------|-------|
| Yangi Core aggregate/BC kiritadimi? | ❌ YO'Q (additive, infra-level) |
| Mavjud ADR'ni revision qiladimi? | ❌ YO'Q (ADR-003'ni qotiradi, clarify) |
| Yangi qaror muzlatadimi? | ✅ HA — stack (SQLite→PG), outbox, single-writer mexanizm, snapshot model |

> **🟢 TAVSIYA: ADR-008 yaratilsin** — *"Persistence substrate: SQLite-MVP→Postgres, transactional outbox audit, state-snapshot recovery, Account single-writer"*. Bu **infra-level additive ADR** (ADR-006/007 kabi "yangi aggregate/BC EMAS" pattern). U Core domenга teginmaydi; faqat ADR-003'ning storage manifestatsiyasini qotiradi. Format: Status/Context/Decision/Consequences/Alternatives (README'ga mos).

> ⚠️ **Review board flag:** Agar kelajakda persistence analizi **yangi Core aggregate** (masalan, alohida "AuditStore" yoki "EventLog" aggregat) yoki **yangi BC** talab qilsa — bu **CRITICAL FINDING** sifatida eskalatsiya qilinishi shart, jim kiritilmaydi. VEK-3'da bunday talab **topilmadi** — outbox = Account/Strategy aggregat'lariga embed (infra jadval), aggregat EMAS.

---

## Findings (review board format)

| Finding | Evidence | Architectural impact | ADR impact | Risk | Recommendation | Confidence | Needs-live? |
|---------|----------|----------------------|------------|------|----------------|------------|-------------|
| **Event Store KERAK EMAS** — lokal event log = phantom-truth reintroduction | ADR-003; phantom closure (I-010/I-011, AC-7); broker=truth (D-5) | State-based qotiriladi; snapshot=current-state; recovery=read+reconcile (replay yo'q) | ADR-003 **qotiriladi** (o'zgarmaydi) | 🔴 CRITICAL (agar ES kiritilsa) | Event store rad et; audit=append-only outbox | 🟢 HIGH | NO |
| **Audit log ≠ event store** — derived projection, recovery'da o'qilmaydi | ADR-003; MT-11; E-004 (legacy o'lik event jadval) | Bitta `audit_log`/`outbox` jadval; immutable append-only; truth EMAS | ADR-003 clarify | 🟡 MEDIUM | audit=forensic side-record; retention policy mumkin | 🟢 HIGH | NO |
| **Write-ahead SUBMIT_ATTEMPTED durability (PER-1)** — order_send'dan OLDIN commit | OL-1', ADR-004; F-A (UNKNOWN 2 flavor); F7 crash | Persistence eng kritik invariant; idem_tag persist | ADR-004 **durable manifestation** | 🔴 CRITICAL | fsync (synchronous=FULL); write-ahead barrier majburiy | 🟢 HIGH | fsync semantics bench: borderline (Needs-bench, NO) |
| **OrderIntent = durable row, key=PK; 1→N via DiscoveredTickets VO** | ADR-004/007; F-D linkage | Bitta row, N ticket embed; bound_position_id selection | ADR-004/007 schema proyeksiyasi | 🟠 HIGH | DiscoveredTickets VO json embed (yangi jadval yo'q) | 🟢 HIGH | duplicate-fill real xulqi: **YES** (1 key→N MT5'da) |
| **Reconciliation atomik (RC-7) + dedup-flatten carve-out (PER-2)** | E1 RC-7; ADR-007 #3 (close=qaytarib bo'lmas) | Reconcile=1 tx all-or-nothing; flatten write-ahead RC-7'dan tashqari | ADR-007 carve-out clarify | 🟠 HIGH | interim discard; irreversible side-effect always write-ahead | 🟡 MEDIUM | CLOSE_UNKNOWN→ANOMALY 2-pass: **YES** |
| **Transactional outbox co-commit (PER-3, MT-11)** — audit≠alert | RR-1, MT-11; E-004 | State+event bir tx; alert relay at-least-once | ADR-003 clarify | 🟠 HIGH | outbox table; in-process relay; Redis/Kafka yo'q | 🟢 HIGH | NO |
| **Recovery: Capital (E1) BEFORE Lifecycle (E2) (PER-4)** | I-012/I-013; ADR-004/006; E-007 | Strategy resume faqat Capital reconciled+CONNECTED'dan keyin | ADR-006 (peak ratchet) | 🟠 HIGH | recovery sequence qotiriladi; I-017 gate | 🟢 HIGH | NO |
| **Account = single-writer (PER-5)** — serial actor + optimistic version | I-013/EM-3/RR-4; audit #6 (stale snapshot) | Per-Account serial queue (MVP); Account-scoped tx | ADR-002 seam | 🟠 HIGH | MVP: actor+version; Postgres: advisory lock | 🟢 HIGH | NO |
| **peak_equity durable RAISE-only recovery** | ADR-006; legacy #7 (dead drawdown circuit) | Durable scalar; restart max(persisted,current) | ADR-006 storage proyeksiyasi | 🔴 CRITICAL (capital preservation) | durable + CONNECTED gate; never reset | 🟢 HIGH | NO |
| **Stack = SQLite MVP → Postgres migration path** | Single founder/account/process; past write volume | Repository interface DB-agnostic (A-006 analog) | — (infra) | 🟢 LOW | SQLite WAL synchronous=FULL; PG defer | 🟢 HIGH | NO |
| **Redis KERAK EMAS (defer)** | Single-process; lock=actor; cache=in-mem; relay=outbox | Hech bir MVP use-case talab qilmaydi | — | 🟢 LOW | defer; premature=ortiqcha failure mode | 🟢 HIGH | NO |
| **ADR-008 (additive infra ADR) yaratilsin** | ADR-006/007 "yangi aggregate/BC EMAS" pattern | Stack/outbox/single-writer/snapshot muzlatadi; Core'ga teginmaydi | **YANGI ADR-008** (additive) | 🟡 MEDIUM | infra-level ADR; yangi BC/aggregat EMAS | 🟢 HIGH | NO |
| **⚠️ FLAG: yangi persistence aggregate/BC topilmadi** — agar kelajakda chiqsa CRITICAL | ADR-001/002 cheklov | Outbox = aggregat'ga embed jadval, aggregat EMAS | — | 🟡 MEDIUM | har yangi aggregate/BC talabini eskalatsiya qil | 🟢 HIGH | NO |
| **fsync/WAL durability haqiqiy kafolati** | PER-1 SQLite synchronous=FULL | Write-ahead barrier OS crash'da ushlanadimi | — | 🟡 MEDIUM | lokal SSD; synchronous=FULL; tarmoq disk yo'q | 🟡 MEDIUM | OS-crash fsync test: bench (NO) |

---

## 🔴 Live-validation backlog (VEK-5 demo connection'dan keyin)

Bular **persistence kontraktini o'zgartirmaydi** — faqat real broker xulqini tasdiqlaydi (VEK-2 pattern: live confirmation kontraktni emas, qiymatlarni tasdiqlaydi):

| # | Band | Nega live kerak | Persistence ta'siri |
|---|------|------------------|---------------------|
| LV-1 | 1 key → N real fill (duplicate) haqiqatan bo'ladimi va qanday timing | DiscoveredTickets VO + FILLED_DEDUPED selection (ADR-007) real timing'ga bog'liq | Schema bor; selection rule (earliest deal ts) tasdiqlanadi |
| LV-2 | CLOSE_UNKNOWN → ANOMALY → 2-pass re-resolve real xulqi | RC-7 carve-out (PER-2) | Carve-out durability tasdiqlanadi |
| LV-3 | order_send timeout aniq retcode (None vs TIMEOUT vs CONN) | UNKNOWN flavor → durable marker mapping (PER-1) | Marker mapping bor; aniq retcode tasdiqlanadi |
| LV-4 | ServerTimeWindow recovery key-lookup real xulqi | In-flight OrderIntent recovery (F-C, §7) | Window query bor; time-skew tasdiqlanadi |

> Boshqa barcha bandlar **hujjat darajasida qotirilgan** — single-process MVP'da fsync/WAL durability bench bilan (live emas) tekshiriladi.

---

## DoD holati

| DoD bandi | Holat | Qisqa |
|-----------|-------|-------|
| **(1) Event Store kerakmi?** | ✅ **YO'Q** | ADR-003 qotiriladi; lokal event log = phantom-truth; audit=outbox, ES emas (§1) |
| **(2) Snapshot strategiyasi** | ✅ | Current-state per aggregate; recovery=read+reconcile, replay yo'q; peak RAISE-only (§2) |
| **(3) UNKNOWN persistence** | ✅ | Write-ahead SUBMIT_ATTEMPTED + idem_tag order_send'dan oldin (OL-1', PER-1) (§3) |
| **(4) OrderIntent persistence** | ✅ | Durable, Account-owned, key=PK (ADR-004); DiscoveredTickets VO + FILLED_DEDUPED (ADR-007); strategy_instance_id (ADR-005) (§4) |
| **(5) Reconciliation persistence** | ✅ | Reconciliation Session atomik (RC-7); interim discard; dedup-flatten carve-out (PER-2) (§5) |
| **(6) Audit co-commit** | ✅ | Transactional outbox (RR-1, MT-11); audit≠alert; state+event 1 tx (PER-3) (§6) |
| **(7) Recovery path** | ✅ | Capital (E1) BEFORE Lifecycle (E2); CONNECTED+reconciled gate (PER-4) (§7) |
| **(8) Tx boundaries + single-writer** | ✅ | Account=single-writer; serial actor+optimistic version (MVP); Account-scoped tx (PER-5) (§8) |
| **(9) Stack: Postgres vs SQLite; Redis?** | ✅ | SQLite MVP → Postgres path; Redis defer (§9) |
| **(10) ADR compliance** | ✅ | Nol violation; nol yangi aggregate/BC; **ADR-008 (additive infra) tavsiya** (§10) |

> **Xulosa:** Persistence arxitekturasi **freeze-ga tayyor**. U yangi domen qaror chiqarmaydi — ADR-003 state-based modelining durable manifestatsiyasi. Beshta yangi persistence invariant (PER-1..5) mavjud ADR'lardan kelib chiqadi va ularni storage darajasida qotiradi. **ADR-008 (additive infra)** tavsiya qilinadi — yangi Core aggregate/BC EMAS. Toʻrt band live-validation backlog'da (kontraktni emas, qiymatlarni tasdiqlaydi). MVP stack: **SQLite WAL (synchronous=FULL) + transactional outbox + single-process Account actor**; Postgres/Redis = scale-time defer.

---
*Manba: VEK-1 (F-A…G) + VEK-2 (BP-1..8) + ADR-001..007 + 09/12/15. Kod yozilmadi. Adversarial review board.*
