# E2 / Artefact 1 — Strategy Lifecycle State Machine Spec

**Loyiha:** VektoriX · **Epic:** E2 — Strategy Lifecycle Validation · **Status:** DRAFT v1 (2026-06-20)
**Asos:** DL-014 (Strategy Instance = AR), DL-008 (paper majburiy), ADR-001/002/003, I-001…I-017, RunResult VO (DL-018)
**Cheklov:** Kod yo'q — faqat state machine, semantika, invariant.

> Strategy Instance lifecycle — Strategy module'dagi AR'ning holat mashinasi. Markaziy savol: *"Idea→backtest→paper→live yo'lini state leak, illegal transition, dead/orphan state, restart inconsistency'siz boshqara oladimi?"*

---

## 0. State model reconciliation (09 → E2)

09_DOMAIN_MODEL Session 1 dastlabki modeli E2 direktiva ro'yxatidan farq qiladi. E2 **direktiva modelini canonical** qabul qiladi va farqni hal qiladi:

| 09 (Session 1) | E2 (canonical) | Sabab |
|----------------|----------------|-------|
| PAPER_PAUSED + LIVE_PAUSED | **HALTED** (origin-tracked) | Bitta unified pause holati; origin ("qaysi active holatdan") atribut sifatida saqlanadi → soddaroq, kamroq state |
| BACKTEST_FAILED | **FAILED** (generalized) | Failure faqat backtest'da emas — paper/live'da ham. Yagona failure holati |
| (yo'q) | **RETIRED** (yangi) | RETIRING (jarayon) va ARCHIVED (cold terminal) orasidagi holat: trading tugadi, pozitsiyalar flat, lekin hali "warm" record |

> Bu reconciliation E2'ning birinchi natijasi. Yangi aggregat yoki BC EMAS — bir xil Strategy Instance AR'ning holatlari (ADR-001/002 buzilmaydi).

**Canonical 12 holat:** IDEA · BACKTESTING · BACKTEST_COMPLETE · PAPER_TRADING · PAPER_COMPLETE · LIVE · HALTED · RETIRING · **RETIRING_BLOCKED** · RETIRED · FAILED · ARCHIVED

> **E2 Pressure-Test refinement (R4):** RETIRING_BLOCKED — first-class holat (RETIRING'ning durable sub-holati). Account ConnectionState ≠ CONNECTED bo'lsa RETIRING → RETIRING_BLOCKED; reconnect → RETIRING; human manual close → RETIRED. Pozitsiyalar broker-side stops'da (E1 EX-4).

---

## 1. State diagram

```
  IDEA ──start backtest──► BACKTESTING ──pass──► BACKTEST_COMPLETE
   │                          │                      │   │
   │ abandon              fail│              promote │   │ re-run / abandon
   │                          ▼              (Gate-1)│   ▼
   │                       FAILED ◄───┐              │  BACKTESTING / ARCHIVED
   │                          │       │              ▼
   │                          │       │        PAPER_TRADING ◄──resume──┐
   │                          │   fail│           │   │   │             │
   │                          │       └───────────┤   │   │ pause       │
   │                          │                   │   │   ▼             │
   │                          │           complete│   │ HALTED(origin=PAPER)
   │                          │                   │   │   │ retire      │
   │                          │                   │   ▼   ▼             │
   │                          │           PAPER_COMPLETE  RETIRING ◄────┤
   │                          │              │   │            │         │
   │                          │     promote  │   │ extend     │ flat    │
   │                          │     (Gate-2  │   ▼            ▼         │
   │                          │      +human) │ PAPER_TRADING RETIRED    │
   │                          │              ▼                │         │
   │                          │            LIVE ◄──resume─────┼─────────┘
   │                          │ fail        │  │  │           │
   │                          └─────────────┤  │  │ pause     │
   │                                         │  │  ▼           │
   │                                  retire │  │ HALTED(origin=LIVE)
   │                                         │  │  │ retire    │
   │                                         ▼  ▼  ▼           ▼
   └──────────────────────────────────────► ARCHIVED ◄──── RETIRED
                                              ▲
                  (FAILED ──cleanup──► RETIRING if open positions, else ──► ARCHIVED)
```

---

## 2. State definitions

### IDEA
| | |
|---|---|
| **Maqsad** | Strategy Instance yaratilgan; Python strategiya + parametrlar belgilanmoqda. Hech narsa bajarilmagan |
| **Kirish sharti** | Yangi Strategy Instance (Tenant ostida, Account ref bog'lanishi mumkin) |
| **Chiqish sharti** | Backtest ishga tushirildi / strategiya tark etildi |
| **Allowed** | → BACKTESTING, → ARCHIVED |
| **Forbidden** | → PAPER_TRADING, → LIVE, → har qanday active holat (DL-008) |

### BACKTESTING
| | |
|---|---|
| **Maqsad** | Tarixiy ma'lumotda simulyatsiya; signal generatsiya; real ta'sir yo'q |
| **Kirish sharti** | IDEA yoki BACKTEST_COMPLETE (re-run) — inson ishga tushiradi |
| **Chiqish sharti** | Backtest tugadi (pass/criteria) yoki xato |
| **Allowed** | → BACKTEST_COMPLETE (RunResult PASS), → FAILED (xato/criteria fail) |
| **Forbidden** | → PAPER_TRADING (bevosita), → LIVE |

### BACKTEST_COMPLETE
| | |
|---|---|
| **Maqsad** | Backtest o'tdi; RunResult(BACKTEST, PASS) mavjud. Promotion kutilmoqda |
| **Kirish sharti** | BACKTESTING'dan, PASSING BACKTEST RunResult bilan (I-016) |
| **Chiqish sharti** | Paper'ga promote / qayta backtest / tark etish |
| **Allowed** | → PAPER_TRADING (Gate-1), → BACKTESTING (re-run), → ARCHIVED |
| **Forbidden** | → **LIVE (DL-008 — eng muhim taqiq)** |

### PAPER_TRADING
| | |
|---|---|
| **Maqsad** | Real bozor ma'lumoti; simulyatsiya execution (PaperBrokerAdapter); RunResult(PAPER) yig'ilmoqda |
| **Kirish sharti** | BACKTEST_COMPLETE'dan Gate-1 orqali |
| **Chiqish sharti** | Paper davri tugadi / pauza / xato / to'xtatish |
| **Allowed** | → PAPER_COMPLETE, → HALTED(origin=PAPER), → RETIRING, → FAILED |
| **Forbidden** | → LIVE (paper davri tugamasdan) |

### PAPER_COMPLETE
| | |
|---|---|
| **Maqsad** | Paper o'tdi; RunResult(PAPER, PASS) mavjud. Live promotion kutilmoqda |
| **Kirish sharti** | PAPER_TRADING'dan, PASSING PAPER RunResult bilan (I-016) |
| **Chiqish sharti** | Live'ga promote (gate + human) / paper'ni uzaytirish / tark etish |
| **Allowed** | → LIVE (Gate-2 + human), → PAPER_TRADING (extend), → ARCHIVED |
| **Forbidden** | Avtomatik → LIVE (human approval shart, PP-006) |

### LIVE
| | |
|---|---|
| **Maqsad** | Real (MVP: demo) kapital; real execution (MT5Adapter) |
| **Kirish sharti** | PAPER_COMPLETE'dan Gate-2 + human approval. **Bound Risk Policy shart (I-005)** |
| **Chiqish sharti** | Pauza / to'xtatish / kritik xato |
| **Allowed** | → HALTED(origin=LIVE), → RETIRING, → FAILED |
| **Forbidden** | → BACKTESTING, → PAPER_TRADING (orqaga yo'q) |

### HALTED
| | |
|---|---|
| **Maqsad** | Active holat (PAPER yoki LIVE) **vaqtincha to'xtatildi**. Yangi signal yo'q; **ochiq pozitsiyalar broker-side SL/TP'da** (E1) |
| **Kirish sharti** | PAPER_TRADING yoki LIVE'dan (inson, Risk Engine, yoki ConnectionState HALT). **`origin` atributi saqlanadi** |
| **Chiqish sharti** | Resume (origin'ga qaytish) / to'xtatish / xato |
| **Allowed** | → (origin: PAPER_TRADING yoki LIVE), → RETIRING, → FAILED |
| **Forbidden** | → ARCHIVED (ochiq pozitsiya bilan — RETIRING orqali, I-004); resume noto'g'ri origin'ga |

### RETIRING
| | |
|---|---|
| **Maqsad** | To'xtatish jarayoni; yangi signal yo'q; **ochiq pozitsiyalar yopilmoqda** (E1 Exit Order Lifecycle) |
| **Kirish sharti** | PAPER_TRADING / LIVE / HALTED / FAILED(open positions) |
| **Chiqish sharti** | Barcha pozitsiyalar flat |
| **Allowed** | → RETIRED (pozitsiyalar yopildi) |
| **Forbidden** | → LIVE (orqaga yo'q); → ARCHIVED (pozitsiyalar yopilmasdan) |
| **Sub-holat (E1)** | **RETIRING_BLOCKED** — Account HALTED bo'lsa close ketmaydi; pozitsiya broker-side stops'da; reconnect yoki human override kutiladi |

### RETIRED
| | |
|---|---|
| **Maqsad** | Trading tugadi, **barcha pozitsiyalar flat**, record hali "warm" (so'rovga ochiq, completed strategiya) |
| **Kirish sharti** | RETIRING'dan (pozitsiyalar flat tasdiqlangan) |
| **Chiqish sharti** | Cold storage'ga o'tkazish |
| **Allowed** | → ARCHIVED |
| **Forbidden** | → LIVE / PAPER (qayta tirilish yo'q — clone yangi IDEA) |

### FAILED
| | |
|---|---|
| **Maqsad** | Xato / abnormal termination (backtest xato, criteria fail, paper/live kritik xato) |
| **Kirish sharti** | BACKTESTING / PAPER_TRADING / LIVE / HALTED |
| **Chiqish sharti** | Agar ochiq pozitsiya bo'lsa → tozalash; aks holda terminal |
| **Allowed** | → RETIRING (**agar ochiq pozitsiya bo'lsa — naked position taqiqlanadi**), → ARCHIVED (pozitsiya yo'q bo'lsa) |
| **Forbidden** | → ARCHIVED (ochiq pozitsiya bilan — bu CRITICAL invariant) |

> ⚠️ **FAILED-with-open-positions** — eng nozik joy. FAILED holati terminal EMAS agar pozitsiya ochiq bo'lsa: u **RETIRING orqali** tozalanishi shart (E1 exit lifecycle). Aks holda naked position qoladi.
>
> **E2 Pressure-Test refinements (R2/R5):** (1) FAILED `failed_from` atribut saqlaydi (paper/live/backtest provenance — L-12). (2) FAILED→ARCHIVED (T25) faqat Account CONNECTED + broker-confirmed flat (L-10); UNKNOWN/disconnected pozitsiya → **default-deny** (OPEN deb hisoblanadi) → RETIRING.

### ARCHIVED
| | |
|---|---|
| **Maqsad** | Terminal, read-only record |
| **Kirish sharti** | IDEA / BACKTEST_COMPLETE / PAPER_COMPLETE / RETIRED / FAILED(no positions) |
| **Chiqish sharti** | Yo'q |
| **Allowed** | Yo'q (clone → yangi IDEA, yangi Strategy Instance) |
| **Forbidden** | Barchasi (I-001) |

---

## 3. Invariant'lar (E2 lifecycle)

| # | Invariant | Asos |
|---|-----------|------|
| L-1 | LIVE'ga faqat PASSING PAPER RunResult + human approval bilan kirish (Gate-2) | DL-008, I-002, I-016 |
| L-2 | PAPER'ga faqat PASSING BACKTEST RunResult bilan (Gate-1) | DL-008, I-003, I-016 |
| L-3 | BACKTEST_COMPLETE → LIVE **hech qachon** (state machine darajasida yo'l yo'q) | DL-008 |
| L-4 | HALTED `origin` atributini saqlaydi; resume faqat origin'ga | E2 reconciliation |
| L-5 | ARCHIVED faqat **flat** (ochiq pozitsiya yo'q) holatdan; FAILED/RETIRING ochiq pozitsiya bilan → RETIRING majburiy | I-004, naked-position taqiq |
| L-6 | LIVE bound Risk Policy'siz kirmaydi | I-005 |
| L-7 | LIVE parametrlari faqat Human Override + audit bilan o'zgaradi | I-006, PP-006 |
| L-8 | Har transition audit trail'da (kim/qachon/nega) Domain Event | I-007, PP-007 |
| L-9 | RETIRED → ARCHIVED'gacha record "warm"; ARCHIVED'dan keyin read-only | I-001 |
| **L-10** | FAILED → ARCHIVED (T25) faqat Account CONNECTED + broker-confirmed flat bo'lsa. Pozitsiya holati UNKNOWN/disconnected → **default-deny**: OPEN deb hisoblanadi → RETIRING (T24). Reconcile-before-lifecycle (E1 RR-5) termination fork'larga kengayadi | Pressure Test R2 (#5), E1 I-010/I-011/I-017 |
| **L-11** | RETIRING/FAILED-cleanup faqat **o'z** Strategy Instance'ining (strategy_instance_id mos) pozitsiyalarini yopadi; co-hosted strategiyalar tegilmaydi | **ADR-005** (R1, #1/#3) |
| **L-12** | FAILED `failed_from` atributini saqlaydi (HALTED origin'ga simmetrik) — audit uchun (paper/live/backtest provenance) | Pressure Test R5 (#2), L-8 |
| **L-13** | ConnectionState HALT (Account event) → o'sha Account'dagi hosted Strategy Instance'larni HALTED'ga proyeksiya qiladi (cross-aggregate HALT projection) | Pressure Test R3 (#4) |

---

## 4. 7 lifecycle xavfiga javob (oldindan)

| Xavf | State machine javobi |
|------|----------------------|
| State leak | Har state aniq allowed/forbidden ro'yxati; matrix (Artefakt 2) to'liq |
| Illegal transition | Forbidden ro'yxatlar + L-3 (BACKTEST→LIVE) + matrix |
| Dead state | Har state'ning kirish VA chiqishi bor (ARCHIVED terminal — ataylab) |
| Orphan state | RETIRED — RETIRING va ARCHIVED orasida (ataylab, dead emas) |
| Restart inconsistency | Artefakt 4 (Restart & Recovery) |
| RunResult inconsistency | Artefakt 3 (Promotion Gate) — stale/missing RunResult |
| Promotion ambiguity | Artefakt 3 — Gate semantikasi + policy chegarasi |

---
*Keyingi: [E2_LIFECYCLE_TRANSITION_MATRIX](E2_LIFECYCLE_TRANSITION_MATRIX.md) — to'liq state→state jadval.*
