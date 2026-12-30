# VEK-6 — Reconciliation Load Assumptions

**Loyiha:** VektoriX · **Phase:** P0 · **Linear:** [VEK-6](https://linear.app/narzullayevme/issue/VEK-6) · **Status:** DRAFT v1 (2026-06-21)
**Cheklov:** Kod yo'q. Adversarial review board.
**Asos:** [VEK-1 MT5 Capability Audit](VEK-1_MT5_CAPABILITY_AUDIT.md), [VEK-2 BrokerPort](VEK-2_BrokerPort_Validation.md), [12_ARCHITECTURE](../12_ARCHITECTURE.md), [09_DOMAIN_MODEL](../09_DOMAIN_MODEL.md), [E1_CONNECTION_STATE](../E1_CONNECTION_STATE_SPEC.md), [E1_RECONCILIATION](../E1_RECONCILIATION_SPEC.md), ADR-003/004/006/007, [15_IMPLEMENTATION_PLAN](../15_IMPLEMENTATION_PLAN.md)

> Bu hujjat **load/capacity farazlarini muzlatadi** — polling frequency, deal volume, MT5 API cheklovlari, reconciliation/monitoring complexity, storage growth, va scaling risks. Asosiy savol: **bu farazlar qayerda buziladi, va qaysi biri MVP uchun BLOCKER, qaysi biri post-MVP scaling risk?** Spoiler: MVP (1 account, 1-10 strategiya) uchun **hech qanday capacity blocker yo'q**; yagona arxitektura-darajadagi scaling devori — **MT5 = bitta terminal/account + sync `order_send` + GIL** → multi-account multi-process talab qiladi (post-MVP).

---

## 0. MVP capacity envelope (muzlatilgan farazlar)

| Parametr | MVP qiymati | Manba | Post-MVP yo'nalishi |
|----------|-------------|-------|---------------------|
| Account soni | **1** (founder demo MT5) | Vision, O-1, 09 §O-2 | N account → N process |
| Strategy Instance / account | **1–10** parallel | O-2 (N→1), 09 §O-2 | per-account budget bir xil |
| Trading uslubi (worst-case) | scalping → **~200–600 deal/kun** | VEK-1 (partial fill, scalping profile) | linear/account |
| Bir vaqtdagi ochiq position | **O(10)** (Exness/XM netting, 1-10 strategiya) | 09 I-012, netting farazi | account budget bilan cheklangan |
| In-flight OrderIntent (eval cadence) | **O(1–5)** har eval tsiklida | ADR-004, E4 | serialize (sync order_send) |
| Broker | Exness/XM, **netting** (order≈position) | VEK-1 F-D | hedging → position_id linkage baribir ishlaydi |
| MT5 IPC | **lokal, low-latency** (named pipe / shared mem) | VEK-1, MetaTrader5 paket | sync, GIL-bound |

> **Worst-case deal volume hisobi:** scalping strategiya kuniga ~20–60 round-trip qilsa, 10 strategiya × 60 = 600 round-trip ≈ 1200 deal (entry+exit) + partial fill'lar (VEK-1 F-G) ≈ **~1500 deal/kun yuqori chegara**. Bir kunlik `history_deals_get(window)` so'rovi bu hajmni **bitta IPC call**'da qaytaradi (kun = ~1500 satr, kilobaytlar). Bu **kichik** — MT5 IPC uchun ahamiyatsiz yuk.

---

## 1. Polling frequency model (cadence muzlatish)

VektoriX broker bilan **uchta mustaqil cadence**'da gaplashadi. Har biri alohida vazifa, alohida yuk profili. (ADR-003: broker = truth; lokal = reconciled projection — har cadence broker'dan o'qiydi, lokal'ni emas.)

| Cadence | Davriylik (taklif/policy) | Maqsad | BrokerPort chaqiruvlari | Yuk profili |
|---------|---------------------------|--------|-------------------------|-------------|
| **eval** (signal/risk) | **~2s** (yoki on-tick) | Strategy `on_bar/on_tick` → Risk → submit | `get_tick`, `check_order`, `submit` | O(strategiya × signal-rate); ko'pincha **read-only** (signal yo'q) |
| **manage** (open positions) | **~5s** | Ochiq position monitoring, SL/TP manage, exit | `list_positions`, `modify` | O(open_positions); IPC scalar+list |
| **heartbeat** (ConnectionState) | **~5s** (`heartbeat_interval`, E1) | DEGRADED/RECONNECTING detection | `is_reachable` (`terminal_info().connected`) | O(1), eng arzon |
| **reconcile** | **on-demand + periodic** | Snapshot completeness + Case A–E | full snapshot (pastda §3) | O(positions+orders+deals-in-window) |

