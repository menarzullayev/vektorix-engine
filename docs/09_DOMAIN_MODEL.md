# 09 — Domain Model

**Loyiha:** VektoriX  ·  **Hujjat holati:** 🔒 Tactical FROZEN — Session 2; E1 pressure-test refinement v2.1 (OrderIntent entity, RC-7, I-017) (2026-06-20)

> Bu hujjat kod, database yoki framework muhokama qilmaydi.
> Faqat **biznes domen** nuqtai nazaridan — nima, nima uchun, qanday qoida.

---

## Strategy Instance — State Machine

### Holatlar ro'yxati (11 ta)

| Holat | Qisqa ta'rif | Faol? |
|-------|-------------|-------|
| IDEA | Boshlang'ich nuqta. Strategiya g'oyasi mavjud, parametrlar sozlanmagan | Yo'q |
| BACKTESTING | Tarixiy ma'lumotlar asosida simulyatsiya ishlayapti | Ha |
| BACKTEST_FAILED | Backtest xato yoki minimal mezondan o'tmadi | Yo'q |
| BACKTEST_COMPLETE | Backtest o'tdi, paper tradingga tayyor | Yo'q (kutish) |
| PAPER_TRADING | Real bozor ma'lumotlari, simulyatsiya execution | Ha |
| PAPER_PAUSED | Paper trading vaqtincha to'xtatildi | Yo'q |
| PAPER_COMPLETE | Paper davri tugadi, live ga o'tish uchun ko'rib chiqish | Yo'q (kutish) |
| LIVE | Real kapital, real execution | Ha |
| LIVE_PAUSED | Signal generatsiya to'xtatildi. Ochiq pozitsiyalar hali bor | Yo'q |
| RETIRING | Yangi signal yo'q. Ochiq pozitsiyalar yopilmoqda | Ha |
| ARCHIVED | Terminal holat. O'qish mumkin, yozish taqiqlangan | Yo'q |

---

### State Diagram

```
IDEA
 │
 ├──[start backtest]──► BACKTESTING
 │                           │
 │              [pass]◄──────┤──────►[fail] BACKTEST_FAILED
 │                │                           │
 │                ▼                    [retry]─┘  [abandon]
 │         BACKTEST_COMPLETE                            │
 │                │                                     │
 │         [start paper]                                │
 │                │                                     │
 │                ▼                                     │
 │         PAPER_TRADING ◄──[resume]──PAPER_PAUSED      │
 │                │                        ▲            │
 │           [pause]──────────────────────┘│            │
 │                │                        │            │
 │          [complete]                 [abandon]        │
 │                │                        │            │
 │                ▼                        │            │
 │         PAPER_COMPLETE                  │            │
 │           │        │                   │            │
 │    [go live] [extend paper]         ───┘            │
 │           │        │                                │
 │           ▼        └──► PAPER_TRADING               │
 │         LIVE ◄──[resume]──LIVE_PAUSED               │
 │           │                    ▲                    │
 │      [pause]───────────────────┘                    │
 │           │                                         │
 │      [retire]                                       │
 │           │                                         ▼
 │           └──────────► RETIRING ──[positions closed]──► ARCHIVED ◄──[abandon any]
 │
 └──[abandon]──────────────────────────────────────────────────────────► ARCHIVED
```

---

### Har bir holatning to'liq tavsifi

#### IDEA
**Ta'rif:** Strategy Instance yaratilgan, lekin hech narsa bajarilmagan. Strategiya g'oyasi — ism, maqsad, taxminiy parametrlar.

**Kirish sharti:** Yangi Strategy Instance yaratilishi.

**Chiqish yo'llari:**
- → BACKTESTING: Inson backtest ni ishga tushiradi
- → ARCHIVED: Inson strategiyani tashlab ketadi

**Taqiqlangan o'tishlar:** → PAPER, → LIVE, → har qanday boshqa holat

**Human Override:** Istalgan vaqt ARCHIVED ga yuborish mumkin

**Risk Engine:** Faol emas

---

#### BACKTESTING
**Ta'rif:** Tarixiy ma'lumotlar bo'yicha signal generatsiya va simulyatsiya ishlayapti. Hech qanday real bozor ta'siri yo'q.

