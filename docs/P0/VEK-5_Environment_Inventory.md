# VEK-5 — Environment & Secrets Inventory

**Loyiha:** VektoriX · **Phase:** P0 · **Linear:** [VEK-5](https://linear.app/narzullayevme/issue/VEK-5) · **Status:** DRAFT v1 (2026-06-21)
**Cheklov:** Kod yo'q. Adversarial review board.

**Asos:** [VEK-1 MT5 Capability Audit](VEK-1_MT5_CAPABILITY_AUDIT.md) (F-A…F-G, 5 NEEDS-LIVE), [VEK-2 BrokerPort Validation](VEK-2_BrokerPort_Validation.md) (BP-1…BP-8), [12_ARCHITECTURE](../12_ARCHITECTURE.md), [09_DOMAIN_MODEL](../09_DOMAIN_MODEL.md), ADR-003/004/006/007, [15_IMPLEMENTATION_PLAN](../15_IMPLEMENTATION_PLAN.md) (P0 TASK-001..008), DL-019 (MVP = demo-only)

> VEK-5 = P0'ning **deployment/secrets/closure** bandi. U **yangi domen qaror chiqarmaydi** — u VEK-1/VEK-2 fakt'larini *ishga tushirish kontekstiga* (process topology, credentials, rotation, backup, live-smoke) o'rab beradi va **NEEDS-LIVE backlog**'ni bitta joyga muzlatadi. Bu hujjat freeze qilingach, P1+ konfiguratsiya taxminga emas, kontraktga asoslanadi.

---

## 0. Scope va non-goals

| Scope (VEK-5 ICHIDA) | Non-goal (boshqa hujjatda) |
|----------------------|----------------------------|
| MT5 deployment topology (IPC bridge: Windows / Linux+wine; Python co-located) | Persistence engine tanlovi (Postgres vs SQLite) → TASK-003 |
| demo/live separation (MVP=demo, DL-019; live = post-MVP gate) | BrokerPort kontrakt semantikasi → VEK-2 (FREEZE) |
| Secrets inventory + storage approach (env / secret manager) | Telegram command-ledger dizayni (nonce/sequence) → TASK-005/E5 |
| Rotation strategy (Azure key exposure → rotate) | Concurrency/single-writer mexanizmi → TASK-007 |
| Backup strategy (DB: Account state + audit/outbox) | Clock/DST infra → TASK-008 |
| Broker-specific assumptions (Exness/XM demo, XAUUSDm/GOLD, netting, filling) — NEEDS-LIVE | Risk parameter qiymatlari (policy numbers) |
| Live smoke-test prerequisites + consolidated **Live Validation Backlog** | Production code (har qanday) |

> **Anti-scope-creep (review board):** VEK-5 **environment** hujjati. U BrokerPort'ni qayta belgilamaydi va yangi state qo'shmaydi. Quyida bir necha **CRITICAL FINDING** bor (F5-2, F5-7) — ular yangi aggregat *taklif qilmaydi*, balki mavjud ADR-004 precedent ostida (Account-owned durable state) joylanadi.

---

## 1. Deployment topology — MT5 = local IPC bridge

MetaTrader5 Python paketi **tarmoq RPC emas** — u **o'sha mashinadagi** terminal jarayoni bilan local IPC (named pipe/shared memory) orqali gaplashadi. Demak `mt5.initialize()` deganda terminal **shu hostda ishlab turishi** shart. Bu VektoriX deployment topologiyasining markaziy cheklovi.

```
┌──────────────── DEPLOYMENT HOST (single box) ────────────────────────┐
│                                                                      │
│   ┌──────────────────────┐   local IPC    ┌──────────────────────┐   │
│   │ VektoriX process     │ ◄────────────► │ MT5 terminal         │   │
│   │  CORE (modular        │  (named pipe / │  (terminal64.exe)    │   │
│   │  monolith)            │   shared mem)  │  login → broker       │   │
│   │  + MT5Adapter (ACL)  │                │  (Exness/XM demo)     │   │
│   │  + DB (local file/PG) │                └──────────┬───────────┘   │
│   │  + Telegram I/O        │                           │ broker proto  │
│   └──────────────────────┘                           ▼               │
│           ▲ co-located (SHART)                  ┌──────────────┐      │
│           │                                     │ Broker server │      │
└───────────┼─────────────────────────────────────│ (authoritative│──────┘
            │                                     │   truth, D-5) │
       Telegram (out: alert/event; in: HumanOverride cmd)  └──────────────┘
```

> **Asosiy fakt:** Python process **terminal bilan bitta hostda** bo'lishi shart. "MT5'ni remote serverda, Core'ni boshqa joyda" — IPC chegarasi buni rad etadi (faqat custom socket bridge bilan, MVP scope'dan tashqari). Demak **Core + MT5Adapter + terminal = bitta deployment unit** (modular monolith ADR-002 bilan tabiiy mos: bitta deploy unit).

### 1.1 OS variantlar (deployment matrix)

