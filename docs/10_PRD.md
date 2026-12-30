# 10 — Product Requirements Document (PRD)

**Loyiha:** VektoriX · **Hujjat holati:** 🔒 Freeze-ready — v1 (2026-06-20) · MVP = "First Strategy To Live"

> Bu hujjat **nima** quriladi (workflow, feature, scope, NON-scope)ni belgilaydi. **Qanday** (arxitektura/tech) — keyingi hujjatlar. Har band mavjud qarorga (DL/PP/domen invariant) bog'langan — taxmin emas.

---

## MVP ta'rifi — "First Strategy To Live" (FSTL)

**Eng yupqa, lekin to'liq vertikal slice:** Founder **bitta** strategiya g'oyasini **bitta** Account (MT5 demo)da to'liq Trading Lifecycle bo'ylab o'tkazadi — idea → backtest → paper → live — Risk Engine va monitoring bilan.

**MVP muvaffaqiyati = ikki gipoteza isboti:**
- **R-006:** Founder o'zi live (demo) tradingga yetib boradi → platforma qiymati isbotlanadi
- **A-006:** Bitta domen modeli (Strategy Instance) backtest + paper + live'ni boshqaradi → "Trading OS" (glue platform emas)

---

## Birlamchi foydalanuvchi

**Founder** (yagona foydalanuvchi). Setup: MT5 demo account, $3000 virtual kapital. ICP keyin — real foydalanuvchi suhbatlaridan (02_PROBLEM_STATEMENT, A-001).

---

## Asosiy workflow — founder safari

```
1. Account ulash            → MT5 demo; ConnectionState aniq (Account aggregat)
2. Strategy Instance yaratish (IDEA) → strategiya + parametrlar
3. Risk Policy bog'lash      → Risk Parameters VO (LIVE'dan oldin majburiy, I-005)
4. BACKTEST                  → RunResult(BACKTEST) → BACKTEST_COMPLETE
5. PAPER_TRADING             → RunResult(PAPER) → PAPER_COMPLETE
6. LIVE (human-approved)     → demo kapital bilan real execution (PP-006)
7. Monitoring → REVIEW       → pozitsiya, P&L, risk holati, alert; Human Override
```

> Maqsad (01_VISION): foydalanuvchi **monitoring emas, review** qiladi. Tizim avtomatik ishlaydi, founder natijalar va istisnolarni ko'rib chiqadi.

---

## Scope — MVP'da BOR (har biri domenga bog'langan)

| # | Feature | Domen/Qaror asosi |
|---|---------|-------------------|
| F-1 | **Account ulash** — bitta MT5 broker account; ConnectionState; reconciliation; balance/margin/exposure | Account AR, DL-017, I-010/I-011 |
| F-2 | **Strategy Instance lifecycle** — to'liq 11-holat (IDEA→ARCHIVED), bitta strategiya, parametrlar. Strategiya = **Python kod** (`on_bar`/`on_tick`) | Strategy Instance AR, DL-014 |
| F-3 | **Backtest** — tarixiy ma'lumotda, RunResult(BACKTEST) ishlab chiqaradi | RunResult VO, DL-018 |
| F-4 | **Paper Trading** — real bozor ma'lumoti, simulyatsiya execution, RunResult(PAPER) | DL-008, I-003 |
| F-5 | **Live execution (MT5 DEMO only)** — signal → risk → order; server-side SL/TP. Real kapital NON-scope | DL-007, F-7 |
| F-6 | **Bir xil strategiya 3 muhitda** — backtest/paper/live'da o'zgarmas kod ishlaydi | A-006, DL-007 |
| F-7 | **Risk Engine** — har signal `evaluate` gate'dan o'tadi; exposure cap; capital preservation; bypass yo'q | PP-005, DL-006 |
| F-8 | **Human Override** — strategiyani pauza, pozitsiyani yopish, **flatten-now** (istalgan vaqt) | PP-006, DL-011 |
| F-9 | **Monitoring = Telegram Bot** — alertlar: Position Opened/Closed, Risk Rejected, Connection Lost, Flatten Executed, Daily Summary | 01_VISION |
| F-10 | **Observability** — har signal/order/risk-qaror/holat-o'tishi audit trail'da | PP-007, DL-012, I-007 |

---

## NON-Scope — MVP'da ataylab YO'Q (kechiktirilgan)