### reconcile trigger taksonomiyasi

```
reconcile YUZAGA KELADI:
  (a) post-UNKNOWN          — submit → UNKNOWN (NO_DISPATCH/TIMEOUT) → key-lookup (VEK-2)
  (b) post-reconnect        — RECONNECTING → RECONCILING (E1 T2; MAJBURIY, CS-1)
  (c) post-DEGRADED-recovery— DEGRADED → CONNECTED light position-sync (E1 T5)
  (d) periodic background   — CONNECTED holatida davriy drift-check (E1: "Davriy background")
  (e) post-crash/restart    — write-ahead OrderIntent bor → key-lookup (ADR-004 F7)
```

> **Adversarial nuqta:** reconcile **eng og'ir** cadence, lekin u **eng kam tez-tez** (event-driven, har 2-5s emas). Periodic background reconcile (d) cadence'i policy — taklif **~30–60s** CONNECTED holatida (`reconciliation_timeout ~30s`, E1, bilan mos). Hot path (eval/manage) **reconcile EMAS** — u faqat broker truth bilan toza projection ishlatadi.

### Cadence collision (single-writer constraint — KRITIK)

> **Account = single-writer** (15 Track A: I-013/EM-3/RR-4). Uch cadence + reconcile **bir xil Account aggregati**ga yozadi. Ular **serialize** bo'lishi SHART (lock/actor/serialized-tx — P0 TASK-007). Bu **yuk emas, correctness** masalasi: bir vaqtda eval-submit + reconcile-adopt → stale-snapshot poyga (audit #6, I-017). **I-017** buni hal qiladi: ConnectionState ≠ CONNECTED bo'lsa snapshot olinmaydi; reconcile session oxirida exposure tekshiriladi.

**Yuk oqibati:** serialize → cadence'lar **navbatda** ishlaydi, parallel emas. MT5 sync IPC bilan bu **tabiiy** (GIL + sync order_send baribir serialize qiladi, §4). Single account uchun bitta writer-loop yetarli — **throughput blocker emas**, chunki IPC latency past (~ms) va cadence'lar sekundlarda.

---

## 2. Worst-case deal volume va history query yuki

| O'lcham | MVP worst-case | Hisob | Risk |
|---------|----------------|-------|------|
| Deal/kun (1 account) | **~1500** | 10 scalp strategiya × ~60 round-trip × ~2.5 deal (partial) | 🟢 LOW |
| `history_deals_get(1 kun)` natijasi | ~1500 satr, **~0.5–2 MB** in-memory | satr = ticket+price+vol+ts+position_id+magic+comment | 🟢 LOW |
| reconcile window query | **submit_ts ± Δ** (daqiqalar), kun emas | VEK-1 F-C ServerTimeWindow | 🟢 LOW |
| open position snapshot | O(10) satr | netting, account budget | 🟢 LOW |

> **Asosiy yengillik:** reconcile UNKNOWN lookup **butun kun history**'sini emas, **submit_ts atrofidagi tor server-time oyna**'sini so'raydi (VEK-2 §reconciliation, VEK-1 F-C). Ya'ni O(deals-in-window) ≪ O(deals-per-day). Faqat **restart/crash recovery** (e) keng oyna talab qilishi mumkin — lekin u kunlik, va kun = MB-lar, IPC uchun ahamiyatsiz.

> **Adversarial nuqta:** "deal-feed cursor yo'q" (VEK-1 F-C) → har reconcile oynani **qaytadan** so'raydi (incremental cursor yo'q). Bu **takroriy ish**, lekin window tor bo'lgani uchun arzon. Kunlik snapshot ham (periodic d) MB-larda → muammo emas. **Agar** kelajakda HFT-darajadagi deal-rate (kuniga 100k+) bo'lsa, cursorless full-window query O(N²)-ga moyil bo'lardi — lekin bu MVP scalping profilidan **2 daraja uzoq**, post-MVP backlog.