| Variant | MT5 terminal | Python | Murakkablik | NEEDS-LIVE |
|---------|--------------|--------|-------------|-----------|
| **A — Windows native** | `terminal64.exe` native | Windows Python + `MetaTrader5` | Eng past (rasmiy qo'llab) | filling/netting (broker) |
| **B — Linux + Wine** | Wine ostida `terminal64.exe` | Linux Python `MetaTrader5` → Wine IPC bridge yoki Windows Python Wine ostida | O'rta-yuqori (Wine IPC mo'rt) | 🔴 IPC barqarorligi, timeout xulqi |
| **C — Windows VM/VPS** | VM ichida native | VM ichida co-located | O'rta (cost; lekin toza) | broker-specific |

> **Tavsiya (review board):** MVP **Variant A yoki C** (native Windows) — Wine IPC qatlami VEK-1'ning "None vs TIMEOUT" farqini **buzishi** mumkin (Wine RPC fail → `None` bo'lib ko'rinishi, lekin sabab broker emas, IPC). Variant B'ni tanlasak, VEK-1 F-A (UNKNOWN flavor) **deployment-darajada qayta tasdiqlanishi SHART** (NLV-08). Bu — F5-3.

### 1.2 Process lifecycle va co-location oqibatlari

| Oqibat | Asos | Ta'sir |
|--------|------|--------|
| Terminal **avval** ishga tushishi, keyin `initialize()` | VEK-1 (None=IPC fail) | Boot order: terminal → Python; aks holda `connect()` → ConnectionResult(fail) |
| Terminal crash = IPC yo'qoladi | VEK-1 F-A NO_DISPATCH | `positions_get` → `None` → UNREACHABLE (BP-1), FLAT EMAS → phantom closure oldini olish |
| Single host = single point of failure | topology | Founder-MVP uchun maqbul (R-006); HA post-MVP |
| **Process restart** = OrderIntent durable bo'lishi shart | ADR-004 (write-ahead), F7 | Restart-da DB'dan in-flight OrderIntent o'qiladi → reconcile (ghost yo'q) |
| Terminal **server time** ≠ host UTC | VEK-1 F-C | get_deals window broker-time'da (BP-3); host TZ noto'g'ri bo'lsa fresh deal o'tib ketadi |

---

## 2. Demo / Live separation (DL-019)

> **DL-019:** MVP = **demo only**. Live (real kapital) = **post-MVP, eksplitsit gate ortida**. Bu domen state machine (09) bilan ikki qatlamli majburlanadi: (1) Strategy lifecycle gate (BACKTEST_COMPLETE → PAPER → LIVE, I-002/I-003, DL-008), (2) **environment gate** (bu hujjat — `ENVIRONMENT` flag broker creds tabiatini boshqaradi).

```
ENVIRONMENT axis (deployment/credential)   ×   Strategy lifecycle axis (09 domain)
──────────────────────────────────────         ───────────────────────────────────
demo   →  demo broker login (Exness/XM demo)    IDEA→BACKTESTING→...→PAPER_TRADING→LIVE
live   →  live broker login (REAL capital)        (DL-008: faqat PAPER_COMPLETE→LIVE)

MVP = { ENVIRONMENT=demo } × { lifecycle up to LIVE-on-demo }
      → "LIVE" strategiya holatida ham, broker = DEMO account.
post-MVP gate = ENVIRONMENT=live (alohida, eksplitsit, audited).
```

> **🔴 CRITICAL nuance (F5-1):** Strategy lifecycle'dagi `LIVE` holati **≠** real-money `live` environment. MVP'da strategiya `LIVE` holatga yetishi mumkin, lekin u **demo broker account**'da ijro etiladi (`ENVIRONMENT=demo`). "Real kapital" faqat `ENVIRONMENT=live` + lifecycle `LIVE` **ikkalasi** bo'lganda yoqiladi. Bu ikki o'q chalkashtirilmasligi SHART — aks holda demo-da test qilingan strategiya bexosdan real pulga o'tadi. Environment gate **kod-darajada default=demo, fail-closed** bo'lishi kerak (P1 task).

| Separation qoidasi | Majburlash | ADR ta'siri |
|--------------------|-----------|-------------|
| `ENVIRONMENT` ∈ {demo, live}; default=**demo** | Config fail-closed (legacy `SCALP_ENV=dev` precedent) | Yangi ADR EMAS — config policy |
| `ENVIRONMENT=live` → eksplitsit human-confirmed flag + alohida creds | Deployment gate (post-MVP) | — |
| demo va live creds **hech qachon bir env faylda aralashmaydi** | Alohida `.env.demo` / vault path | — |
| Lifecycle `LIVE` + `ENVIRONMENT=demo` = ruxsat (MVP norma) | State machine 09 | I-002/I-003 saqlanadi |
| Lifecycle `LIVE` + `ENVIRONMENT=live` = post-MVP gate | DL-019 | — |

---

## 3. Secrets inventory