**Kirish sharti:** IDEA yoki BACKTEST_FAILED holatidan inson tomonidan ishga tushirilgan.

**Chiqish yo'llari:**
- → BACKTEST_COMPLETE: Tizim — backtest minimal mezonlarni qondirdi
- → BACKTEST_FAILED: Tizim — backtest xato yoki mezonlardan o'tmadi

**Taqiqlangan o'tishlar:** → LIVE, → PAPER_TRADING (bevosita)

**Human Override:** Ishlayotgan backtest bekor qilinishi mumkin (→ IDEA yoki → ARCHIVED)

**Risk Engine:** Faol emas. Tarixiy ma'lumotlar — real kapital xavfi yo'q.

---

#### BACKTEST_FAILED
**Ta'rif:** Backtest tugadi, lekin muvaffaqiyatsiz. Inson qaror qabul qilishi kerak.

**Kirish sharti:** BACKTESTING dan tizim tomonidan.

**Chiqish yo'llari:**
- → BACKTESTING: Inson — parametrlarni tuzatib qayta sinab ko'radi
- → ARCHIVED: Inson — strategiyani tark etadi

**Taqiqlangan o'tishlar:** → PAPER, → LIVE, → BACKTEST_COMPLETE

**Human Override:** Faqat "retry" yoki "abandon" — boshqa yo'l yo'q

**Risk Engine:** Faol emas

---

#### BACKTEST_COMPLETE
**Ta'rif:** Backtest mezonlardan o'tdi. Ko'rib chiqish holati — inson paper tradingni boshlashga ruxsat berishi kerak.

**Kirish sharti:** BACKTESTING dan tizim tomonidan (mezonlar qondirilgan).

**Chiqish yo'llari:**
- → PAPER_TRADING: Inson — paper tradingni boshlaydi
- → BACKTESTING: Inson — boshqa parametrlar bilan qayta sinab ko'rmoqchi
- → ARCHIVED: Inson — strategiyani tark etadi

**Taqiqlangan o'tishlar:** → LIVE (**DL-008 — eng muhim taqiq**)

**Human Override:** LIVE ga o'tib bo'lmaydi — bu politsiya emas, **arxitektura chekovi**

**Risk Engine:** Faol emas

---

#### PAPER_TRADING
**Ta'rif:** Real bozor ma'lumotlari asosida signal generatsiya ishlayapti. Execution simulyatsiya — real kapital yo'q.

**Kirish sharti:** BACKTEST_COMPLETE dan inson tomonidan. Yoki PAPER_PAUSED dan resume.

**Chiqish yo'llari:**
- → PAPER_PAUSED: Inson yoki Risk Engine
- → PAPER_COMPLETE: Inson — paper davri tugallandi deb qaror qabul qiladi
- → ARCHIVED: Inson — strategiyani tark etadi

**Taqiqlangan o'tishlar:** → LIVE (paper davri tugamay)

**Human Override:** Istalgan vaqt pauza yoki abandon

**Risk Engine:** Faol (validatsiya rejimi). Signal → Risk Engine → Simulyatsiya Execution. Agar risk qoidasi buzilsa → PAPER_PAUSED.

---

#### PAPER_PAUSED
**Ta'rif:** Paper trading vaqtincha to'xtatildi. Ma'lumotlar saqlanadi, simulyatsiya emas.

**Kirish sharti:** PAPER_TRADING dan (inson yoki Risk Engine tomonidan).

**Chiqish yo'llari:**
- → PAPER_TRADING: Inson — davom ettiradi
- → ARCHIVED: Inson — tark etadi

**Taqiqlangan o'tishlar:** → LIVE, → PAPER_COMPLETE (pauza holatida)

**Human Override:** Resume yoki abandon