> ⚠️ Bular **arxitekturada hisobga olingan**, lekin MVP feature/UI sifatida qurilmaydi. Har biri sababi bilan.

| Yo'q | Sabab / qachon |
|------|----------------|
| Multi-tenant UI / multi-user | DL-003 arxitekturada bor, lekin MVP = 1 founder. Tenant UI keyin |
| Bir vaqtda ko'p broker / ko'p Account | MVP = 1 Account. N→1 dizayn tayyor; 2-account keyin |
| **Ko'p strategiya parallel** | MVP = 1 strategiya. Exposure koordinatsiya (I-012/I-013) dizayni tayyor, lekin MVP'da sinalmaydi |
| Copy trading / signal marketplace | PP non-scope (03_PRODUCT_PRINCIPLES); regulatory (R-004) |
| AI layer | DL-005 — optional, MVP'da yo'q (trading-first) |
| Portfolio aggregat / advanced analytics | D-7 DEFER |
| **Strategy DSL / Visual Builder / no-code authoring** | MVP strategiya = Python kod. DSL/builder scope'ni sekin kengaytiradi |
| **Web Dashboard** | MVP monitoring = Telegram Bot. Web dashboard POST-MVP |
| **Real-Money Trading** | MVP = MT5 demo only. Real kapital POST-MVP |
| Adaptive/agressiv risk sizing (legacy 20% pro-cyclical) | DL-006 ga zid (audit #8) — MVP konservativ sabit risk |

---

## Acceptance Criteria — MVP "Done" ta'rifi

MVP tugadi deyiladi, agar **hammasi** bajarilsa:

| # | Mezon | Manba |
|---|-------|-------|
| AC-1 | Founder 1 strategiyani idea→backtest→paper→live (demo) **to'liq** VektoriX orqali o'tkazadi | R-006 |
| AC-2 | Hech bir signal Risk Engine tasdig'isiz execution'ga yetmaydi (audit trail'da tekshiriladi) | PP-005 |
| AC-3 | BACKTEST→PAPER→LIVE state machine bilan majburlanadi — skip yo'q | DL-008, I-002/I-003 |
| AC-4 | **Bir xil strategiya kodi** backtest/paper/live'da o'zgarmasdan ishlaydi | A-006, DL-007 |
| AC-5 | Founder istalgan vaqt strategiyani pauza va pozitsiyani yopa oladi (**flatten-now**) | PP-006, DL-011 |
| AC-6 | Har signal/order/risk-qaror/holat-o'tishi audit trail'da (kim/qachon/nega) | PP-007, I-007 |
| AC-7 | Broker uzilganda tizim "flat" va "unreachable"ni ajratadi — **phantom closure yo'q** | I-010/I-011 (legacy CRITICAL tuzatildi) |
| AC-8 | Founder Telegram orqali signal/risk/order/event'larni kuzata oladi | F-9, PP-007 |
| AC-9 | MVP'da faqat **demo account** ishlatiladi — real-money execution mavjud emas | F-5 |

> AC-7 — legacy forensic audit'ning #1 CRITICAL xatosi (phantom closure)ga to'g'ridan-to'g'ri javob. MVP buni dizayndan boshlab hal qiladi.

---

## Qotirilgan MVP qarorlari (PRD darajasida)

| Qaror | Qiymat |
|-------|--------|
| Strategiya ifodasi | **Python kod** (`on_bar`/`on_tick`); DSL/builder NON-scope |
| Monitoring surface | **Telegram Bot**; web dashboard NON-scope |
| Live | **MT5 demo only**; real-money POST-MVP |

## Ochiq qolgan yagona muhim savol

| Savol | Daraja | Holat |
|-------|--------|-------|
| **RunResult PASS/FAIL policy** — strategiya backtest/paper'dan o'tdi deyish mezoni (min WR? max DD? min trades?) | Policy (product emas) | ⏳ Keyin — aniq sonlar policy sifatida belgilanadi. PRD faqat "pass/fail gate mavjud" deydi (I-016) |
| Backtest ma'lumot manbai (broker history / Dukascopy / CSV / Polygon) | Architecture | ⏳ 12_ARCHITECTURE — requirementga ta'sir qilmaydi |

---
*Oxirgi yangilanish: 2026-06-20 — MVP "First Strategy To Live"; Python/Telegram/Demo qotirildi*
