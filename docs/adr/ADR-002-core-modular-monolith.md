# ADR-002 — CORE ichida modular monolith (Strategy ↔ Capital modullari + Shared Kernel)

**Status:** ✅ Accepted · **Sana:** 2026-06-20 · **Bog'liq:** ADR-001, A-006, DL-014, DL-015, [12_ARCHITECTURE](../12_ARCHITECTURE.md)

---

## Context

ADR-001 ikkala aggregatni (Strategy Instance + Account) bitta CORE context'ga joyladi. Endi ularning **ichki tashkil etilishi** kerak:
- Agar yagona, ajratilmagan model bo'lsa — ikki aggregat vaqt o'tib chigallashishi mumkin (entanglement).
- Agar darrov 2 BC'ga ajratilsa — A-006 zaiflashadi (ADR-001 rad etgan).
- Kerak: A-006'ni saqlash (bitta model/deploy) **va** kelajakda toza ajratishni arzon qilish.

## Decision

**CORE (Trading Lifecycle) ichida modular monolith.** Ikki ichki **modul**:

```
┌──────────── Trading Lifecycle Context (CORE, bitta deploy) ────────────┐
│                                                                         │
│   ┌─ STRATEGY moduli ─────┐         ┌─ CAPITAL moduli ──────────┐       │
│   │ Strategy Instance (AR)│         │ Account (AR)               │       │
│   │ Lifecycle state machine│         │ Position (entity)          │       │
│   │ RunResult VO           │         │ ConnectionState            │       │
│   │ Performance/WR          │         │ Reconciliation · Exposure  │       │
│   └────────┬───────────────┘         └──────────┬─────────────────┘       │
│            │     SEAM (faqat mediated coupling)  │                         │
│            │   Risk Policy (Domain Service) ─────┤                         │
│            │   Execution (Application Layer) ────┘                         │
│                                                                         │
│   ┌─ SHARED KERNEL (umumiy Value Object'lar) ─────────────────────┐     │
│   │ Money · Instrument(Symbol) · Price · Quantity · Signal ·       │     │
│   │ RiskDecision · Timestamp/TimeRange                             │     │
│   └────────────────────────────────────────────────────────────────┘     │
└─────────────────────────────────────────────────────────────────────────┘
```

**Seam qoidasi:** modullar bir-birining aggregatiga **to'g'ridan-to'g'ri kirmaydi** (no cross-module reach-in). Coordinatsiya faqat:
- **Risk Policy** (Domain Service) — `Signal` (Strategy'dan) + `Account snapshot` (Capital'dan) → `RiskDecision`
- **Execution** (Application Layer) — `RiskDecision` → `OrderRequest` → BrokerPort → fill → Capital'ni yangilaydi

Seam'ni kesib o'tuvchi tiplar (`Signal`, `RiskDecision`, `Account snapshot`, `Fill`) = Shared Kernel / Published Language.

## Consequences

**Ijobiy:**
- ✅ A-006 saqlanadi — bitta context, bitta model, bitta deploy.
- ✅ Toza seam → kelajakda Strategy va Capital'ni 2 alohida BC'ga ajratish **arzon** (founder'ning "future rework" xavfiga javob).
- ✅ Entanglement oldini oladi — modullar faqat mediated coupling.
- ✅ Domen modeliga mos: Strategy signal beradi, Capital kapitalni biladi, Risk/Execution ularni bog'laydi (09 invariantlari I-012/I-013 Account darajasida exposure koordinatsiyasi).

**Cheklov/savdo:**
- Intizom talab qiladi: seam'ni saqlash (cross-module aggregate reach-in taqiqlanadi) — code review/arxitektura test bilan.
- Shared Kernel umumiy egalik talab qiladi (ikki modul birga o'zgartiradi).

## Alternatives

- **Yagona ajratilmagan model:** rad etildi — ikki distinct aggregat vaqt o'tib chigallashadi.
- **Hozir 2 BC:** rad etildi (ADR-001) — A-006 zaiflashadi, glue xavfi.