**Risk Engine:** Faol emas (to'xtatilgan)

---

#### PAPER_COMPLETE
**Ta'rif:** Paper davri tugadi. Inson natijalarni ko'rib chiqadi va live ga o'tish yoki tark etish qarorini qabul qiladi.

**Kirish sharti:** PAPER_TRADING dan inson tomonidan.

**Chiqish yo'llari:**
- → LIVE: Inson — natijalar qoniqarli, real kapitalga o'tish tasdiqlandi
- → PAPER_TRADING: Inson — paper davrini uzaytirmoqchi
- → ARCHIVED: Inson — natijalar qoniqarsiz

**Taqiqlangan o'tishlar:** Avtomatik → LIVE (har doim inson tasdiqlashi shart)

**Human Override:** Qaror faqat insonda

**Risk Engine:** Faol emas

---

#### LIVE
**Ta'rif:** Real kapital, real execution. VektoriX ning operatsion holati.

**Kirish sharti:** PAPER_COMPLETE dan inson tasdiqlashi. Yoki LIVE_PAUSED dan resume.

**Chiqish yo'llari:**
- → LIVE_PAUSED: Inson yoki Risk Engine
- → RETIRING: Inson — strategiyani to'xtatmoqchi, ochiq pozitsiyalar bor

**Taqiqlangan o'tishlar:** → BACKTEST (orqaga qaytib bo'lmaydi), → PAPER_TRADING

**Human Override:** Istalgan vaqt pauza yoki retire

**Risk Engine:** To'liq kuchda. Signal → Risk Engine → [✅] → Execution. Risk chegarasi buzilsa → LIVE_PAUSED. Kapital saqlanishi uchun favqulodda holat → RETIRING.

---

#### LIVE_PAUSED
**Ta'rif:** Signal generatsiya to'xtatildi. **Muhim:** ochiq pozitsiyalar hali mavjud — ular yopilmagan.

**Kirish sharti:** LIVE dan (inson yoki Risk Engine tomonidan).

**Chiqish yo'llari:**
- → LIVE: Inson — davom ettiradi
- → RETIRING: Inson — pozitsiyalarni yopib, strategiyani to'xtatadi

**Taqiqlangan o'tishlar:** → ARCHIVED (ochiq pozitsiyalar mavjud bo'lganda — avval RETIRING orqali)

**Human Override:** Resume yoki retire

**Risk Engine:** Monitoring rejimida — ochiq pozitsiyalarni kuzatadi, yangi signal qabul qilmaydi.

---

#### RETIRING
**Ta'rif:** Yangi signal generatsiya to'xtatildi. Execution Engine ochiq pozitsiyalarni yopmoqda. Bu — to'liq to'xtashdan oldingi tartibli chiqish holati.

**Kirish sharti:** LIVE yoki LIVE_PAUSED dan inson tomonidan.

**Chiqish yo'llari:**
- → ARCHIVED: Tizim — barcha pozitsiyalar yopildi

**Taqiqlangan o'tishlar:** → LIVE (RETIRING boshlangandan keyin orqaga yo'q)

**Human Override:** Pozitsiyalar yopilishini tezlashtirish mumkin. Bekor qilib bo'lmaydi.

**Risk Engine:** Monitoring — pozitsiyalar yopilishini kuzatadi.

---

#### ARCHIVED
**Ta'rif:** Terminal holat. Strategiya tarixi saqlanadi, o'qish mumkin, hech qanday o'zgartirish yo'q.

**Kirish sharti:** Istalgan holatdan "abandon" yoki RETIRING'dan to'liq tugash.

**Chiqish yo'llari:** Yo'q.

**Taqiqlangan o'tishlar:** Barchasi.

**Human Override:** Arxivlangan strategiyani "clone" qilib yangi IDEA yaratish mumkin — lekin bu yangi Strategy Instance, shu emas.

**Risk Engine:** Faol emas.

---

## Invariantlar

| # | Invariant | Manba |
|---|-----------|-------|
| I-001 | ARCHIVED — terminal holat. Chiqish yo'q. | PP-007 (audit trail) |
| I-002 | LIVE ga o'tish uchun PAPER_COMPLETE tasdiqlangan bo'lishi shart | DL-008 |
| I-003 | PAPER_TRADING ga o'tish uchun BACKTEST_COMPLETE bo'lishi shart | DL-008 |
| I-004 | LIVE_PAUSED — ochiq pozitsiyalar bor. ARCHIVED ga bevosita o'tib bo'lmaydi | PP-006, DL-006 |
| I-005 | Risk Policy bog'lanmagan Strategy Instance LIVE ga o'ta olmaydi | DL-006 |
| I-006 | LIVE holatida parametrlar faqat Human Override bilan o'zgartiriladi va log da qayd etiladi | PP-006, PP-007 |
| I-007 | Har holat o'tishi audit trail da qayd etiladi (kim, qachon, sabab) | PP-007, DL-012 |