---

## 3. Reconciliation complexity — algoritmik tahlil

E1 reconciliation oqimi (snapshot → completeness gate → Case A–E → CONSISTENT/ANOMALY). Yuk = bir RECONCILING session'ning hisoblash hajmi.

```
reconcile_session:
  S = list_positions()      O(P)   P = broker open positions  (~10)
  O = list_orders()         O(W)   W = working/pending orders (~5)
  D = get_deals(window)     O(d)   d = deals in window        (window: ~10..kunlik 1500)
  ── COMPLETENESS GATE (I-011): snapshot to'liq/ishonchlimi? yo'q→ANOMALY, commit YO'Q
  match positions  : local ⨝ broker on ticket/position_id     O(P·log P) yoki O(P) hash-join
  classify Case A–E: per item                                  O(P + W + UNKNOWN_intents)
  resolve          : per case (adopt/close-confirm/adjust)     O(P + W)
  exposure check   : SESSION OXIRIDA (I-017), per-item EMAS    O(P)
```

| Bosqich | Murakkablik | MVP miqdori | Eslatma |
|---------|-------------|-------------|---------|
| Snapshot fetch | 3 IPC call (pos/ord/deals) | ~3 sync call | GIL-serialize, ms-larda |
| Completeness gate | O(1) tekshiruv | None vs () (BP-1, VEK-2) | **Eng muhim correctness gate** |
| Position join | O(P) hash-join | P≈10 | position_id = durable key (F-D) |
| Case classify | O(P+W+U) | ~15+UNKNOWN | per-item, parallel hisob emas |
| UNKNOWN key-lookup | O(U) × window-query | U≈O(1–5) | har biri 1 window so'rov (F-C) |
| Exposure (session-end) | O(P) | I-017 atomik | RC-7 all-or-nothing |

> **Murakkablik xulosasi:** reconcile = **O(P + W + d)** — barchasi MVP'da kichik (~O(10..1500)). Hatto worst-case kunlik full-snapshot ham **bitta CPU-da millisekundlar**. **Hisoblash MVP blocker EMAS.** Haqiqiy "narx" — IPC round-trip soni (3-4 call/session), latency emas hajm.

### Completeness gate = correctness yuki, performance emas

> **Adversarial nuqta:** asosiy reconcile riski **performance emas, correctness** — completeness gate (I-011/RC-1). `positions_get` `None`'ni `()` (flat) deb collapse qilish = phantom closure (legacy #1 CRITICAL). VEK-2 BP-1 buni hal qiladi (`None`=UNREACHABLE, `()`=FLAT). Bu **yuk masalasi emas** — lekin har reconcile session uni **majburan** o'tkazadi, ya'ni "tez reconcile" optimizatsiyasi bu gate'ni **hech qachon** chetlab o'tmaydi. RC-7: hech narsa CONSISTENT'gacha commit qilinmaydi → interim ish tashlanishi mumkin → re-drop'da **qaytadan** to'liq snapshot (takroriy yuk, lekin atomik). MVP'da re-drop kam, narx past.

### RC-7 re-drop amplification (post-MVP qarash)

> RC-7 (T8 re-drop barcha interim ishni tashlaydi) → **flapping connection** (DEGRADED↔RECONNECTING tez almashinuvi) reconcile'ni qayta-qayta noldan boshlashga majbur qiladi. Har re-drop = yangi full snapshot (3-4 IPC). Agar broker/tarmoq beqaror bo'lsa → reconcile **hech qachon CONSISTENT'ga yetmasligi** mumkin (livelock emas, lekin uzluksiz HALT). Bu **availability** masalasi, **capacity** emas: trading HALT bo'ladi (xavfsiz default), lekin progress yo'q. MVP'da founder demo barqaror → past ehtimol; post-MVP unstable-VPS uchun `reconciliation_timeout` + backoff + alert (E1) yetarli mitigatsiya.

---

## 4. MT5 API cheklovlari — synchronous IPC, GIL, no-async order_send

Bu VEK-6'ning **asl scaling devori**. VEK-1 fakt'lari to'g'ridan-to'g'ri load modelni belgilaydi.

