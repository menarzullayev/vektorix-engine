# ADR-001 — Trading Lifecycle = yagona Core Bounded Context

**Status:** ✅ Accepted · **Sana:** 2026-06-20 · **Bog'liq:** A-006, R-001, DL-004, DL-007, [12_ARCHITECTURE](../12_ARCHITECTURE.md)

---

## Context

- **A-006** (eng kritik assumption): Trading Lifecycle yagona domen model orqali boshqarilishi mumkinmi, yoki u ko'p tizimni yopishtiruvchi "glue platform"ga aylanadimi?
- **R-001** (kritik risk): agar lifecycle bosqichlari (backtest/paper/live/risk/execution) alohida modellar bo'lsa → integration platform → glue code hell.
- **Forensic audit dalili:** legacy-trade aynan tarqoq edi — o'lik Engine, ulanmagan event-bus, scattered state (audit). Bu "glue" ko'rinishining real misoli.
- Bounded context decomposition tanlanishi kerak — va u to'g'ridan-to'g'ri A-006'ni hal qiladi.

## Decision

**Bitta CORE bounded context — "Trading Lifecycle" — ikkala aggregatni (Strategy Instance + Account) bitta model ichida saqlaydi.**

- **Risk Policy** = Core ichidagi **Domain Service** (alohida BC emas — mustaqil ubiquitous language yo'q; D-3/E-002).
- **Execution** = Core ichidagi **Application Layer jarayoni** (alohida BC emas): `Signal → RiskDecision → OrderRequest → BrokerPort`.
- **Uch supporting/generic context:**
  - **Market Data** (supporting) → `MarketDataPort` orqali normalized Bar/Tick (Published Language)
  - **Provider Integration** (generic) → Core `BrokerPort`ni belgilaydi, Provider **Adapter + ACL** orqali implement qiladi (DL-004)
  - **Monitoring & Control** (supporting) → Domain Events subscribe (alert + audit); Human Override komandalar Core'ga kiradi
- **Backtest/Paper/Live = bir xil domen model, faqat ADAPTER wiring farq qiladi** (SimBrokerAdapter / PaperBrokerAdapter / MT5Adapter — bir xil `BrokerPort` ortida).

## Consequences

**Ijobiy:**
- ✅ **A-006 tasdiqlandi** — VektoriX = Trading OS (yagona lifecycle modeli), glue platform emas. R-001 yopildi.
- ✅ "Glue" faqat **chekkalarda** (adapter), yadroda emas.
- ✅ **SimBrokerAdapter** legacy'ning eng katta bo'shlig'ini (E-008: backtest=live yolg'on edi) to'ldiradi — endi "backtest=live code" arxitektura darajasida haqiqat.
- ✅ Provider-agnostic (DL-004) — `BrokerPort` ortida MT5/Binance/IBKR almashtiriladi.
- ✅ Strategy "qaysi holat"ni biladi, "qanday"ni emas — God Object oldini oladi (DL-014).

**Cheklov/savdo:**
- Risk va Execution alohida deploy/scale qilinmaydi (Core ichida) — MVP uchun maqbul, kelajakda qayta ko'rilishi mumkin.
- Core ichida ikki aggregat — ularning ichki chegarasi (Strategy ↔ Capital) keyingi qaror (ADR-002 nomzodi).

## Alternatives

- **2 core context (Strategy + Capital):** 09'dagi ikki domen ikki BC. Rad etildi — ko'p use-case BC kesib o'tadi, integratsiya nuqtalari ortadi, o'rtacha A-006.
- **5 fine-grained BC (Strategy/Risk/Execution/Capital/Monitoring):** Rad etildi — MVP'da deyarli har use-case 5 BC'ni kesib o'tadi → glue platform xavfi (legacy aynan shunday edi).