---

## DL-008 (Paper Trading majburiy) qanday majburlanadi

```
Taqiqlangan zanjirlar (arxitektura darajasida):

IDEA             ──────────────────────────────► LIVE  ❌
BACKTESTING      ──────────────────────────────► LIVE  ❌
BACKTEST_FAILED  ──────────────────────────────► LIVE  ❌
BACKTEST_COMPLETE─────────────────────────────► LIVE  ❌
PAPER_TRADING    ──────────────────────────────► LIVE  ❌
PAPER_PAUSED     ──────────────────────────────► LIVE  ❌

Yagona ruxsat etilgan yo'l:
BACKTEST_COMPLETE → PAPER_TRADING → PAPER_COMPLETE → LIVE  ✅
```

Bu cheklovlar **politsiya** (qoida yozish) emas — **state machine** (yo'l yo'q).
Arxitektura darajasida LIVE ga boshqa yo'l mavjud emas. Human Override ham bu yo'lni ochmaydi.

---

## A-006 belgilari

**A-006:** Trading Lifecycle yagona domen model orqali boshqarilishi mumkin?

### A-006 ni tasdiqlovchi belgilar ✅

- Bitta Strategy Instance obyekti IDEA dan ARCHIVED gacha o'z identitetini saqlaydi
- Bir xil atributlar (parametrlar, performance metrikalar, Risk Policy ref) barcha holatlarda mavjud
- Holat o'tishlari bir xil biznes qoidalarga bo'ysunadi — holat qanday bo'lishidan qat'i nazar
- BACKTEST, PAPER, LIVE — bir xil Strategy Instance ning uch holati, uch alohida obyekt emas

### A-006 ni rad etuvchi belgilar ⚠️

- BACKTESTING tarixiy ma'lumot kerak; PAPER va LIVE real-time ma'lumot — bu **boshqa collaborator**
- PAPER Execution va LIVE Execution tamoman boshqa tizim (simulyatsiya vs real broker)
- Agar Strategy Instance har uch holatdagi *qanday* ishlashini bilsa → God Object → A-006 muvaffaqiyatsiz

### Tavsiya: A-006 ni himoya qiluvchi arxitektura yo'li

```
Strategy Instance biladi:       Strategy Instance bilmaydi:
────────────────────────        ───────────────────────────
Hozirgi holat (state)           Backtest qanday ishlaydi
O'tish qoidalari                Paper execution qanday amalga oshadi
Parametrlar                     Live broker bilan qanday gaplashiladi
Performance metrikalar
Risk Policy ref
Holat o'tish tarixi
```

Boshqa tizimlar Strategy Instance *holatini* o'qib, o'z ishini qiladi:
- BacktestEngine → Strategy Instance (BACKTESTING holatida) ga signal yozadi
- PaperEngine → Strategy Instance (PAPER_TRADING holatida) dan signal o'qiydi
- LiveEngine → Strategy Instance (LIVE holatida) dan signal o'qiydi

**Agar bu ajratish ishlasa → A-006 tasdiqlangan. Bir domen modeli — uch muhit.**

---

## Xulosa: Strategy Instance Aggregate Root bo'la oladimi?

**Ha — quyidagi shartlarda:**

| Shart | Baholash |
|-------|----------|
| O'z holat mashinasini boshqaradi | ✅ — 11 holat, aniq o'tish qoidalari |
| DL-008 ni majburlaydi | ✅ — arxitektura darajasida, politsiya emas |
| I-001..I-007 invariantlarini himoya qiladi | ✅ |
| Identitetini butun lifecycle davomida saqlaydi | ✅ |
| Boshqa aggregatlardan mustaqil | ✅ (Account bilan faqat ref orqali) |
| Haddan tashqari katta (God Object) bo'lmaydi | ✅ — *agar* "qanday" emas, "qaysi holat" ni bilsa |

**Yo'q — quyidagi xato qilinsa:**

Strategy Instance BacktestEngine, PaperEngine, LiveEngine logikasini o'z ichiga olsa — bu Aggregate Root emas, God Object.

