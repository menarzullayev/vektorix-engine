# VEK-7 — Build / Deploy Strategy (MVP)

**Loyiha:** VektoriX · **Phase:** P0 · **Linear:** VEK-7 · **Status:** DRAFT v1 (2026-06-21)
**Cheklov:** Kod yo'q. Adversarial review board.

**Asos:** [VEK-1 MT5 Capability Audit](VEK-1_MT5_CAPABILITY_AUDIT.md) (F-A…F-G), [VEK-2 BrokerPort Validation](VEK-2_BrokerPort_Validation.md) (BP-1..8), [12_ARCHITECTURE](../12_ARCHITECTURE.md), [09_DOMAIN_MODEL](../09_DOMAIN_MODEL.md), ADR-001..007, [15_IMPLEMENTATION_PLAN](../15_IMPLEMENTATION_PLAN.md) (Track A/B/C).

> VEK-7 = build/deploy **kontrakti** (P0 freeze). U "qanday yoziladi / qanday tekshiriladi / qanday tarqatiladi / qanday tiklanadi"ni belgilaydi — **lekin kod emas**. Markaziy savol: *State-based + broker-authoritative model (ADR-003) deploy/CI/rollback/DR'ni qanday soddalashtiradi va qaerda u MVP riskini yashiradi?* Review board har bandni "bu yangi aggregat/BC/ADR-o'zgarishini majburlaydimi?" gate'idan o'tkazadi — agar ha bo'lsa, u CRITICAL FINDING (jim kiritilmaydi).

---

## 0. Build/deploy invariantlari (domen modelidan kelib chiqadi)

VektoriX build/deploy modeli **domen qarorlaridan** kelib chiqadi, aksincha emas. Quyidagilar build/deploy bo'ylab majburiy:

| # | Build/Deploy invariant | Manba |
|---|------------------------|-------|
| BD-1 | **Broker = authoritative truth.** Build artefakti broker truth'ni hech qachon o'zgartirmaydi; deploy/rollback faqat *processni* almashtiradi, *trading state*'ni emas. | ADR-003, D-5 |
| BD-2 | **State-based, ES yo'q.** Rollback = prior process + DB-state + **broker reconcile** (event replay YO'Q). | ADR-003 |
| BD-3 | **UNKNOWN hech qachon yashirilmaydi.** Deploy/restart UNKNOWN OrderIntent'ni yo'qotmaydi (durable, ADR-004) — startup reconcile uni hal qiladi. | ADR-004, VEK-2 BP-2/BP-3 |
| BD-4 | **Monitoring ≠ enforcement.** Observability stack (loglar, alert, /status) **read-path** — u enforcement (Risk/ConnectionState gate)'ni almashtirmaydi. Observability o'lsa, enforcement davom etadi. | 12_ARCH, E5 MT-10 |
| BD-5 | **Human Override broker truth'ni buzmaydi.** Deploy bilan kelgan migration/rollback override ledger (Command Ledger, nonce/sequence)ni buzmaydi. | ADR-004, E5 TC-6 |
| BD-6 | **Yangi aggregat/BC yo'q gate.** CI **arch-fitness** test ADR-001..007'ni majburlaydi (Track C Architectural AC mashinada). | 15_PLAN Track C |
| BD-7 | **SimBroker = bir xil BrokerPort.** CI MT5'siz ishlaydi (A-006 build-time isboti, legacy E-008 yopilishi). | VEK-2 BP-8, A-006 |

---

## 1. Local development

### 1.1 Repo strukturasi — modular monolith (ADR-002)

Build-layout domen seam'ini **fizik papka chegarasi** sifatida kodlaydi. Cross-module reach-in (ADR-002 seam buzilishi) import-darajasida ushlanadi.

```
vektorix/
├─ core/                         # Trading Lifecycle Context (ADR-001) — bitta deploy
│   ├─ strategy/                 # STRATEGY moduli (Strategy Instance AR, lifecycle SM, RunResult)
│   ├─ capital/                  # CAPITAL moduli (Account AR, Position, OrderIntent,
│   │                            #   ConnectionState, Reconciliation, Exposure, peak_equity, CommandLedger)
│   ├─ shared_kernel/            # umumiy VO: Money·Instrument·Price·Quantity·Signal·RiskDecision·Timestamp
│   ├─ risk/                     # Risk Policy (Domain Service, stateless) — SEAM
│   └─ execution/                # Execution (Application Layer) — SEAM
├─ ports/                        # BrokerPort · MarketDataPort · NotificationPort · ClockPort (Core belgilaydi)
├─ adapters/
│   ├─ sim_broker/               # SimBrokerAdapter (in-memory, backtest + CI) — A-006
│   ├─ mt5/                      # MT5Adapter (ACL, broker tili Core'ga sizmaydi)
│   ├─ market_data/              # historical + live data adapter
│   └─ persistence/              # relational repo + transactional outbox (RR-1)
├─ monitoring/                   # Supporting BC (projection-only): Telegram, alert, audit, /status
├─ app/                          # composition root (adapter wiring: backtest/paper/live)
├─ migrations/                   # reversible relational migrations
└─ tests/
    ├─ unit/  integration/  arch_fitness/  failure_path/
```