Legacy `legacy-trade/.env` (forensic manba) **aniq secret shaklini** beradi: `MT5_BROKER/LOGIN/PASSWORD/SERVER/PATH`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHANNEL_ID`, `TELEGRAM_ALLOWED_CHAT_IDS`, `SCALP_ENV`. VektoriX uni quyidagi **minimal, broker-account-scoped** ro'yxatga qisqartiradi (FRED/Ollama MVP scope'dan tashqari).

### 3.1 Secrets jadvali (FREEZE candidate)

| Secret | Tur | Maqsad | Sensitivity | Required? | Storage | Default | Domen bog'i |
|--------|-----|--------|-------------|-----------|---------|---------|-------------|
| `MT5_LOGIN` | int | Broker account raqami | 🟠 MEDIUM (account id) | ✅ YES | env/vault | — (fail-closed) | Account = Broker Account (O-1) |
| `MT5_PASSWORD` | secret str | Terminal login parol | 🔴 HIGH | ✅ YES | env/vault, `SecretStr` | — | Account auth |
| `MT5_SERVER` | str | Broker server nomi (masalan `Exness-MT5Trial`) | 🟡 LOW-MED | ✅ YES | env/vault | — | Provider binding (I-015) |
| `MT5_PATH` | path | `terminal64.exe` yo'li (co-location) | 🟢 LOW (host path) | ✅ YES | env | — | §1 IPC bridge |
| `MT5_BROKER` | str | Broker label (Exness/XM) | 🟢 LOW | ⚠️ default | env | `exness_demo` | broker-specific assumptions §6 |
| `TELEGRAM_BOT_TOKEN` | secret str | Monitoring + control kanali | 🔴 HIGH | ✅ (monitoring on) | env/vault, `SecretStr` | — | Monitoring & Control BC |
| `TELEGRAM_ADMIN_USER_ID` | int | **Authz** — kim HumanOverride yubora oladi (TC-6) | 🟠 MEDIUM | ✅ (control on) | env | — | E5 TC-6, command ledger |
| `DATABASE_URL` | conn str | Account/OrderIntent/audit durability | 🔴 HIGH (DB creds) | ✅ YES | env/vault, `SecretStr` | — | ADR-003/004 persistence |
| `ENVIRONMENT` | enum | demo \| live (§2 gate) | 🟢 LOW (lekin kritik semantik) | ✅ YES | env | **demo** (fail-closed) | DL-019, F5-1 |

> **Eslatma (legacy → VektoriX):** legacy `TELEGRAM_ALLOWED_CHAT_IDS` (ro'yxat) → VektoriX `TELEGRAM_ADMIN_USER_ID` (**sender user-id**, TC-6). Farq muhim: legacy *chat*'ni filtrlagan; E5 TC-6 **sender user-id**'ni autentifikatsiya qiladi (chat spoofing'ga chidamliroq). Bu — secrets emas, **authz config**.

### 3.2 Secret → domain authority mapping (review board talab)

| Secret guruhi | Authority darajasi | Buzilsa nima bo'ladi |
|---------------|--------------------|--------------------|
| `MT5_*` | **Broker truth chegarasi** (D-5) — bularsiz Account UNREACHABLE | connect() fail → barcha snapshot UNREACHABLE (BP-1), trade yo'q. Fail-closed = xavfsiz. |
| `TELEGRAM_ADMIN_USER_ID` | **Control authz** — Human Override gating | Noto'g'ri/yo'q → override **rad etiladi** (fail-closed). Yo'q bo'lsa control surface o'chiq. |
| `DATABASE_URL` | **Local-authoritative state** (OrderIntent, Drawdown HWM peak_equity) | Buzilsa: durable state yo'qoladi → restart-da Drawdown circuit reset xavfi (ADR-006 RF13) — **bu DB backup'ni CRITICAL qiladi** (§5). |
| `ENVIRONMENT` | **demo/live gate** | Noto'g'ri `live` → real pul. Default=demo, fail-closed (F5-1). |

### 3.3 Storage approach

```
NEVER committed:
  .gitignore ALLAQACHON qamraydi → .env, *.env (!*.env.example), secrets*.json,
  accounts.json, azure.json, *.session, *.key, *.pem, credentials*.json
  (tasdiqlandi: legacy-trade/.env → git check-ignore = IGNORED; tracked=0)

MVP storage = env vars (.env fayl, host-local, gitignored)
  + load-time fail-closed validation (legacy precedent: required=[MT5_LOGIN,
    PASSWORD, SERVER, PATH] yo'q bo'lsa RAISE)
  + SecretStr wrapping (parol/token log'da ko'rinmaydi — legacy precedent)

post-MVP / live = secret manager (Vault / cloud SM / SOPS-encrypted)
  → ENVIRONMENT=live faqat vault-backed creds bilan