**Qaror:** Strategy Instance — **birinchi Aggregate Root**.
Account — **ikkinchi Aggregate Root** (kapital va risk konteksti).
Ular bir-birini biladi — lekin biri boshqasini boshqarmaydi.

---

---

# Session 2 — Aggregatlar (forensic audit dalili bilan)

> Bu bo'lim [DOMAIN_DISCOVERY_EVIDENCE.md](DOMAIN_DISCOVERY_EVIDENCE.md) dagi dalillarga (E-001…E-012) tayanadi. Har qaror dalil bilan tasdiqlangan.

## Aggregat xaritasi

```
┌─────────────────────────────┐        ┌─────────────────────────────┐
│  Strategy Domain             │        │  Capital Domain              │
│  ───────────────             │        │  ─────────────               │
│  ◆ Strategy Instance (AR)    │ ──ref→ │  ◆ Account (AR)              │
│    ├─ Lifecycle State (11)   │        │    ├─ Balance / Equity        │
│    ├─ Parameters             │        │    ├─ Margin / Exposure       │
│    ├─ Performance / WR  (D-6) │        │    ├─ ConnectionState  (D-5)  │
│    ├─ Risk Policy ref         │        │    ├─ Position[] (projection) │
│    └─ Execution state (POI…)  │        │    │      (D-2, entity)       │
│                               │        │    └─ Reconciliation          │
└─────────────────────────────┘        └─────────────────────────────┘
         │                                          │
         │  Signal → [ Risk Policy ] → Execution    │
         │           (Domain Service, D-3)           │
         └──────────────────────────────────────────┘
            N Strategy Instance ──→ 1 Account  (O-2 ✅)
```

VektoriX da **ikki Aggregate Root**: Strategy Instance (Strategy domain) va Account (Capital domain). Ular bir-birini **ref orqali** biladi — biri boshqasini boshqarmaydi.

## Strategy Instance ↔ Account cardinality (O-2 ✅)

**Qaror:** **N Strategy Instance → 1 Account.** Har Strategy Instance aniq bitta Account'da ishlaydi; bitta Account ko'p Strategy Instance'ni hostlaydi.