| Cheklov | VEK-1 fakti | Yuk oqibati | MVP? | Post-MVP? |
|---------|-------------|-------------|------|-----------|
| **Sync `order_send`** (async YO'Q) | VEK-1 cap matrix: async order_send ❌ | submit'lar **serialize** bo'lishi SHART; concurrency caller'da | ✅ OK (single-writer baribir serialize) | ⚠️ multi-account → process/account |
| **GIL** (Python) | MetaTrader5 = sync C-extension IPC | Bitta interpreter'da MT5 call'lar GIL ushlaydi; CPU-parallel yo'q | ✅ OK (IPC I/O-bound, ms) | ⚠️ N account CPU-parallel → multi-process |
| **Bitta terminal/account** | VEK-1: "one terminal per account" | Har Account = alohida MT5 terminal jarayoni | ✅ OK (1 account) | ⚠️ N terminal = N process + N OS resurs |
| **Sync IPC, lokal** | VEK-1: IPC lokal, low-latency | Round-trip ~ms; latency past, lekin **bloklovchi** | ✅ OK | ⚠️ bloklovchi call'lar account'lar bo'ylab ketma-ket |
| **No native idempotency** | VEK-1 (a) | reconcile = yagona dedup mexanizmi → reconcile yuki **kritik yo'lda** | ✅ OK (app-side) | bir xil |

```
MT5 concurrency modeli (MVP, 1 account):

   ┌─────────────── single Python process (GIL) ───────────────┐
   │  writer-loop (single-writer Account)                       │
   │    eval(2s) → manage(5s) → heartbeat(5s) → reconcile(evt)  │
   │         │ har biri sync MT5 IPC (bloklovchi, ms)            │
   │         ▼                                                   │
   │   mt5.order_send / positions_get / history_deals_get       │
   └────────────────────────┬──────────────────────────────────┘
                            │ named-pipe IPC (lokal)
                            ▼
                   MT5 terminal (1 account)
```

```
MT5 concurrency modeli (POST-MVP, N account) — SCALING DEVORI:

   process_1 (GIL) → MT5 terminal #1 (account A)
   process_2 (GIL) → MT5 terminal #2 (account B)
   process_N (GIL) → MT5 terminal #N (account N)
        ▲ har process mustaqil writer-loop; GIL/account izolyatsiya
        └─ multi-process MAJBUR (multi-thread YETARLI EMAS: GIL + sync order_send)
```

> **Adversarial xulosa:** MVP'da sync+GIL+one-terminal **muammo EMAS** — bitta account, I/O-bound (ms IPC), cadence'lar sekundlarda, single-writer baribir serialize talab qiladi. Sync order_send + GIL **mos keladi** single-writer modeliga (bonus: correctness uchun ham kerak). **Lekin** bu N account'ga **multi-thread bilan** ko'tarilmaydi (GIL + sync order_send bloklaydi). N account = **N OS-process + N MT5 terminal**. Bu **arxitektura-darajadagi** post-MVP qaror — lekin ⚠️ **yangi BC/AR yaratmaydi**: 09 §O-1 allaqachon Account = Broker Account, har biri 1 Adapter/ConnectionState. Multi-process = **deployment topology**, domen model emas. → **CRITICAL FINDING emas** (ADR buzilmaydi), lekin **HIGH post-MVP scaling risk**.

---

## 5. Monitoring complexity — Domain Event projection volume

Monitoring & Control = supporting context (projection-only, ADR-003: event = audit/integration, truth EMAS). Yuk = event emission rate + projection/alert hajmi.

| Event manbai | Rate (MVP worst-case) | Hisob |
|--------------|------------------------|-------|
| Signal (Generated/Rejected) | ~10 strategiya × eval(2s) → **yuqori chegara ~5 evt/s** | ko'pincha "signal yo'q" (no-op, event emas) |
| Order (Submitted/Filled/Partial/Rejected/Unknown/Recovered) | deal-rate bog'liq → **~1500/kun ≈ 0.02 evt/s o'rtacha**, burst'da yuqori | scalp round-trip |
| Position (Opened/Closed) | ~600 round-trip/kun ≈ **0.014 evt/s** | netting |
| Connection (Lost/Degraded/Restored/Anomaly) | kam — beqarorlikda burst | event-driven |
| Risk/Circuit (Approved/Rejected/Halted, Circuit Opened/Closed/Rearmed) | kam — cap-crossing (E5 MT-8: per-signal RiskHalted EMAS) | edge-triggered |
| Lifecycle (StateChanged, RunResultSealed) | juda kam (inson-tezligida) | manual |

> **Volume xulosasi:** o'rtacha event-rate **< 10 evt/s** worst-case burst, o'rtacha **sub-1 evt/s**. Bu **ahamiyatsiz** har qanday projection/queue uchun. **Circuit events edge-triggered** (E5 MT-8 — cap-crossing, per-signal emas) → "event storm" oldini olinadi. Telegram alert lifecycle (E5 AL-1..7: dedup/suppress/escalate, CRITICAL never-suppress) → **alert hajmi inson o'qiy oladigan darajada** ushlab turiladi.

> **Adversarial nuqta:** yagona monitoring yuk-riski — **alert storm** (masalan, har reconcile-ANOMALY yoki har UNKNOWN alohida CRITICAL alert chiqarsa). E5 AL-1..7 dedup/suppress buni hal qiladi (per-cause dedup, MT-2). **CRITICAL never-suppress** (kapital himoyasi) → noyob CRITICAL'lar o'tadi, takror bostiriladi. Audit trail (MT-11, transactional outbox RR-1) = **append-only**, har event yoziladi (alert ≠ audit). Bu §6 storage growth'ga ulanadi.

> **Liveness independence (E5 MT-10):** Core-anchored dead-man's-switch — monitoring Core o'lsa ham xabar beradi. Bu **yuk emas**, lekin u monitoring'ni Core write-path'dan ajratadi (projection-only) → monitoring yuki **hech qachon** enforcement'ni sekinlashtirmaydi (CLAUDE.md: "Monitoring never replaces enforcement").

---

## 6. Storage growth — bounded va archivable

State-based (ADR-003, **NO event sourcing**) → aggregat holati **kichik va bounded** (event log'dan rebuild yo'q). O'sish faqat **append-only audit/outbox + trade records**'da.

| Store | O'sish modeli | MVP hajm (1 yil) | Bounded? |
|-------|---------------|------------------|----------|
| **Account aggregate** (state) | **Fixed** — Position[]+OrderIntent[]+ExposureLedger+DrawdownHWM(scalar)+CommandLedger | O(KB) — joriy holat | ✅ bounded (snapshot, log emas) |
| **Strategy Instance** (state) | Per-instance, RunResult tarixi | O(10 instance × RunResult'lar) | ✅ bounded |
| **OrderIntent** (durable) | In-flight → terminal; terminal'lar **arxivlanadi** | active = O(in-flight); tarix archivable | ✅ archivable |
| **Trade records** (read-projection) | Append per close: ~600/kun × 365 ≈ **~220k/yil** | O(100k satr) — relational uchun **kichik** | ✅ archivable (eski yil → cold) |
| **Audit / transactional outbox** | Append per Domain Event: ~2-5k/kun ≈ **~1M/yil** | O(1M satr/yil) | ✅ archivable (retention policy) |

> **Adversarial nuqta:** ES YO'Q (ADR-003) → state stores **o'smaydi** (joriy holat). O'sish faqat **monoton append** (audit + trade_record). 1M audit-satr/yil = relational DB uchun **ahamiyatsiz** (GB-ning kichik qismi). **Lekin** outbox (RR-1) — agar consumer (monitoring) sekin/o'lik bo'lsa, **outbox o'sadi** (backlog). Bu yuk emas, **liveness** masalasi: outbox drain consumer'ga bog'liq. Mitigatsiya: outbox = bounded retention + consumer health (E5). MVP'da single consumer (Telegram) → past risk.

> **Drawdown HWM = scalar durable** (ADR-006): `peak_equity` = **bitta son**, monoton RAISE-only. **Storage hajmi ahamiyatsiz**, lekin durability **MAJBURIY** (restart'da reset → circuit bypass, RF13 CRITICAL). Ya'ni storage **hajmi** emas, **durability/co-commit** (transactional outbox bilan atomik) muhim. Bu §1 single-writer + RR-1 co-commit bilan bog'lanadi.

> **CommandLedger** (E5, ADR-004 precedent): nonce + monotonic sequence + admin user-id → Human Override audit. Append per komanda (inson-tezligi) → **juda kam o'sish**. Bounded.

---

## 7. Capacity assumptions — muzlatilgan kontrakt

| # | Faraz (FREEZE) | Asos | Buziladigan nuqta |
|---|----------------|------|-------------------|
| CAP-1 | MVP = **1 account** | Vision, O-1 | N account → §4 multi-process |
| CAP-2 | **1–10 strategiya/account** | O-2 (N→1) | 100+ strategiya → eval-loop CPU (post-MVP) |
| CAP-3 | **scalping** → ~1500 deal/kun yuqori chegara | VEK-1 profile | HFT (100k+/kun) → cursorless query O(N²) (§2) |
| CAP-4 | **netting** (order≈position) | VEK-1 F-D | hedging → position_id linkage baribir ishlaydi (F-D) |
| CAP-5 | reconcile = **O(P+W+d)**, window-scoped | E1, F-C | flapping connection → RC-7 re-drop (§3) |
| CAP-6 | event-rate **< 10 evt/s** burst | §5 | event storm → AL dedup (§5) |
| CAP-7 | storage = **bounded state + append audit** | ADR-003 | outbox backlog → consumer liveness (§6) |
| CAP-8 | MT5 = **sync IPC + GIL + 1 terminal/account** | VEK-1 | multi-account → multi-process devori (§4) |

> **Single-writer throughput sanity check:** worst-case bir eval(2s) tsiklida 10 strategiya × (check_order + submit) ≈ 20 sync IPC. Har biri ~1-5ms lokal IPC → ~100ms. 2s budjet ichida **bemalol**. Manage(5s): list_positions(1 call) + O(10) modify ≈ 11 IPC ≈ ~50ms. **Sync+GIL single-account uchun yuk ZAXIRASI katta** (~10-20x headroom). → MVP capacity **comfortable**.

---

## 8. Scaling risks — qaysi biri blocker, qaysi biri post-MVP

| Risk | Tabaqa | MVP blocker? | Sabab |
|------|--------|--------------|-------|
| Multi-account: sync order_send + GIL + 1-terminal/account | **🟠 HIGH (post-MVP)** | ❌ YO'Q | MVP=1 account; N account = multi-process (deployment, ADR buzilmaydi) |
| Cursorless full-window deal query (F-C) | 🟡 MEDIUM (post-MVP) | ❌ YO'Q | scalping window kichik; HFT-rate'da O(N²) |
| RC-7 re-drop amplification (flapping) | 🟡 MEDIUM | ❌ YO'Q | availability (HALT-safe), capacity emas; demo barqaror |
| Outbox backlog (sekin consumer) | 🟢 LOW | ❌ YO'Q | single Telegram consumer; bounded retention |
| Alert storm | 🟢 LOW | ❌ YO'Q | E5 AL dedup/suppress |
| Eval-loop CPU (100+ strategiya) | 🟢 LOW (post-MVP) | ❌ YO'Q | CAP-2: 1-10 strategiya |
| Single-writer = throughput cap | 🟢 LOW | ❌ YO'Q | §7: 10-20x headroom single-account |

> **Yagona "arxitektura-shaped" risk** = multi-account multi-process (§4). Bu **CRITICAL FINDING EMAS** chunki:
> - Yangi Aggregate Root yaratmaydi (Account allaqachon Broker Account = 1 Adapter, 09 O-1).
> - Yangi Bounded Context yaratmaydi (Provider Integration allaqachon per-Account Adapter, 12_ARCHITECTURE).
> - ADR-001..007 buzilmaydi — multi-process = **deployment topology** (process/account izolyatsiya), domen model bir xil.
>
> → U **HIGH post-MVP scaling risk** sifatida architecture/deployment backlog'ga (Track A "Concurrency", 15) yoziladi. MVP single-account uni **umuman ko'rmaydi**.

---

## Findings (review board format)

| Finding | Evidence | Architectural impact | ADR impact | Risk | Recommendation | Confidence | Needs-live? |
|---------|----------|----------------------|------------|------|----------------|------------|-------------|
| **F1 — Uch polling cadence (eval~2s/manage~5s/heartbeat~5s) + event-driven reconcile bitta single-writer'da serialize bo'ladi** | E1 heartbeat~5s; 15 single-writer I-013/EM-3; ADR-004 | Cadence model muzlatildi; single-writer loop = bitta navbat | ADR-004 **clarify** (single-writer reconcile + cadence) | 🟢 LOW | Cadence'larni policy sifatida muzlat; single-writer = lock/actor (TASK-007) | 🟢 HIGH | NO |
| **F2 — reconcile = O(P+W+d), window-scoped; MVP hajm ahamiyatsiz** | E1 reconcile flow; F-C ServerTimeWindow; §3 | Reconcile hisoblash MVP blocker EMAS; IPC-call soni narx (hajm emas) | — | 🟢 LOW | Window-scoped lookup; full-snapshot faqat restart | 🟢 HIGH | NO |
| **F3 — MT5 sync order_send + GIL + 1-terminal/account → multi-account MULTI-PROCESS talab qiladi** | VEK-1 (async ❌, 1 terminal/account); §4 | **Post-MVP scaling devori**; multi-thread YETARLI EMAS → process/account | **Yo'q** (deployment topology; AR/BC buzilmaydi — 09 O-1, ADR buzilmaydi) | 🟠 **HIGH (post-MVP)** | MVP=1 account, OK. Multi-account = N process; arch/deploy backlog. **YANGI AR/BC EMAS** | 🟢 HIGH | NO (fakt VEK-1'dan) |
| **F4 — Completeness gate = correctness yuki, performance emas; "tez reconcile" gate'ni chetlab o'tmaydi** | E1 I-011/RC-1; VEK-2 BP-1; legacy #1 | Reconcile optimizatsiyasi **hech qachon** None=()=flat collapse qilmaydi | — | 🟠 HIGH (correctness) | Gate har session'da majburiy; RC-7 atomik | 🟢 HIGH | `positions_get` None vs () real broker xulqi: **YES** |
| **F5 — Cursorless deal query (F-C) → har reconcile window'ni qaytadan so'raydi (takroriy ish)** | VEK-1 F-C (cursor YO'Q); §2 | Window tor → arzon; HFT-rate'da O(N²) moyillik | — | 🟡 MEDIUM (post-MVP) | Scalping OK; HFT bo'lsa cursor-emulation post-MVP | 🟢 HIGH | history time-window real qaytarish hajmi: **YES** |
| **F6 — RC-7 re-drop + flapping connection → reconcile noldan qayta (availability, capacity emas)** | E1 RC-7/T8; §3 | Beqaror tarmoqda uzluksiz HALT (xavfsiz, lekin progress yo'q) | — | 🟡 MEDIUM | reconciliation_timeout + backoff + alert (E1); demo barqaror | 🟡 MEDIUM | flapping ostida reconcile real xulqi: **YES** |
| **F7 — Worst-case event-rate < 10 evt/s; circuit events edge-triggered → event storm yo'q** | §5; E5 MT-8 (cap-crossing); AL-1..7 | Monitoring volume ahamiyatsiz; AL dedup alert storm'ni ushlaydi | — | 🟢 LOW | Edge-triggered circuit events; CRITICAL never-suppress | 🟢 HIGH | NO |
| **F8 — Storage = bounded state (ES YO'Q) + monoton append audit/trade (~1M/yil) → archivable** | ADR-003; §6; ~1500 deal/kun | State o'smaydi; o'sish faqat append → retention/archive | — | 🟢 LOW | Retention policy; eski yil cold storage | 🟢 HIGH | NO |
| **F9 — Outbox backlog (RR-1) sekin/o'lik consumer'da o'sadi — liveness, capacity emas** | §6; RR-1 transactional outbox; E5 | Outbox drain consumer health'ga bog'liq | — | 🟢 LOW | Bounded retention + consumer health (E5 MT-10) | 🟡 MEDIUM | NO |
| **F10 — Drawdown HWM storage ahamiyatsiz (scalar), lekin DURABILITY majburiy (reset→circuit bypass)** | ADR-006 RF13; §6 | Hajm emas, co-commit (RR-1 atomik) muhim | ADR-006 **clarify** (storage = scalar, durability kritik) | 🟠 HIGH (capital) | Durable monoton peak, co-committed; single-writer | 🟢 HIGH | NO |
| **F11 — Single-writer throughput: worst-case eval ~100ms / 2s budjet → ~10-20x headroom** | §7 sanity check; lokal IPC ~ms | MVP capacity comfortable; single-writer throughput cap EMAS | — | 🟢 LOW | Single-account OK; o'lchov P10 founder-live'da | 🟢 HIGH | real IPC round-trip latency: **YES** |

---

## Live-validation backlog (Needs-live=YES)

| # | Live savol | Bog'liq finding | Nega muhim |
|---|------------|-----------------|------------|
| LV-1 | `positions_get` real broker'da None vs () aniq qaytaradimi (completeness gate) | F4 | Phantom closure gate ishlashini tasdiqlaydi (BP-1) |
| LV-2 | `history_deals_get(1 kun)` real qaytarish hajmi/vaqti | F2, F5 | Worst-case deal-volume farazini o'lchaydi |
| LV-3 | Bir reconcile session'ning real IPC round-trip latency (3-4 call) | F1, F11 | Single-writer headroom hisobini tasdiqlaydi |
| LV-4 | history server-time window query xulqi (timezone artefakti, F-C) | F5 | ServerTimeWindow naive-UTC xatosini istisno qiladi |
| LV-5 | flapping connection ostida reconcile RC-7 re-drop real xulqi | F6 | Availability (uzluksiz HALT) chegarasini o'lchaydi |
| LV-6 | order_send real latency (sync, lokal IPC) | F3, F11 | Serialize budjet va eval-cadence sig'imini tasdiqlaydi |

---

## DoD holati

| DoD bandi | Holat | Joy |
|-----------|-------|-----|
| Polling frequency (eval~2s / manage~5s / reconcile on-demand+periodic; lokal IPC) | ✅ | §1 |
| Worst-case deal volume (scalping → ~1500/kun; kunlik query kichik) | ✅ | §0, §2 |
| MT5 API limits (sync IPC, GIL, no-async order_send, 1 terminal/account → serialize) | ✅ | §4 |
| Reconciliation complexity (O(positions+orders+deals-in-window); completeness gate) | ✅ | §3 |
| Monitoring complexity (event projection volume) | ✅ | §5 |
| Storage growth (audit/outbox + trade records → bounded, archivable) | ✅ | §6 |
| Capacity assumptions (MVP = 1 account, 1-10 strategiya) | ✅ | §0, §7 (CAP-1..8) |
| Scaling risks (1-terminal/account, GIL, sync order_send → multi-process post-MVP) | ✅ | §4, §8 |
| Adversarial: qayerda buziladi / MVP blocker mi? | ✅ — **MVP capacity blocker YO'Q**; yagona arxitektura-risk = multi-account multi-process (post-MVP, ADR buzilmaydi) | §8, Findings |
| Findings (review board format) | ✅ — F1..F11 | Findings |
| Live-validation backlog (Needs-live=YES) | ✅ — LV-1..6 | Live-validation backlog |

> **Xulosa (review board verdikti):** VEK-6 hujjat-darajasida **FREEZE-ga tayyor**. **Hech qanday capacity blocker MVP'ni to'smaydi** (single-account, scalping, 1-10 strategiya → sync+GIL+single-writer'da 10-20x headroom). **Yangi Aggregate Root yoki Bounded Context MAJBUR BO'LMADI; ADR-001..007 buzilmaydi** (faqat ADR-004 cadence/single-writer va ADR-006 HWM-durability **clarify** qilinadi). Yagona arxitektura-darajadagi scaling devori — **multi-account multi-process** (F3) — domen model emas, **deployment topology** masalasi va **post-MVP**. 6 live-confirmation bandi (LV-1..6) load farazini o'zgartirmaydi — faqat aniq raqamlarni tasdiqlaydi (VEK-5 demo connection'dan keyin).

---
*Manba: VEK-1 (MT5 capability) + VEK-2 (BrokerPort) + E1 (ConnectionState/Reconciliation) + ADR-003/004/006/007 + 15_IMPLEMENTATION_PLAN. Kod yozilmadi.*