```

| Storage qoidasi | Holat |
|-----------------|-------|
| `.env` host-local, gitignored | ✅ allaqachon (.gitignore) |
| `.env.example` (qiymatsiz shablon) commit qilinadi | 🆕 tavsiya (onboarding; secret YO'Q) |
| `SecretStr` (parol/token/DB) — log/repr'da maskalanadi | ✅ legacy precedent, saqlanadi |
| Load-time fail-closed (required keys) | ✅ legacy precedent |
| Demo va live creds **alohida** fayl/path | 🆕 §2 qoidasi |
| Secret manager (Vault/SOPS) | 🔴 post-MVP (live gate prerequisite) |

---

## 4. Rotation strategy

> **🔴 INCIDENT (F5-4, CRITICAL hygiene):** Avvalgi transcript'da **Azure key plaintext'da ko'rindi** (`azure.json` konteksti). `.gitignore` `azure.json`'ni qamrasa ham, **transcript/chat oqimida ko'rilgan secret = compromised** deb hisoblanishi SHART. → **Azure key ROTATE qilinadi** (darhol, MVP-blocking emas lekin hygiene-blocking). Bu Uzbek TTS stack (Azure Madina) bilan bog'liq, VektoriX trading creds emas — lekin bir owner/bir mashina → cross-contamination riski.

| Secret | Rotation triggeri | Chastota | Risk (rotatsiyasiz) | Ustuvorlik |
|--------|-------------------|----------|---------------------|-----------|
| **Azure key** (TTS, exposed) | **Exposed in transcript** | **DARHOL** | Compromised key abuse | 🔴 ROTATE NOW |
| `MT5_PASSWORD` (demo) | Compromise shubhasi / live'ga o'tish | demo: low; live: 90-kun | demo: low (faqat demo pul); live: HIGH | 🟡 demo LOW / 🔴 live HIGH |
| `TELEGRAM_BOT_TOKEN` | Token leak / bot transfer | Leak'da darhol | Bot hijack → noto'g'ri alert/control | 🟠 leak-driven |
| `DATABASE_URL` creds | DB migratsiya / leak | Leak'da darhol | State exfiltration/corruption | 🟠 leak-driven |
| `MT5_PASSWORD` (live) | Periodic + post-incident | post-MVP, vault-managed | Real kapital | 🔴 HIGH (post-MVP) |

> **Demo low-risk asoslanishi (review board):** demo MT5 creds = **virtual pul**. Compromise bo'lsa moliyaviy zarar yo'q (faqat demo account buziladi → yangi demo ochiladi). Demak MVP rotation **og'ir emas** — lekin `TELEGRAM_BOT_TOKEN` va `DATABASE_URL` demo-da ham **real** (bot hijack noto'g'ri alert beradi; DB corruption durable state — Drawdown HWM — buzadi). Shuning uchun rotation ustuvorligi **broker-demo'da emas, control+state secret'larda**.

**Rotation procedure (tech-free):** (1) yangi secret yarat (broker portal / BotFather / DB), (2) `.env`/vault yangila, (3) process restart → load-time validation, (4) reconcile (broker truth o'zgarmaydi — secret rotation Account state'ni buzmaydi, faqat ulanishni qayta tiklaydi), (5) eski secret revoke. **Human Override broker truth'ni buzmaydi (invariant) — rotation ham buzmaydi.**

---

## 5. Backup strategy

> **Nima authoritative, nima projection — backup'ni shu boshqaradi (D-5, ADR-003):** broker = trading truth (backup KERAK EMAS — broker o'zida saqlaydi). VektoriX DB = **reconciled projection + lokal-authoritative state**. Faqat **lokal-authoritative** qismni yo'qotish qaytarilmas.

```
┌─ BROKER (authoritative, D-5) ──────────────────────────────────┐
│  Position, Deal/Order history, Balance/Equity                  │
│  → BACKUP KERAK EMAS (broker server saqlaydi; biz reconcile    │
│    qilamiz). Yo'qolsa → reconcile lookup qayta tiklaydi.       │
└────────────────────────────────────────────────────────────────┘