**Sabab:** Vision'ga mos (bitta account'da 5-10 strategiya parallel, founder'ning bitta MT5 demo'si). Execution routing sodda: strategiya → o'z account'i. 1→N (copy trading) — DEFER (dalil yo'q).

**🔴 Muhim domen oqibati — Exposure Account darajasida koordinatsiya qilinadi:**
```
total_exposure_cap = PER-ACCOUNT (bitta strategiya emas)
   ↓
Account o'zining barcha Strategy Instance'lari bo'ylab exposure'ni
koordinatsiya/allokatsiya qiladi — strategiyalar yagona kapital budjetini bo'lishadi.
```

| # | Invariant (yangi) | Dalil |
|---|-------------------|-------|
| I-012 | Account'ning jami exposure'i — uning **barcha** Strategy Instance'lari yig'indisi; `total_exposure_cap` butun Account uchun, bitta strategiya uchun emas | O-2, E-003 |
| I-013 | Yangi exposure ochish — Account budjetida bo'sh joy bo'lsagina (strategiyalar orasida atomik tekshiruv) | DL-006, audit #6 |

> ⚠️ Audit #6 (batched signals stale snapshot → max_concurrent buzildi) — bu aynan exposure koordinatsiyasi **atomik bo'lmaganda** nima bo'lishini ko'rsatadi. Legacy global `max_concurrent=1` bilan bu muammoga duch kelmagan; VektoriX N strategiya/account bilan buni Account darajasida atomik hal qilishi shart.

## Account = Broker Account (O-1 ✅)

**Qaror:** **Account = Broker Account** (aniq bir broker/exchange account: MT5 #123456, Binance #ABC, IBKR #XYZ). Account = "tenant capital container" EMAS.

**Sabab:** Provider, Adapter, Execution, Reconciliation, ConnectionState, Margin — hammasi aniq bir broker-account atrofida aylanadi (E-002…E-008). Demak ular shu chegarani belgilaydi. DDD-toza. Vision'dagi "turli brokerlar" — Tenant ostidagi turli Account'lar, N↔N murakkabligisiz.

**Ierarxiya:**
```
Tenant  (ownership boundary, DL-003 multi-tenant)
 ├─ Account[]          (= Broker Account; har biri 1 Provider/Adapter'ga bog'langan)
 │    ├─ MT5 #123456   → MT5 adapter,   ConnectionState(MT5)
 │    ├─ Binance #ABC  → Binance adapter, ConnectionState(Binance)
 │    └─ IBKR #XYZ     → IBKR adapter
 └─ Strategy Instance[]  (har biri o'z Tenant'ining bitta Account'iga ref — N→1)
```

**Oqibatlar:**
- **Provider binding:** har Account aniq bitta Provider/Adapter'ga bog'langan (DL-004). ConnectionState — o'sha brokerga ulanish.
- Multi-broker = Tenant ostida ko'p Account, har biri o'z adapter'i bilan. Strategy Instance bittasini tanlaydi.

| # | Invariant (yangi) | Manba |
|---|-------------------|-------|
| I-014 | Strategy Instance faqat **o'z Tenant'iga** tegishli Account'ga ref qila oladi | O-1, DL-003 |
| I-015 | Har Account aniq bitta Provider/Adapter'ga bog'langan; cross-provider Account yo'q | O-1, DL-004 |

> Tenant — ownership boundary (DL-003). Uning to'liq aggregat sifatida modellashuvi (users, billing, RBAC) — multi-tenancy arxitektura bosqichi.

---

## Aggregate Root #2 — Account (D-1)

**Dalil:** E-003 (reconciliation + margin + exposure + equity legacy'da shu nuqtada birlashadi), E-005 (source of truth), E-006.

**Account biladi:**
| Atribut | Izoh | Dalil |
|---------|------|-------|
| Balance / Equity | Kapital holati | E-003 |
| Margin / Margin level | Risk konteksti (legacy: 500% floor) | E-003 (`policy.py:109`) |
| Exposure | Ochiq pozitsiyalardan hisoblangan jami risk | E-003 (`live.py:250`) |
| **ConnectionState** | Broker erishiladimi? "flat" ≠ "unreachable" | **D-5/O-4** |
| Position[] | Ochiq pozitsiyalar — **projection** (pastda) | E-001 |
| **OrderIntent[]** | In-flight order'lar — durable **Entity** (9-holat machine). Submit'dan oldin **lokal-authoritative**, reconcile'dan keyin broker truth | **ADR-004** (E1 Pressure Test #4) |
| Reconciliation | Broker ↔ lokal holat moslashtirish (Reconciliation Session VO, atomik) | E-003, E-005, RC-7 |

> **E1 refinement (pressure test):** Account endi `OrderIntent[]` + `Position[]` egadi (ADR-004 — yangi aggregat emas, Capital module ichida Entity). Yangi invariantlar: RC-7 (reconcile atomicity), I-017 (no snapshot while ≠ CONNECTED).
>
> **E2 refinement (pressure test):** OrderIntent va Position `strategy_instance_id` tag oladi (**ADR-005**) — N→1'da qaysi strategiya ochgan. RETIRING/FAILED-cleanup per-instance (L-11) — co-hosted strategiyalar tegilmaydi.
>
> **E3 refinement (pressure test):** Account Risk State = two-class (**ADR-006**): exposure+daily-loss broker-RECONCILED; **Drawdown HWM (peak_equity) = durable local-authoritative** (persisted, monotone, restart'da RAISE-only — drawdown circuit reset bo'lmaydi). Risk Policy = stateless Domain Service (D-3). Exposure truth = Account.
>
> **E4 refinement (pressure test):** OrderIntent duplicate (1 key → N position, non-idempotent broker) → **FILLED_DEDUPED** terminal + DiscoveredTickets VO + deterministik selection (**ADR-007**). Execution = App Layer; order/fill/position truth = broker; UNKNOWN = honest state (key-lookup hal qiladi). Exit-direction states (E1 3b) flatten/dedup uchun amal qiladi (reversal guard).
>
> **E5 refinement (pressure test, yangi ADR yo'q):** Core **circuit-transition Domain Events** chiqaradi (DailyLoss/Drawdown CircuitOpened/Closed/Rearmed) — cap-crossing event-producing (per-signal RiskHalted emas), monitoring "silent circuit"ni oldini olish uchun. Command ledger (server-minted nonce + monotonic sequence + admin user-id) = Account-owned durable state (ADR-004 precedent). Monitoring & Control = supporting context (projection-only, write-path yo'q).

**Account himoya qiladigan invariantlar (yangi):**
| # | Invariant | Manba/Dalil |
|---|-----------|-------------|
| I-008 | Exposure `total_exposure_cap` dan oshmaydi | DL-006, E-003 |
| I-009 | Margin level floor dan pastga tushsa — yangi exposure rad etiladi | DL-006, E-003 |
| I-010 | **ConnectionState=UNREACHABLE bo'lganda Position projection "authoritative" deb hisoblanmaydi** — reconciliation kutiladi | **E-005 (phantom closure bug)** |
| I-011 | "broker flat" va "broker jim" ajratilishi shart — reconciliation faqat ishonchli snapshot'da yopadi | E-005, E-001 |

> 🔴 **ConnectionState — Account ichida** (D-5 qaror). Alohida Session/Connection aggregat **DEFER** (O-4) — hozircha dalil yo'q.

---

## Position — Projection / Entity (D-2)

**Dalil:** E-001 (Position brokerda yashaydi; lokal DB — sinxronlangan projection), E-005.

- Position **Aggregate Root EMAS** — Account ichidagi **entity/projection**.
- Authoritative manba = broker. Lokal Position — reconciled projection.
- Position mustaqil biznes qaror qabul qilmaydi: Execution ochadi, broker/adaptive-exit yopadi, monitor kuzatadi.
- Bu I-004 invariantni tasdiqlaydi (LIVE_PAUSED + ochiq pozitsiya → to'g'ridan ARCHIVED yo'q, RETIRING orqali).

> Legacy'ning eng katta xatosi: projection'ni authoritative deb hisoblash → phantom closure (audit #3 CRITICAL). VektoriX: I-010/I-011 buni oldini oladi.

---

## Risk Policy — Domain Service + Value Object (D-3)

**Dalil:** E-002 (`RiskPolicy.evaluate` stateless sof funksiya).

```
Risk Policy = Domain Service (stateless)
   evaluate(signal, account_snapshot) → RiskDecision(approved | rejected, sizing)

Risk Parameters = Value Object (immutable)
   tier jadvali · caps · floors · SL band
   → Strategy Instance'ga bog'lanadi (I-005)
```

- Risk Policy **Aggregate EMAS** — holatsiz baholash xizmati.
- Risk *parametrlari* — Value Object (o'zgarmas konfiguratsiya).
- **Performance/WR holati Risk Policy'da EMAS** — u Strategy Instance ichida (D-6).

---

## Performance / WR holati — Strategy Instance ichida (D-6)

**Dalil:** E-006 (legacy'da rolling-WR **global** edi — bitta `risk_state.json` — multi-strategy uchun noto'g'ri).

- Har Strategy Instance o'z performance/WR tarixini saqlaydi.
- Adaptive sizing (agar bo'lsa) shu per-strategy WR'dan oziqlanadi.
- Bu Strategy Instance atributlariga qo'shiladi (Session 1): parametrlar, performance/WR, Risk Policy ref, execution state.

> 🟡 Eslatma: legacy pro-cyclical 20% WR-sizing **DL-006 ga zid** (audit #8). VektoriX WR'ni *tracking* uchun ishlatadi; agressiv up-sizing emas.

---

## Strategy Instance — Execution State (E-007)

**Dalil:** E-007 (legacy POI cooldown faqat xotirada → restart dublikat pozitsiya).

- "Nima bajarilgan" (qaysi signal/POI act qilingan) — **persistent** bo'lishi va Strategy Instance lifecycle qismi bo'lishi shart.
- Restart idempotency'ni buzmasligi kerak (legacy buzgan).

## Strategy Instance — RunResult (BacktestResult / PaperResult)

**Qaror:** **RunResult = immutable Value Object**, `mode = BACKTEST | PAPER` (simmetrik). Strategy Instance o'z RunResult **tarixini** egallaydi.

- RunResult: metrics (WR, max drawdown, P&L, Sharpe, trade count, period, **params snapshot**, mode, timestamp). O'zgarmas.
- Strategy Instance ko'p RunResult saqlashi mumkin (BACKTEST_COMPLETE → qayta BACKTESTING yangi parametr bilan → yangi RunResult).
- **Lifecycle gate'lar uni o'qiydi:**
  - I-003 (→ PAPER_TRADING) → o'tgan **BACKTEST** RunResult talab qiladi
  - I-002 (→ LIVE) → o'tgan **PAPER** RunResult talab qiladi
- Og'ir per-trade detal (to'liq trade ro'yxati) = **tashqi read-projection** (aggregat ICHIDA emas) → aggregat kichik qoladi.

| # | Invariant (yangi) | Manba |
|---|-------------------|-------|
| I-016 | Lifecycle gate (I-002/I-003) tegishli `mode`'dagi **o'tgan** RunResult bo'lsagina o'tadi | DL-018, DL-008 |

---

## Domain Events (D-4)

**Dalil:** E-004 (legacy `events` jadvali + EventType scaffolded, lekin **o'lik**), E-009, E-012.

Tabiiy domen hodisalari (audit trail PP-007 + integratsiya):

| Event | Tabiiy chegara | Dalil |
|-------|---------------|-------|
| `SignalGenerated` / `SignalRejected(reason)` | Strategy → Risk | E-009 (`accepted`/`rejection_reason` persist) |
| `OrderPlaced` / `OrderFailed` | Execution | E-008 |
| `PositionOpened` / `PositionClosed` | Account projection | E-001 |
| `RiskLimitBreached` | Risk Policy | DL-006 |
| `ConnectionLost` / `ConnectionRestored` | Account ConnectionState | E-005 |
| `StrategyStateChanged(from→to)` | Strategy Instance lifecycle | DL-014, I-007 |
| `KillSwitchToggled` / `HumanOverride` | Human Override | E-012 |

> ⚠️ **Domain Events ulanishi SHART** (legacy'da o'lik edi). Event-sourced (truth) yoki audit-log (projection) — bu **O-3 arxitektura qarori**, keyingi bosqich.

---

## Settled qarorlar xulosasi (Session 2)

| # | Qaror | Holat |
|---|-------|-------|
| D-1 | Account = ikkinchi Aggregate Root | ✅ |
| D-2 | Position = projection/entity (Account ichida) | ✅ |
| D-3 | Risk Policy = Domain Service + Risk Parameters VO | ✅ |
| D-4 | Domain Events kerak (ulanishi shart) | ✅ |
| D-5 | Source of Truth: broker authoritative + **ConnectionState Account ichida** | ✅ |
| D-6 | Performance/WR = Strategy Instance ichida | ✅ |
| D-7 | Portfolio = DEFER | ✅ |
| O-2 | Strategy Instance ↔ Account = **N→1** | ✅ DL-016 |
| O-1 | Account = **Broker Account** (Tenant → Accounts[]) | ✅ DL-017 |
| — | BacktestResult = **RunResult VO** (Strategy Instance ichida) | ✅ DL-018 |
| O-4 | Session/Connection alohida aggregat = DEFER | ✅ |

---

## Domain Model — tactical qatlam YAKUNLANDI ✅

Barcha domen aggregatlari, entity, VO, cardinality, invariantlar (I-001…I-016) va domain events aniqlandi:
- **Aggregate Roots:** Strategy Instance, Account
- **Entity/Projection:** Position (Account ichida)
- **Value Objects:** Risk Parameters, RunResult
- **Domain Service:** Risk Policy
- **Cardinality:** N Strategy → 1 Account; Account = Broker Account; Tenant → Accounts[]
- **Boundary:** broker authoritative + ConnectionState (Account ichida)

**Arxitektura bosqichiga qoldirilgan (domen emas):**
- O-3 — Domain Events: event-sourced (truth) yoki audit-log (projection)?
- O-4 — Session/Connection alohida aggregat?
- O-1 davomi — Tenant aggregati to'liq modellashuvi (users, billing, RBAC)
- D-7 — Portfolio aggregati

---
*Oxirgi yangilanish: 2026-06-20 — Session 2 YAKUN: ikki Aggregate Root (Strategy Instance + Account), N→1 cardinality, Account=Broker Account, Position projection, Risk Policy Service/VO, RunResult VO, Domain Events, I-001…I-016*