**Seam qoidalari (build-time majburlanadi):**

| Qoida | Mexanizm |
|-------|----------|
| `strategy/` ↔ `capital/` to'g'ridan-to'g'ri aggregat import YO'Q | arch-fitness import-graph test (1.4) |
| Modullar faqat `risk/` (service) + `execution/` (app layer) + `shared_kernel/` orqali | seam allow-list |
| `core/` → `adapters/` import YO'Q (faqat `ports/` orqali) | dependency-direction test (hexagonal) |
| `monitoring/` → Core write-path YO'Q (faqat event subscribe + Command surface) | arch-fitness: monitoring projection-only |

### 1.2 Til/stack (P0 freeze)

| Element | Qaror | Sabab |
|---------|-------|-------|
| Til | **Python** | MT5 paketi (MetaTrader5) Python; strategiya interfeysi `on_bar`/`on_tick` (DL-019) |
| Package manager / lock | Pinned lockfile (deterministik build) | reproducible CI; live=dev parity |
| Type | mypy (strict mode core'da) | seam tiplari (Signal/RiskDecision/Fill) shartnoma sifatida |
| Lint/format | ruff | yagona, tez |
| Test | pytest (+ SimBroker fixtures) | failure-path AC'lar (Track C) |
| Persistence (lokal dev) | relational (3.1 qaror) | state-based aggregat durability |

### 1.3 SimBroker-first ish oqimi (A-006 amalda)

> **Eng muhim build qarori:** Developer va CI hech qachon MT5'ga muhtoj emas. Barcha domen/lifecycle/risk/reconcile/execution logikasi **SimBrokerAdapter** orqali sinaladi (bir xil `BrokerPort`, VEK-2). MT5Adapter faqat ACL-darajasida (P2) va live smoke-test'da (VEK-5) ishtirok etadi.

```
DEV LOOP:   strategy/ + capital/ kodi  →  SimBrokerAdapter  →  pytest (offline, MT5'siz)
LIVE PROOF: bir xil core  →  MT5Adapter  →  Founder demo (VEK-5, manual smoke)
```

Bu legacy E-008 ("backtest=live yolg'on edi")ni **build-time'da** yopadi: SimBroker va MT5 bir xil Port'ni implement qilmasa, CI yiqiladi.

### 1.4 SimBroker'ning failure-injection mas'uliyati (build kontrakti)

SimBroker faqat happy-path emas — **VEK-1/VEK-2 failure semantikasini** in-memory takrorlashi SHART, aks holda failure-path AC'lar (Track C) sinab bo'lmaydi:

| SimBroker majburiy injektsiyasi | Tekshiradigan AC | Manba |
|----------------------------------|------------------|-------|
| `submit → UNKNOWN(NO_DISPATCH)` va `UNKNOWN(TIMEOUT/CONNECTION)` | UNKNOWN ikki flavor handling | VEK-2 BP-2, F-A |
| `list_positions → None` (UNREACHABLE) vs `()` (FLAT) | anti-phantom-closure (I-010/I-011) | VEK-2 BP-1, F-D |
| `DONE_PARTIAL` (volume < requested) | PARTIALLY_FILLED | VEK-1 F-G |
| 1 key → 2 ticket (duplicate fill) | FILLED_DEDUPED + selection | ADR-007 |
| `INVALID_FILL(10030)` → filling renegotiate | filling-mode negotiation | VEK-1 F-F |
| server-time window deal feed (cursor yo'q) | ServerTimeWindow reconcile | VEK-1 F-C |
| crash mid-submit (durable SUBMIT_ATTEMPTED bor, result yo'q) | write-ahead recovery | ADR-004 |

> ⚠️ **Finding (pastda BD-F2):** SimBroker = test-double, lekin u **broker semantikasining spetsifikatsiyasi**. Agar SimBroker MT5'dan soddaroq (faqat happy-path) bo'lsa, "backtest=live" da'vosi yana yolg'on bo'ladi (legacy sinfining qaytishi). SimBroker fidelity = MVP build riski.

---

## 2. CI/CD

### 2.1 CI pipeline (har PR / push)

```
┌─ 1. LINT ────────────► ruff (format + lint)                    [tez, fail-fast]
├─ 2. TYPE ────────────► mypy --strict (core/ + ports/)          [seam shartnomasi]
├─ 3. UNIT ────────────► pytest tests/unit  (SimBroker)          [domen logika]
├─ 4. FAILURE-PATH ────► pytest tests/failure_path (SimBroker injection, 1.4)
│                          ▲ legacy gap'lar qaytmaydi (phantom closure, double-exec, silent circuit)
├─ 5. ARCH-FITNESS ────► pytest tests/arch_fitness               [Track C Architectural AC]
│                          ├─ no cross-module reach-in (strategy↔capital)
│                          ├─ hexagonal dependency direction (core ↛ adapters)
│                          ├─ monitoring = projection-only (no Core write-path)
│                          └─ "NO NEW AGGREGATE/BC" gate (2.2)
├─ 6. MIGRATION ───────► up→down→up reversibility (ephemeral DB) [3 bilan bog'liq]
└─ 7. (deferred) MT5 smoke ── manual, VEK-5 demo, CI'da EMAS     [Needs-live]
```

**Kritik xususiyat:** **CI'da MT5 YO'Q.** Steps 1-6 to'liq offline (SimBroker + ephemeral relational DB). MT5 terminal headless CI'da ishlamaydi (GUI/IPC, secrets, broker rate-limit) → live smoke alohida manual gate (VEK-5).

### 2.2 ARCH-FITNESS — "NO NEW AGGREGATE/BC" gate (Track C, mashinada)

Bu VEK-7'ning eng yangi hissasi: **Track C Architectural AC**ni odam-reviewdan **avtomatlashtirilgan CI gate**ga ko'chirish. ADR-001..007 jim buzilishini bloklaydi.

| Gate | Tekshiruv (statik/structural) | Buzilsa |
|------|-------------------------------|---------|
| AR allow-list | Faqat 2 Aggregate Root: `StrategyInstance`, `Account`. Yangi AR-belgi (yangi root + repository + lifecycle) → fail | ADR-001/002 buzildi → CI RED → CRITICAL FINDING flag |
| BC allow-list | Faqat 1 Core BC + 3 supporting/generic (`market_data`, `provider`, `monitoring`). Yangi top-level context paketi → fail | ADR-001 |
| OrderIntent joylashuvi | `OrderIntent` `capital/` ichida Entity (Account-owned), alohida root/repo EMAS | ADR-004 |
| peak_equity durability | `peak_equity` durable Account attribute (persistence schema'da bor) | ADR-006 |
| Event = audit, ES emas | Aggregat holati event'lardan rebuild qilinmaydi (no `apply(event)` reconstruction; no event-store repo) | ADR-003 |
| Command Ledger | nonce+sequence Account-owned durable | ADR-004/E5 TC-6 |

> Bu test **strukturani** majburlaydi (import-graph, klass-belgilari, schema mavjudligi), semantikani emas — semantik buzilishlar review board + failure-path testlarda ushlanadi. Test mukammal emas, lekin "jim yangi AR" sinfini bloklaydi.

### 2.3 CD / promotion (MVP)

| Bosqich | Mexanizm | Eslatma |
|---------|----------|---------|
| Build artefakt | pinned-lock image/bundle (deterministik) | bitta artefakt backtest/paper/live'ga (faqat adapter wiring + config farq qiladi — A-006) |
| Deploy target | bitta monolith process (deploy topology, §5) | MVP: blue/green/canary YO'Q (single founder, bitta account) |
| Promotion gate | manual (founder) + green CI | DL-008 (PAPER→LIVE) = **domen** gate (state machine), CD gate EMAS — adashtirilmasin |

> ⚠️ **Adashtirmaslik (Finding BD-F5):** "promotion to live" ikki xil ma'noga ega: (a) **kod promotion** (CD: yangi build deploy) va (b) **strategiya promotion** (domen: PAPER_COMPLETE→LIVE, I-002, inson tasdig'i). Bular **alohida**. CD strategiyani live qilmaydi; CD faqat *processni* yangilaydi. Strategiya lifecycle DB-state'da, build artefaktida emas. Bu chalkashlik legacy "deploy = go-live" antipattern'iga olib boradi.

---

## 3. Migration strategiyasi (relational, reversible)

### 3.1 Persistence qarori (TASK-003)

| Savol | Qaror (P0 freeze) | Sabab |
|-------|-------------------|-------|
| Engine | **Relational** (Postgres prod; SQLite dev/CI maqbul, lekin transactional-outbox + single-writer semantikasi bir xil bo'lishi shart) | state-based aggregat (ADR-003); transactional outbox (RR-1) |
| Migration uslubi | **Forward + reversible (up/down)** har migration | rollback strategiyasi (§4) DB qismi |
| Schema egasi | Account: `OrderIntent[] · Position[] · ExposureLedger · peak_equity(DrawdownHWM) · CommandLedger`; StrategyInstance: state·params·RunResult[]; audit outbox | 15_PLAN Track A |

> 🟡 **Needs-live=NO, lekin VEK-5 bilan bog'liq:** SQLite vs Postgres yakuniy tanlovi single-writer concurrency (TASK-007) mexanizmiga bog'liq — single-process serialized-tx bo'lsa SQLite MVP'da yetarli; lekin **outbox + durable monotone peak** ikkalasi ham SQLite'da ishlaydi. Bu deploy-topology (§5) bilan birga muzlatiladi.

### 3.2 Migration qoidalari (build kontrakti)

| # | Qoida | Sabab |
|---|-------|-------|
| MG-1 | Har migration **reversible** (down skripti bor) yoki eksplitsit "irreversible" deb belgilangan + sabab | rollback (§4) |
| MG-2 | Migration **expand→contract** (additive-first): yangi ustun/jadval qo'shish → kod o'qishga o'tadi → eski olib tashlanadi (alohida deploy) | zero-downtime emas, lekin **rollback-safe** (prior kod yangi schema'da o'qiy oladi) |
| MG-3 | Migration **broker truth'ga tegmaydi** — u faqat lokal projection/durable-state schema'sini o'zgartiradi (BD-1) | ADR-003 |
| MG-4 | `peak_equity`, `OrderIntent`, `CommandLedger` migratsiyalari **destructive emas** (drawdown HWM monotonligi, in-flight intent, override ledger yo'qolmaydi) | ADR-004/006, BD-3/BD-5 |
| MG-5 | CI step-6 har migration uchun `up→down→up` (ephemeral DB) testi | reversibility isboti |

> ⚠️ **Finding BD-F4:** MG-2 (expand→contract) **majburiy**, chunki rollback (§4) prior-process'ni qayta tiklaydi — prior kod **yangi (oldinga ketgan) schema**ni ko'radi. Agar migration contract-first (ustun o'chirish) bo'lsa, prior kod o'qiy olmaydi → rollback iloji yo'q. Bu state-based modelda real MVP riski (event-replay yo'q, demak "schema bilan birga state'ni qayta qurish" imkoni yo'q).

---

## 4. Rollback strategiyasi

### 4.1 Asosiy printsip — rollback = prior process + broker reconcile (BD-2)

State-based + broker-authoritative model rollback'ni **soddalashtiradi**: tiklanadigan trading-state lokal artefaktda emas — u **brokerda**. Demak:

```
ROLLBACK =  (1) prior build artefaktni qayta deploy
            (2) [agar schema o'zgargan bo'lsa] migration DOWN (MG-1, reversible)
            (3) startup → ConnectionState: DISCONNECTED → RECONNECTING → RECONCILING
            (4) RECONCILING: broker truth bilan lokal projection reconcile (E1 Story 2)
            (5) UNKNOWN OrderIntent'lar → ServerTimeWindow + key lookup (VEK-2 BP-3)
            (6) CONSISTENT → CONNECTED → trading resume
            (7) ANOMALY → HALT + human alert (auto-resume YO'Q)
```

> **Kalit:** Rollback **trading-state'ni qayta qurmaydi** — u reconcile orqali brokerdan **qaytadan o'qiydi**. Event-replay (ES) bo'lmagani uchun "event log version mismatch" sinfi yo'q (ADR-003 dividendi).

### 4.2 Rollback matritsasi

| Stsenariy | Rollback harakati | Trading-state taqdiri |
|-----------|-------------------|------------------------|
| Faqat kod regressiyasi (schema bir xil) | prior artefakt deploy → restart → reconcile | broker truth'dan tiklanadi |
| Kod + additive schema (expand) | prior artefakt; schema DOWN ixtiyoriy (MG-2 prior kod yangi schema'da o'qiy oladi) | tiklanadi |
| Kod + destructive schema | migration DOWN (MG-1) → prior artefakt → reconcile | DB-state reversible bo'lsa tiklanadi |
| Crash mid-submit (deploy paytida) | restart → durable SUBMIT_ATTEMPTED → UNKNOWN → reconcile lookup | ADR-004 (ghost/phantom yo'q) |
| peak_equity/CommandLedger schema noto'g'ri | DOWN MG-4 (destructive emas) → durable HWM/ledger saqlanadi | drawdown circuit reset BO'LMAYDI (ADR-006) |

### 4.3 Rollback'ning irreducible chegarasi (halol)

| Chegara | Sabab | Status |
|---------|-------|--------|
| Yuborilgan order/close = qaytarib bo'lmas broker side-effect | broker truth (ADR-007: "yuborilgan close qaytarib bo'lmaydi") | rollback brokerda bajarilgan trade'ni QAYTARMAYDI — reconcile uni adopt qiladi |
| UNKNOWN deploy oynasida | non-idempotent MT5 (VEK-1) | rollback'dan keyin RECONCILING hal qiladi, resubmit YO'Q (BP-3) |
| Drawdown HWM (agar durable bo'lmasa) | broker equity time-series bermaydi (ADR-006) | shuning uchun MG-4 destructive emas — bu rollback-safety'ning sharti |

> ⚠️ **Finding BD-F3:** Rollback **kapitalni xavfsiz qiladi, lekin trade'ni qaytarmaydi.** Bu to'g'ri (broker = truth), lekin operatorga aniq aytilishi kerak: "rollback ≠ undo". Restart paytida ochiq pozitsiyalar **broker-side SL/TP** bilan himoyalangan (E1, server-side stops mandatory) — bu rollback/deploy oynasi davomida kapital himoyasining yagona ishonchli qatlami.

---

## 5. Deployment topologiyasi (MVP)

### 5.1 MVP topologiya — single monolith

```
┌──────────────────────────────────────────────────────────────┐
│  HOST (Windows yoki Linux+wine)                                │
│                                                                │
│   ┌────────────────────────┐      ┌─────────────────────────┐ │
│   │ VektoriX monolith       │ IPC  │ MT5 terminal             │ │
│   │ (1 process)             │◄────►│ (broker'ga ulanish)      │ │
│   │  core + adapters +      │      │  ← Exness/XM demo        │ │
│   │  monitoring + scheduler │      └─────────────────────────┘ │
│   └──────────┬─────────────┘                                   │
│              │ relational                                       │
│      ┌───────▼────────┐         ┌──────────────┐               │
│      │  DB (Postgres/  │         │ Telegram     │ (egress only,  │
│      │  SQLite)        │         │ (monitoring) │  control in)   │
│      └────────────────┘         └──────────────┘               │
└──────────────────────────────────────────────────────────────┘
```

| Komponent | Soni (MVP) | Eslatma |
|-----------|-----------|---------|
| VektoriX process | **1** (modular monolith, ADR-002) | backtest/paper/live = bir xil binar, config-driven adapter wiring (A-006) |
| MT5 terminal | 1 / account | MT5 Python paketi terminal IPC orqali ishlaydi (VEK-1) |
| DB | 1 | state-based durability |
| Monitoring (Telegram) | egress + control-ingress | supporting BC, projection-only |

### 5.2 OS qarori — MT5 host

| Variant | Holat | Sabab |
|---------|-------|-------|
| **Windows host** | ✅ MVP default (eng past risk) | MT5 native Windows; Python paketi rasmiy qo'llab-quvvatlash |
| **Linux + wine** | 🟡 mumkin, lekin **Needs-live tasdiqlash** | MT5 terminal wine'da ishlaydi (community), lekin IPC barqarorligi/timeout xulqi (VEK-1 F-A) wine'da farq qilishi mumkin |
| Core (non-MT5) Linux'da | ✅ | Core/SimBroker/CI sof Python — har OS'da; faqat **MT5Adapter** OS-bog'liq |

> ⚠️ **Finding BD-F6 (Needs-live=YES):** Linux+wine'da MT5 IPC `order_send` timeout/disconnect xulqi (VEK-1 F-A: None vs TIMEOUT/CONNECTION ajratish) Windows bilan **bir xil bo'lishi tasdiqlanmagan**. UNKNOWN klassifikatsiyasi (BP-2) ana shu farqqa bog'liq. MVP default = **Windows** (riskni nolga tushiradi); Linux+wine VEK-5 live-validation backlog'iga.

### 5.3 Process model invariantlari

| # | Invariant | Sabab |
|---|-----------|-------|
| DP-1 | Account = **single-writer** (TASK-007: lock/actor/serialized-tx) — MVP single-process bu invariantni tabiiy qondiradi | I-013/EM-3/RR-4 |
| DP-2 | Ikki VektoriX process bir xil Account'ga yozmaydi (split-brain → double-exec) | DP-1 |
| DP-3 | Bir MT5 terminal = bir Account (ConnectionState per Account) | 09 O-1, I-015 |
| DP-4 | Scheduler/heartbeat (ConnectionState, §6) process ichida — tashqi cron'ga bog'liq emas (liveness Core-anchored, MT-10) | E5 MT-10 |

> ⚠️ **Finding BD-F1 (CRITICAL-darajada muhim, lekin MVP'da single-process bilan yopiq):** Single-writer (DP-1/DP-2) deploy-topology bilan **chambarchas**. MVP single-process buni bepul beradi. Lekin **deploy oynasi** (eski process hali tirik + yangi process ko'tarildi) qisqa **two-writer** holatini yaratishi mumkin → double-execution oynasi. **Mitigatsiya:** deploy = **stop-then-start** (rolling EMAS) MVP'da; yangi process eski to'liq to'xtaganidan keyin ko'tariladi. Bu MVP riski — keyinroq leasing/lock kerak bo'ladi (scale'da).

---

## 6. Observability talablari

> **Printsip (BD-4):** observability = **read-path** (enforcement EMAS). Loglar/alert/metrics o'lsa, Risk gate + ConnectionState gate + reconcile davom etadi. Monitoring "silent failure"ni ko'rsatadi, lekin "enforce" qilmaydi.

### 6.1 Talablar matritsasi

| Talab | Mazmun | Manba | MVP? |
|-------|--------|-------|------|
| **Structured logs** | JSON, correlation-id (intent key / position_id / strategy_instance_id), level, broker-time + UTC ikkalasi | E1 Clock, VEK-1 F-C | ✅ MVP |
| **Audit trail** | Har lifecycle transition (kim/qachon/sabab, I-007), Human Override (nonce/user, BD-5), reconcile resolution — transactional outbox bilan co-commit (RR-1, audit≠alert) | PP-007, ADR-003, E5 MT-11 | ✅ MVP |
| **Domain Event stream** | 15_PLAN event catalog (Signal/Order/Position/Risk/Connection/Lifecycle/Circuit/Override) | ADR-003 | ✅ MVP |
| **Circuit-transition events (MT-8)** | DailyLoss/Drawdown CircuitOpened/Closed/Rearmed — cap-crossing (per-signal RiskHalted EMAS) | E5 MT-8, ADR-006 | ✅ MVP (silent-circuit oldini olish) |
| **ConnectionState visibility** | 5 holat (CONNECTED/DEGRADED/RECONCILING/RECONNECTING/DISCONNECTED) + UNKNOWN/stale ko'rinishi; /status cause bo'yicha decomposed (MT-2) | E1, E5 MT-2/MT-8 | ✅ MVP |
| **Health/readiness** | health=process tirik; readiness=**CONNECTED + reconciled** (faqat shunda trading-ready) | E1 "Connected≠Reconciled" | ✅ MVP |
| **Liveness independence** | Core-anchored dead-man's-switch (monitoring o'lsa ham Core enforcement davom etadi) | E5 MT-10 | ✅ MVP |
| Metrics/dashboard (Prometheus va h.k.) | latency, reconcile davomiyligi, UNKNOWN soni | — | 🟡 DEFER (loglar/event MVP'da yetarli) |

### 6.2 Health vs Readiness — kritik farq (state-based dividend)

```
HEALTH (liveness):    process javob beradimi?            → restart trigger
READINESS (trading):  ConnectionState == CONNECTED       → trading-ready
                      && reconcile CONSISTENT
                      && Risk circuit ochiq emas
```

> ⚠️ **Finding BD-F7:** Naive deploy-orchestrator "health OK → ready → traffic" deydi. VektoriX'da **health ≠ trading-ready**: process tirik bo'lishi mumkin, lekin RECONCILING (lokal projection ishonchsiz, trading HALTED — E1). Readiness probe **ConnectionState + reconcile outcome**'ni o'qishi SHART, aks holda deploy "ready" deb e'lon qiladi va reconcile tugamasdan trading boshlanadi → phantom-closure sinfi qaytadi. Bu monitoring/orchestration **enforcement gate'ni almashtirishi** xavfi (BD-4 buzilishi). Mitigatsiya: readiness = Core'ning ConnectionState'idan o'qiladi, mustaqil heuristика EMAS.

---

## 7. Disaster Recovery (DR) farazlari

### 7.1 DR modeli — restore DB + reconcile (BD-1/BD-2)

```
DR =  (1) host/process yo'qoldi (crash, disk, OS)
      (2) DB backup'dan restore (durable state: OrderIntent, peak_equity, CommandLedger, lifecycle)
      (3) prior/current artefakt deploy
      (4) startup → RECONCILING → broker truth bilan reconcile (E1 Story 2)
      (5) lokal projection brokerdan qayta tiklanadi; durable-local (peak_equity) DB'dan
      (6) CONSISTENT → resume; ANOMALY → HALT + human
```

| DR komponenti | Manba-of-truth tiklanishi | Eslatma |
|---------------|---------------------------|---------|
| Positions / exposure / balance / equity / margin | **broker** (reconcile) | DB yo'qolsa ham brokerdan tiklanadi (ADR-003) |
| OrderIntent (in-flight, UNKNOWN) | **DB durable** + broker reconcile | DB yo'qolsa → in-flight intent yo'qoladi → reconcile Case A (discovered position, ADOPT) bilan ushlanadi |
| **Drawdown HWM (peak_equity)** | **faqat DB durable** (broker bermaydi) | ⚠️ kritik (pastda) |
| CommandLedger (Override nonce/seq) | **DB durable** | replay-protection; DB yo'qolsa nonce uniqueness zaiflashadi |
| Lifecycle/RunResult | **DB durable** | broker bilmaydi (domen state) |

### 7.2 Outage davomida kapital himoyasi

> **Asosiy faraz (E1, server-side stops mandatory):** Outage/DR oynasi davomida ochiq pozitsiyalar **broker-side SL/TP** bilan himoyalangan. VektoriX o'lsa ham broker stop'larni bajaradi. Bu DR'ning kapital-himoya yadrosidir.

```
VektoriX DOWN  →  ochiq pozitsiyalar broker'da SL/TP bilan himoyalangan
              →  recover → RECONCILING → SL urilganini reconcile aniqlaydi (Case B, ishonchli snapshot)
              →  phantom-closure YO'Q (I-010/I-011)
```

### 7.3 DR farazlari va chegaralari

| # | DR faraz | Status | Risk |
|---|----------|--------|------|
| DR-1 | Broker = truth → positions/exposure DB yo'qolsa ham tiklanadi | ✅ ADR-003 dividend | LOW |
| DR-2 | Ochiq pozitsiyalar server-side stops bilan himoyalangan | ✅ E1 mandate | LOW (broker stop ishonchli) |
| DR-3 | **peak_equity faqat DB'da** — DB backup yo'qolsa, drawdown HWM yo'qoladi → circuit reset | ⚠️ **HIGH** | DB backup = drawdown-circuit yaxlitligining sharti |
| DR-4 | CommandLedger DB'da — yo'qolsa override replay-protection zaiflashadi | 🟡 MEDIUM | nonce server-minted (E5), lekin sequence DB-bog'liq |
| DR-5 | In-flight OrderIntent DB yo'qolsa → reconcile Case A (ADOPT, UNLINKED→human alert) | 🟡 MEDIUM | ghost yo'q (adopt), lekin strategiya-linkage qo'lda |

> ⚠️ **Finding BD-F8 (HIGH):** ADR-006 drawdown HWM'ni **durable local-authoritative** qildi — chunki broker equity time-series bermaydi. Bu DR'da to'g'ridan-to'g'ri talab tug'diradi: **DB backup'siz, drawdown circuit DR'dan keyin jim reset bo'ladi** (peak = current equity → drawdown=0). Bu aynan ADR-006 yopgan legacy #7 bo'shlig'i, endi DR konturida. **DR talab:** `peak_equity` (va CommandLedger) o'z ichiga olgan DB **muntazam backup** + restore mashqi MVP DoD qismi.

---

## 8. MVP risk vs deferred (xulosa)

| Concern | MVP RISK | DEFERRED | Sabab |
|---------|----------|----------|-------|
| SimBroker fidelity (failure injection) | ✅ MVP | — | "backtest=live" haqiqiyligi (BD-F2) |
| Single-writer / two-writer deploy oynasi | ✅ MVP (stop-then-start) | leasing/lock (scale) | double-exec oldini olish (BD-F1) |
| MG-2 expand→contract reversibility | ✅ MVP | — | rollback-safety (BD-F4) |
| DB backup (peak_equity/CommandLedger) | ✅ MVP | offsite/HA replica | drawdown circuit yaxlitligi (BD-F8) |
| Windows host (MT5) | ✅ MVP | Linux+wine | UNKNOWN klassifikatsiya barqarorligi (BD-F6) |
| Readiness=ConnectionState probe | ✅ MVP | — | phantom-closure oldini olish (BD-F7) |
| Blue/green/canary deploy | — | DEFER | single founder, bitta account |
| Metrics/dashboard (Prometheus) | — | DEFER | loglar+event MVP'da yetarli |
| Multi-host / HA / failover | — | DEFER | MVP single-process |
| Container orchestration (k8s) | — | DEFER | MT5 GUI/IPC k8s'ga mos emas; over-engineering |

---

## Findings (review board format)

| Finding | Evidence | Architectural impact | ADR impact | Risk | Recommendation | Confidence | Needs-live? |
|---------|----------|----------------------|------------|------|----------------|------------|-------------|
| **BD-F1** — Deploy oynasi (eski+yangi process) qisqa two-writer holati yaratadi → double-execution oynasi (non-idempotent MT5) | DP-1/DP-2; VEK-1 idempotency yo'q; 09 I-013 | Single-writer invariantni deploy-protokoliga bog'laydi; yangi aggregat/BC YO'Q | Yo'q (ADR-004 single-writer aniqlash) | **HIGH** | MVP: **stop-then-start** deploy (rolling EMAS); scale'da Account lease/lock | HIGH | NO |
| **BD-F2** — SimBroker MT5 failure semantikasini to'liq takrorlamasa, "backtest=live" yana yolg'on (legacy E-008 qaytadi) | VEK-2 BP-8; A-006; §1.4 jadval | SimBroker = broker-semantika spec'i (test-double emas faqat) | Yo'q (A-006 mustahkamlash) | **HIGH** | SimBroker §1.4 failure-injection ro'yxatini majburiy AC qil; arch-fitness CI'da | HIGH | comment truncation / timeout aniq qiymatlari: partial **YES** |
| **BD-F3** — Rollback ≠ undo: yuborilgan trade qaytmaydi; rollback faqat process+state, broker side-effect emas | ADR-007 ("close qaytarib bo'lmaydi"); §4.3 | Rollback semantikasi cheklangan; reconcile adopt qiladi | Yo'q (ADR-003/007 oqibati) | MEDIUM | Operator runbook'da "rollback ≠ undo" eksplitsit; pozitsiyalar server-side stops'da | HIGH | NO |
| **BD-F4** — Migration contract-first bo'lsa rollback iloji yo'q (prior kod yangi schema'ni o'qiy olmaydi; ES yo'q → state qayta qurib bo'lmaydi) | ADR-003 (ES yo'q); §3.2 MG-2 | Migration disiplinasini (expand→contract) majburlaydi | Yo'q (ADR-003 oqibati) | **HIGH** | MG-2 expand→contract majburiy; CI step-6 up→down→up | HIGH | NO |
| **BD-F5** — "Promotion" ikki ma'no: CD code-deploy vs domen PAPER→LIVE (I-002). Aralashtirsa "deploy=go-live" antipattern | DL-008; 09 I-002; ADR-003 (state DB'da) | Lifecycle state DB'da, artefaktda emas; CD strategiyani live qilmaydi | Yo'q | MEDIUM | CD pipeline'da "deploy ≠ strategy go-live"ni hujjatlashtir; lifecycle gate domen-darajada | HIGH | NO |
| **BD-F6** — Linux+wine'da MT5 IPC timeout/disconnect xulqi (None vs TIMEOUT/CONNECTION) Windows bilan bir xilligi tasdiqlanmagan → UNKNOWN klassifikatsiya riski | VEK-1 F-A; §5.2 | UNKNOWN taxonomy (BP-2) OS-bog'liq | Yo'q | MEDIUM | MVP default **Windows**; Linux+wine VEK-5 live-backlog | MED | **YES** |
| **BD-F7** — Readiness probe health bilan adashsa, RECONCILING'da "ready" deb trading boshlaydi → phantom-closure qaytadi; monitoring enforcement'ni almashtiradi (BD-4 buzilishi) | E1 "Connected≠Reconciled"; CS-1..5; §6.2 | Readiness = Core ConnectionState'dan; yangi aggregat YO'Q | Yo'q (E1 aniqlash) | **HIGH** | Readiness probe ConnectionState+reconcile outcome'ni o'qisin; mustaqil heuristика TAQIQ | HIGH | NO |
| **BD-F8** — peak_equity faqat DB durable (broker equity time-series bermaydi); DB backup yo'qolsa drawdown circuit DR'dan keyin jim reset (legacy #7 DR konturida) | ADR-006; §7.3 DR-3 | DB backup = drawdown-circuit yaxlitligining sharti | Yo'q (ADR-006 oqibati) | **HIGH** | `peak_equity`+CommandLedger DB **muntazam backup** + restore mashqi MVP DoD'ga | HIGH | NO |
| **BD-F9** — ARCH-FITNESS "no new aggregate/BC" gate strukturani majburlaydi, semantikani emas → ayyor buzilish o'tib ketishi mumkin | §2.2; 15_PLAN Track C | Track C AC mashinalashtirildi (to'liq emas) | Yo'q (ADR-001..007 himoya) | MEDIUM | Statik gate + review board + failure-path test birga; gate'ni "best-effort tripwire" deb hujjatlash | MED | NO |
| **BD-F10** — CI MT5'siz to'liq ishlay oladi (offline SimBroker), lekin live smoke (VEK-5) CI'da emas → live-only buglar (filling mode, comment truncate) CI'da ko'rinmaydi | §2.1 step-7; VEK-1 NEEDS-LIVE | CI/live gap eksplitsit; manual smoke gate kerak | Yo'q | MEDIUM | VEK-5 demo smoke-test = alohida manual gate (live-validation backlog) | HIGH | **YES** |

### Live-validation backlog (Needs-live=YES → VEK-5 demo)

| # | Tekshiruv | Bog'liq Finding |
|---|-----------|-----------------|
| LV-1 | Linux+wine MT5 IPC timeout xulqi (None vs TIMEOUT/CONNECTION) Windows bilan bir xilmi | BD-F6 |
| LV-2 | Target broker (Exness/XM) demo comment truncation / filling_modes (XAUUSD) | BD-F2, BD-F10 |
| LV-3 | order_send Python-side timeout uzunligi (deploy/restart oynasida UNKNOWN soni) | BD-F1, BD-F10 |
| LV-4 | Demo account netting vs hedging (order≈position farazi deploy/reconcile'ga ta'siri) | BD-F2 |

---

## DoD holati

| DoD bandi | Holat | Izoh |
|-----------|-------|------|
| Local development (Python; modular-monolith papkalar strategy/ capital/ shared_kernel/ + supporting; SimBroker CI'da MT5'siz) | ✅ | §1; repo-layout seam'ni fizik kodlaydi; SimBroker-first |
| CI/CD (ruff + mypy + pytest + SimBroker failure-path + ARCH-FITNESS reach-in + no-new-aggregate/BC gate — Track C AC mashinada) | ✅ | §2; CI MT5'siz; Track C Architectural AC avtomatlashtirildi |
| Migration strategiyasi (relational, reversible) | ✅ | §3; up/down reversible, expand→contract (MG-1..5), CI up→down→up |
| Rollback strategiyasi (state-based → prior + broker reconcile; DB rollback) | ✅ | §4; rollback ≠ undo (BD-F3); reconcile tiklaydi |
| Deployment topologiyasi (MVP single monolith + MT5 terminal + DB; Windows yoki Linux+wine) | ✅ | §5; Windows MVP default; single-writer/two-writer deploy oynasi (BD-F1) |
| Observability (structured logs, audit trail, circuit-transition MT-8, health/readiness) | ✅ | §6; health≠trading-ready (BD-F7); monitoring=read-path |
| Disaster-recovery farazlari (broker=truth → restore DB + reconcile; positions server-side stops) | ✅ | §7; DR-1..5; peak_equity DB backup kritik (BD-F8) |
| MVP risk vs deferred flag | ✅ | §8; 10 finding (BD-F1..10), 6 MVP-risk + 4 deferred, 2 Needs-live |
| Yangi aggregat / BC / ADR-o'zgarishi majburlanmadi | ✅ | ADR-001..007 faqat **aniqlandi**; no-new-aggregate/BC gate CI'da (§2.2) |

> **Build/deploy kontrakti FREEZE-ga tayyor.** ADR-001..007 o'zgarmadi (faqat aniqlandi). State-based + broker-authoritative model rollback/DR'ni soddalashtiradi (event-replay yo'q; broker = recovery source), lekin uchta nozik joyni ochadi: (1) deploy two-writer oynasi (BD-F1, stop-then-start bilan yopildi), (2) migration reversibility expand→contract'ga bog'liq (BD-F4), (3) durable peak_equity DB backup'siz drawdown circuit DR'da jim reset bo'ladi (BD-F8). Ikki band live-tasdiqlash kutadi (Linux+wine IPC BD-F6; live smoke BD-F10 → VEK-5).

---
*Manba: VEK-1/VEK-2 + ADR-001..007 + 12_ARCH + 15_PLAN (Track A/B/C). Kod yozilmadi. Adversarial review board.*