┌─ VektoriX DB (BACKUP KRITIK) ──────────────────────────────────┐
│  🔴 LOKAL-AUTHORITATIVE (broker'da YO'Q — yo'qolsa QAYTMAYDI): │
│     • OrderIntent[] (in-flight, write-ahead SUBMIT_ATTEMPTED)  │ ADR-004
│     • Drawdown HWM (peak_equity, monotone)                     │ ADR-006
│     • Command Ledger (nonce/sequence, HumanOverride)           │ ADR-004 precedent
│     • Strategy Instance lifecycle state + RunResult VO history │ 09
│     • Audit trail / transactional outbox (RR-1)               │ PP-007
│  🟡 RECONCILED PROJECTION (broker'dan qayta hisoblanadi):      │
│     • Position[], Exposure, Daily-loss                         │ ADR-006 broker-reconciled
└────────────────────────────────────────────────────────────────┘
```

| Backup obyekti | Tur | Yo'qolsa | Backup zarurati | Chastota |
|----------------|-----|----------|-----------------|----------|
| **Drawdown HWM (peak_equity)** | durable local-auth (ADR-006) | Circuit jim reset → **capital-preservation bypass** (RF13) | 🔴 CRITICAL | har commit (outbox) + periodic snapshot |
| **OrderIntent[]** (in-flight) | durable Entity (ADR-004) | Ghost/phantom order, dedup fail | 🔴 CRITICAL | har write-ahead (durable) + snapshot |
| **Command Ledger** | Account-owned (ADR-004 precedent) | Replay protection yo'qoladi; override audit gap | 🟠 HIGH | snapshot |
| **Strategy lifecycle + RunResult** | state-based (ADR-003) | Promotion gate evidence yo'qoladi (I-016) | 🟠 HIGH | snapshot |
| **Audit trail / outbox** | append-only (PP-007) | Forensic/compliance gap | 🟠 HIGH | continuous (append) |
| Position/Exposure/Daily-loss | reconciled projection | Reconcile qayta tiklaydi | 🟢 LOW (rebuild) | — (broker'dan) |

> **🔴 CRITICAL FINDING (F5-7):** **Drawdown HWM durability = backup-CRITICAL**, chunki u **broker'da mavjud emas** (ADR-006: equity time-series yo'q, peak path-dependent). DB backup'siz: disk fail → restart → `peak_equity` yo'qoladi → `max(persisted_peak, current_equity)` da persisted yo'q → drawdown=0 → **circuit jim qayta qurollanadi** = aynan legacy #7 gap. Demak DB backup **xavfsizlik nazorati**, "nice to have" emas. Bu yangi ADR EMAS — ADR-006'ni *operatsion* darajada majburlaydi (VEK-5 clarification).

> **Backup ≠ replay (ADR-003 saqlanadi):** backup = **state snapshot** (point-in-time DB dump), **event-replay EMAS**. ES rad etilgan (ADR-003) — recovery = (a) DB snapshot restore + (b) broker reconcile, event log'dan rebuild emas. Backup faqat lokal-authoritative scalar/entity'larni saqlaydi.

---

## 6. Broker-specific assumptions (barchasi NEEDS-LIVE)

> Bular **faraz** — demo terminal ulanmaguncha **tasdiqlanmaydi**. VEK-2 kontrakti bu farazlarga *chidamli* qilib yozilgan (BP-1..8), demak tasdiqlanish **kontraktni o'zgartirmaydi**, faqat aniq qiymatni qotiradi.

| Assumption | Joriy faraz | Asos | Tasdiq qayerda | Confidence |
|------------|-------------|------|----------------|-----------|
| Broker | **Exness yoki XM demo** | legacy default `exness_demo`; founder bitta MT5 demo | NLV-01 | 🟡 MED |
| Symbol | **XAUUSDm** (Exness gold mini) yoki **GOLD** (XM) | legacy gold-scalp; broker suffix farq qiladi | NLV-02 | 🟡 MED |
| Symbol suffix | broker-specific (`m`, `.`, none) | Exness `XAUUSDm`, XM `GOLD` | NLV-02 | 🔴 LOW |
| **Netting vs hedging** | **netting** (order≈position) faraziga tayanadi | VEK-1 F-D; Exness/XM demo odatda netting | NLV-03 | 🟡 MED — dizayn position_id'ga tayanadi (conflation emas) |
| Filling modes | symbol_info bitmask'dan negotiate (F-F) | VEK-1; hardcode emas | NLV-04 | 🟡 MED |
| Comment truncation | broker comment'ni truncate qilishi mumkin | VEK-1 F-B | NLV-05 | 🟡 MED |
| order_send timeout xulqi | None vs TIMEOUT vs CONNECTION ajraladi | VEK-1 F-A | NLV-06 | 🟡 MED |
| Server time offset | broker-time ≠ UTC (window query) | VEK-1 F-C | NLV-07 | 🟢 HIGH (mavjudligi), 🔴 LOW (aniq offset) |

> **Review board eslatma:** netting/hedging — **eng kuchli assumption**. Agar demo **hedging** bo'lsa, VEK-2 F-D position_id linkage'i baribir to'g'ri ishlaydi (u aynan shu uchun yozilgan — order==position conflation YO'Q). Demak hedging chiqsa ham **kontrakt buzilmaydi**, faqat MVP "order≈position" soddaligi yo'qoladi. Bu — kontrakt-chidamliligining isboti, NEEDS-LIVE'ni HIGH-risk emas, MED qiladi.

---

## 7. Live smoke-test prerequisites

Demo MT5 ulanib, Live Validation Backlog (§8) ishga tushishidan **oldin** quyidagilar tayyor bo'lishi shart:

| # | Prerequisite | Manba | Holat |
|---|--------------|-------|-------|
| P-1 | Exness/XM **demo account** ochilgan (login/password/server) | §3 | 🔴 founder action |
| P-2 | MT5 terminal **co-located** host'da o'rnatilgan, `terminal64.exe` path ma'lum | §1 | 🔴 |
| P-3 | `.env` to'ldirilgan (MT5_*, ENVIRONMENT=demo), load-time validation o'tadi | §3 | 🔴 |
| P-4 | `MetaTrader5` paketi o'rnatilgan, `initialize()+login()` qo'lda bir marta muvaffaqiyatli | §1 | 🔴 |
| P-5 | OS variant tanlangan (A/C tavsiya; B bo'lsa NLV-08 qo'shiladi) | §1.1 | 🔴 |
| P-6 | Telegram bot yaratilgan (token) + ADMIN_USER_ID ma'lum (control test uchun) | §3 | 🟡 (control opsional smoke'da) |
| P-7 | DB tayyor (Account/OrderIntent durability — TASK-003 qarori) | §5 | 🟡 (backlog read-only qismi DB'siz ham mumkin) |
| P-8 | **read-only first** kelishuvi: birinchi smoke = faqat read (account/positions/symbol_info), write (order_send) **demo micro-lot** bilan alohida bosqich | xavfsizlik | 🔴 protokol |

> **Smoke-test xavfsizlik protokoli:** birinchi ulanish **read-only** (get_account, positions_get, symbol_info, history) — bu UNKNOWN/write riski **nol**. order_send testlari **demo micro-lot** (eng kichik hajm) bilan, va **bittadan** (parallel emas — VEK-1 async yo'q). Har write-test'dan keyin reconcile (truth tasdiq).

---

## 8. Live Validation Backlog (NEEDS-LIVE closure plan)

> Bu — VEK-5'ning **markaziy yetkazmasi**: barcha NEEDS-LIVE bandlari (VEK-1'dan 5 ta + VEK-2'dan + VEK-5'da yangi topilganlar) bitta **runnable backlog**'da. Demo ulangach ketma-ket bajariladi. **Hech biri kontraktni o'zgartirmaydi** — faqat aniq qiymat/xulqni tasdiqlaydi (VEK-2 da'vosi: "live-confirmation Port semantikasini o'zgartirmaydi").

| NLV | Savol (tasdiqlanadi) | Test (read/write) | Asl manba | Kontraktga ta'sir | Risk |
|-----|----------------------|-------------------|-----------|-------------------|------|
| **NLV-01** | Broker aniq qaysi (Exness/XM)? | read: account_info, server | §6, founder | label config | 🟢 LOW |
| **NLV-02** | Symbol nomi/suffix (XAUUSDm vs GOLD)? | read: symbols_get, symbol_info | §6 | config (instrument map) | 🟡 MED |
| **NLV-03** | Demo **netting yoki hedging**? | read: account margin mode; write: 2 buy → 1 yoki 2 position? | VEK-1 NEEDS-LIVE #4, F-D | F-D chidamli (conflation yo'q) | 🟡 MED |
| **NLV-04** | Symbol qaysi **filling_modes** ruxsat? | read: symbol_info().filling_modes | VEK-1 #3, F-F | BP-7 (negotiate) | 🟡 MED |
| **NLV-05** | Broker **comment'ni truncate** qiladimi? | write: long comment → read back history | VEK-1 #2, F-B | BP-3 (comment_tag best-effort) | 🟡 MED |
| **NLV-06** | order_send timeout'da **None vs TIMEOUT vs CONNECTION**? | write: induce timeout (kichik timeout_ms) | VEK-1 #1, F-A | BP-2 (UNKNOWN_REASON) | 🟠 HIGH |
| **NLV-07** | order_send Python-side **timeout uzunligi** ta'siri | write: turli timeout_ms | VEK-1 #5 | adapter config | 🟡 MED |
| **NLV-08** 🆕 | (Variant B bo'lsa) **Wine IPC barqarorligi** — fail `None`mi yoki crashmi? | read/write under Wine | F5-3, §1.1 | F-A flavor (deployment) | 🔴 HIGH (faqat B) |
| **NLV-09** 🆕 | Broker **server time offset** (UTC'dan) aniq nech soat? | read: symbol_info_tick.time vs host UTC | F-C, F5-5 | BP-3 window (Clock E1) | 🟠 HIGH |
| **NLV-10** 🆕 | `positions_get` **None vs ()** real demo'da kuzatiladimi? | read: disconnect → positions_get | F-D, I-011, F5-6 | BP-1 (anti-phantom) | 🟠 HIGH |
| **NLV-11** 🆕 | Demo **min lot / lot step / margin** (smoke micro-lot uchun) | read: symbol_info volume_min/step | §7 P-8 | smoke safety | 🟡 MED |
| **NLV-12** 🆕 | `order_check` demo'da haqiqatan **pre-validate** qiladimi (funds/params)? | read: order_check(req) | VEK-1 F-E, BP-6 | BP-6 (UNKNOWN surface) | 🟡 MED |

> **VEK-1'ning 5 tasi** = NLV-03/04/05/06/07. **Yangi 5+ (VEK-5)** = NLV-01/02/08/09/10/11/12 — ular topologiya (Wine), clock offset, anti-phantom va smoke-safety'dan kelib chiqdi. Backlog **demo ulangach** P0→P1 oralig'ida bajariladi; har NLV → bitta checkpoint.

---

## Findings (review board format)

| Finding | Evidence | Architectural impact | ADR impact | Risk | Recommendation | Confidence | Needs-live? |
|---------|----------|----------------------|------------|------|----------------|------------|-------------|
| **F5-1** Strategy `LIVE` holati ≠ real-money `live` environment — ikki o'q chalkashishi real pulga bexosdan o'tkazadi | 09 (LIVE state) vs DL-019 (demo-only); legacy `SCALP_ENV` | `ENVIRONMENT` gate = config layer; lifecycle state machine (09) buzilmaydi | ADR'larga ta'sir YO'Q — yangi config policy; **yangi aggregat EMAS** | 🔴 CRITICAL | `ENVIRONMENT` default=demo, fail-closed; live = eksplitsit human-confirmed gate | 🟢 HIGH | NO (config) |
| **F5-2** MT5 = local IPC bridge → Core+Adapter+terminal **bitta deploy unit** (remote MT5 imkonsiz) | VEK-1 (None=IPC fail); MetaTrader5 paket IPC | Deployment topology qotirildi; modular monolith (ADR-002) bilan mos | ADR-002 **clarify** (deploy unit = co-located) — o'zgarmaydi | 🟠 HIGH | Native Windows (A/C); co-location SHART | 🟢 HIGH | partial: Wine IPC = YES (NLV-08) |
| **F5-3** Linux+Wine IPC F-A "None vs TIMEOUT" farqini buzishi mumkin | VEK-1 F-A; Wine RPC mo'rtligi | UNKNOWN flavor deployment-darajada qayta tasdiqlanadi | VEK-1 F-A clarify (deployment caveat) | 🟠 HIGH | MVP = native Windows; Wine tanlansa NLV-08 majburiy | 🟡 MED | **YES** (NLV-08) |
| **F5-4** Azure key transcript'da exposed → compromised | MEMORY (Azure Madina TTS); earlier transcript | Hygiene incident (VektoriX trading creds emas, lekin bir owner/host) | YO'Q (operatsion) | 🔴 CRITICAL (hygiene) | **Azure key DARHOL rotate**; `.env.example` shabloni | 🟢 HIGH | NO |
| **F5-5** Broker server-time offset = get_deals window to'g'riligining sharti; noto'g'ri TZ → fresh deal o'tib ketadi (legacy xato sinfi) | VEK-1 F-C; legacy naive-UTC | Reconcile window broker-time'da (BP-3); Clock infra (TASK-008) | E4 ER4-7 / VEK-2 BP-3 **clarify** — o'zgarmaydi | 🟠 HIGH | NLV-09 da aniq offset o'lchanadi; Clock konversiya | 🟢 HIGH (mavjudlik) | **YES** (NLV-09) |
| **F5-6** `positions_get` None vs () farqi real demo'da tasdiqlanmagan — anti-phantom asosi | VEK-1 F-D; VEK-2 BP-1; I-010/I-011 | BP-1 (UNREACHABLE≠FLAT) real demo'da tekshiriladi | ADR-003/I-011 clarify | 🟠 HIGH | NLV-10 (disconnect snapshot test) | 🟢 HIGH (hujjat), MED (demo) | **YES** (NLV-10) |
| **F5-7** Drawdown HWM (peak_equity) broker'da YO'Q → **DB backup = capital-preservation control**, "nice-to-have" emas | ADR-006 (RF13); §5 | DB backup CRITICAL; backup=snapshot (ES emas, ADR-003 saqlanadi) | ADR-006 **operatsion clarify** — o'zgarmaydi; **yangi aggregat EMAS** | 🔴 CRITICAL | peak_equity har-commit durable + periodic DB snapshot; restore+reconcile recovery | 🟢 HIGH | NO (backup = local) |
| **F5-8** Command Ledger + OrderIntent + audit/outbox = lokal-authoritative → backup'siz replay-protection/idempotency gap | ADR-004; PP-007; §5 | Backup obyekt ro'yxati (CRITICAL/HIGH) qotirildi | ADR-004 precedent — o'zgarmaydi | 🟠 HIGH | DB snapshot + outbox continuous; broker-reconciled qism rebuild | 🟢 HIGH | NO |
| **F5-9** Secrets minimal-scoped (legacy FRED/Ollama tashlandi); `TELEGRAM_ADMIN_USER_ID` = authz (chat-id emas, sender user-id TC-6) | legacy `.env`; E5 TC-6 | Secrets inventory FREEZE candidate; authz≠secret ajratildi | YO'Q (config) | 🟡 MEDIUM | 9-secret jadval freeze; SecretStr + fail-closed | 🟢 HIGH | NO |
| **F5-10** demo broker creds = LOW-risk (virtual pul); rotation ustuvorligi **control+state secret'larda** (bot token, DB), broker-demo'da emas | §4; demo = virtual capital | Rotation strategiya risk-proportional | YO'Q | 🟡 MEDIUM | Azure now; bot/DB leak-driven; live-MT5 post-MVP 90d | 🟢 HIGH | NO |
| **F5-11** netting/hedging assumption — agar hedging chiqsa kontrakt **buzilmaydi** (F-D position_id linkage allaqachon conflation-free) | VEK-1 F-D; VEK-2 BP-5 | Assumption-chidamliligi isboti; MVP soddaligi (order≈position) yo'qolishi mumkin | YO'Q (F-D zaten qamragan) | 🟡 MEDIUM | NLV-03 da tasdiqla; kontrakt o'zgarmaydi | 🟢 HIGH | **YES** (NLV-03) |
| **F5-12** `.gitignore` allaqachon to'liq qamraydi (.env/*.session/accounts.json/azure.json); legacy `.env` = IGNORED, tracked=0 | repo inspeksiya (git check-ignore) | Secret leak surface yopiq; `.env.example` qo'shilsa onboarding | YO'Q | 🟢 LOW | `.env.example` (qiymatsiz) qo'sh; holat yaxshi | 🟢 HIGH | NO |
| **F5-13** OS variant B (Wine) tanlansa, F-A UNKNOWN taxonomy deployment-darajada qayta validatsiya talab — bu live'gacha hal bo'lmaydi | §1.1; VEK-1 F-A | Live validation backlog'ga NLV-08 qo'shiladi | VEK-1 F-A clarify | 🟠 HIGH | MVP = native (A/C) tavsiya; B kechiktiriladi | 🟡 MED | **YES** (NLV-08) |

> **CRITICAL FINDING'lar (review board signal):** F5-1 (env/lifecycle o'q chalkashishi), F5-4 (Azure key exposed), F5-7 (Drawdown HWM backup = capital control). **Hech biri yangi ADR / yangi Aggregate Root / yangi Core BC talab qilmaydi** — ular mavjud ADR-004/006 precedent va config layer ostida joylanadi. Demak ADR-001..007 **o'zgarmaydi** (faqat clarify). Agar kelajakda HA/multi-host yoki secret-manager-as-aggregate kerak bo'lsa — bu **alohida CRITICAL FINDING** sifatida qayta ko'tariladi, bu hujjatda jimcha kiritilmaydi.

---

## DoD holati

| DoD bandi (scope) | Holat | Manba |
|-------------------|-------|-------|
| MT5 deployment topology (IPC bridge; Windows / Linux+wine; co-located Python) | ✅ §1, §1.1 (3 variant matrix; co-location SHART) | F5-2/F5-3 |
| demo/live separation (MVP=demo DL-019; live=post-MVP gate) | ✅ §2 (ikki o'q; ENVIRONMENT fail-closed default=demo) | F5-1 (CRITICAL) |
| Secrets inventory (MT5_*, TELEGRAM_*, DATABASE_URL, ENVIRONMENT) + storage | ✅ §3 (9-secret FREEZE jadval; env→vault; SecretStr; fail-closed) | F5-9 |
| Storage approach (never committed; .gitignore qamragan) | ✅ §3.3 (tasdiqlandi: legacy `.env` IGNORED, tracked=0) | F5-12 |
| Rotation strategy (Azure exposed→rotate; MT5 demo low-risk) | ✅ §4 (Azure NOW; demo LOW; control/state secret ustuvor) | F5-4/F5-10 |
| Backup strategy (DB: Account state + audit/outbox) | ✅ §5 (lokal-auth vs projection; Drawdown HWM backup-CRITICAL) | F5-7/F5-8 (CRITICAL) |
| Broker-specific assumptions (Exness/XM, XAUUSDm/GOLD, netting, filling) | ✅ §6 (barchasi NEEDS-LIVE; F-D chidamli) | F5-11 |
| Live smoke-test prerequisites | ✅ §7 (P-1..P-8; read-only-first + micro-lot protokol) | — |
| Consolidated NEEDS-LIVE closure plan (5 VEK-1 + yangi) | ✅ §8 (Live Validation Backlog NLV-01..12; 5 asl + 7 yangi) | F5-3/5/6/11/13 |
| Kod yo'q; yangi ADR/aggregat/BC YO'Q (faqat clarify) | ✅ ADR-001..007 o'zgarmaydi; CRITICAL'lar config/precedent ostida | Findings xulosa |

> **Xulosa:** VEK-5 P0 environment kontraktini **muzlatadi**. Topology (co-located IPC), demo/live gate (fail-closed), 9-secret inventory, risk-proportional rotation (Azure NOW), va backup-as-capital-control (Drawdown HWM) qotirildi. **12 NEEDS-LIVE band** (5 asl VEK-1 + 7 yangi) bitta runnable backlog'ga jamlandi — demo MT5 ulangach ketma-ket smoke-test bilan yopiladi. Uchta CRITICAL finding (F5-1/F5-4/F5-7) flagged, lekin **hech biri ADR yoki aggregat o'zgarishini talab qilmaydi** — barchasi mavjud precedent/config ostida. **Hujjat FREEZE-ga tayyor.**

---
*Manba: VEK-1 (F-A…G, 5 NEEDS-LIVE) + VEK-2 (BP-1..8) + ADR-003/004/006/007 + 09/12/15 + repo inspeksiya (.gitignore, legacy `.env`). Kod yozilmadi.*
