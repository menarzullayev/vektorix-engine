# 12 — Architecture (Logical)

**Loyiha:** VektoriX · **Hujjat holati:** DRAFT — v1 (2026-06-20)

> Bu hujjat **logical/domain arxitektura** (tech-free): bounded context, context mapping, layering, provider boundary, event flow. **Texnik** arxitektura (DB, framework, deployment, stack) — DL-013 bilan muzlatilgan, bu yerda YO'Q.

---

## Bounded Context xaritasi

```
                        ┌──────────────────────────────────────────┐
                        │   CORE DOMAIN                             │
   ┌───────────────┐    │   ┌────────────────────────────────────┐ │   ┌──────────────────┐
   │ Market Data    │───▶│   │   Trading Lifecycle Context        │ │──▶│ Monitoring &      │
   │ (SUPPORTING)   │ bar│   │  ┌──────────────┐ ┌──────────────┐ │ │evt│ Control           │
   │ bars·ticks·    │tick│   │  │Strategy Inst.│ │   Account    │ │ │──▶│ (SUPPORTING)      │
   │ historical·    │    │   │  │     (AR)     │ │     (AR)     │ │ │   │ Telegram·alert·   │
   │ normalization  │    │   │  └──────────────┘ └──────────────┘ │ │◄──│ audit projection  │
   └───────────────┘    │   │  Risk Policy (Domain Service)       │ │cmd│ + Control (override)│
                        │   │  RunResult VO · Position · Conn.St. │ │   └──────────────────┘
   ┌───────────────┐    │   │  Lifecycle State Machine            │ │
   │ Provider       │◀──▶│   │  Execution (Application Layer)      │ │
   │ Integration    │port│   └────────────────────────────────────┘ │
   │ (GENERIC)      │/ACL│                                          │
   │ MT5·Binance·   │    └──────────────────────────────────────────┘
   │ IBKR adapters· │
   │ credentials·   │   Port & Adapter (DL-004): Core Port'larni belgilaydi,
   │ transport      │   Provider Adapter'larni implement qiladi (ACL)
   └───────────────┘
```

| Context | Tur | Mas'uliyat | Bilmaydi |
|---------|-----|-----------|----------|
| **Trading Lifecycle** | 🟢 CORE | Strategy Instance, Account, Risk Policy, RunResult, Position, ConnectionState, lifecycle state machine, Execution | Broker specifics, data manbai, Telegram |
| **Market Data** | 🔵 SUPPORTING | Bars, ticks, historical, normalization | Strategy, Risk, Execution |
| **Provider Integration** | ⚙️ GENERIC | MT5/Binance/IBKR adapter, credentials, connection transport | Strategy lifecycle, Risk, RunResult |
| **Monitoring & Control** | 🔵 SUPPORTING | Telegram, alert, notification, audit projection; Human Override komandalar | Execution logic, Risk hisoblash |

---

## CORE — Trading Lifecycle Context

Bu — VektoriX ning **markaziy domeni**. [09_DOMAIN_MODEL](09_DOMAIN_MODEL.md)dagi hamma narsa shu yerda.

### Layering (Ports & Adapters / Hexagonal — tech-free)

```
┌─────────────────────────────────────────────────────────┐
│  APPLICATION LAYER (use-case orchestration)               │
│    • Execution: Signal → Risk → OrderRequest → BrokerPort │
│    • Lifecycle commands: start backtest, promote, retire   │
│    • Reconciliation orchestration                          │
│    • Human Override komandalar                             │
├─────────────────────────────────────────────────────────┤
│  DOMAIN LAYER (sof biznes mantiq)                          │
│    • Strategy Instance (AR) + lifecycle state machine     │
│    • Account (AR) + Position + ConnectionState            │
│    • Risk Policy (Domain Service) + Risk Parameters (VO)  │
│    • RunResult (VO)                                        │
│    • Invariantlar I-001…I-016 · Domain Events             │
├─────────────────────────────────────────────────────────┤
│  PORTS (interfeyslar — Core belgilaydi)                    │
│    • BrokerPort  (order, positions, account, market data) │
│    • MarketDataPort  (bars, ticks)                        │
│    • NotificationPort  (alert/event chiqarish)            │
│    • ClockPort                                            │
└─────────────────────────────────────────────────────────┘
        ▲ adapterlar supporting/generic context'larda implement qilinadi
```

### Risk = Domain Service (alohida BC emas)
Risk Policy mustaqil ubiquitous language'ga ega emas — u Strategy va Account ustida ishlaydigan **holatsiz baholash xizmati** (D-3, E-002). `evaluate(signal, account_snapshot) → RiskDecision`. Core ichida.

### Execution = Application Layer (alohida BC emas)
Execution — mustaqil subdomen emas, balki **jarayon**: `Signal → RiskDecision → OrderRequest → BrokerPort`. Application layer'da orkestratsiya qilinadi, Domain'ni BrokerPort orqali tashqi dunyoga ulaydi.

### CORE ichki tuzilma — modular monolith (ADR-002)
CORE ichida ikki **modul**, toza seam bilan (ADR-002):

```
STRATEGY moduli                CAPITAL moduli
  Strategy Instance (AR)         Account (AR)
  Lifecycle state machine        Position · ConnectionState
  RunResult · Performance/WR     Reconciliation · Exposure
        └──── SEAM ────┘  faqat mediated coupling:
              Risk Policy (Domain Service) + Execution (App Layer)

SHARED KERNEL (umumiy VO): Money · Instrument · Price · Quantity
                            · Signal · RiskDecision · Timestamp
```

- Modullar bir-birining aggregatiga **to'g'ridan-to'g'ri kirmaydi** — faqat Risk (service) + Execution (app layer) orqali.
- A-006 saqlanadi (bitta model/deploy), lekin kelajakda Strategy↔Capital'ni 2 BC'ga ajratish **arzon**.

---

## Supporting / Generic Context'lar

### Market Data (SUPPORTING)
Bars/ticks/historical normalizatsiya qiladi va `MarketDataPort` orqali Core'ga **Published Language** (toza `Bar`/`Tick` VO) yetkazadi. Core uning ichki ishini bilmaydi.

### Provider Integration (GENERIC) — Provider boundary (DL-004)
Core `BrokerPort`ni belgilaydi (domen tili: "order joylash", "pozitsiyalar", "account holati"). Provider context **Adapter** orqali implement qiladi (MT5Adapter, kelajakda BinanceAdapter…). **Anti-Corruption Layer (ACL)** — broker-specifik model Core'ga sizib kirmaydi.

```
Core domeni:        BrokerPort.place_order(OrderRequest)
                          ▼  ACL / Adapter
Provider:           MT5Adapter → mt5.order_send(...)   (broker tili)
```

> **A-006 va backtest:** Backtest = `SimBrokerAdapter` (BrokerPort'ning yana bir implementatsiyasi), Live = `MT5Adapter`. **Legacy aynan SimBroker'ni yo'qotgan edi** (audit E-008) — shuning uchun "backtest=live code" da'vosi yolg'on edi. VektoriX'da bir xil Port ortida turli adapter → bir xil domen modeli.

### Monitoring & Control (SUPPORTING)
- **Chiqish (events):** Core Domain Events chiqaradi → Monitoring **subscribe** qiladi → Telegram alert + audit projection (PP-007). Open Host / Published Events.
- **Kirish (control):** Human Override komandalar (halt/resume/flatten) Telegram'dan **Core'ga komanda sifatida** kiradi (PP-006/DL-011). "& Control" qismi.

---

## Context Mapping (munosabatlar)

| Yuqori oqim → Quyi oqim | Pattern | Izoh |
|--------------------------|---------|------|
| Market Data → Core | Published Language | Normalized Bar/Tick VO; Core conform qiladi |
| Core ↔ Provider Integration | **Anti-Corruption Layer / Ports&Adapters** | Core Port belgilaydi, Provider implement qiladi (DL-004) |
| Core → Monitoring | **Open Host / Published Events** | Domain Events oqadi; Monitoring downstream projection |
| Monitoring → Core (control) | Command | Human Override komandalar Core'ga kiradi |

---

## A-006 — RESOLUTION ✅

> **A-006 (eng kritik assumption): Trading Lifecycle yagona domen model orqali boshqarilishi mumkinmi?**

**Javob: HA — tasdiqlandi.** Arxitektura buni shunday isbotlaydi:

```
Backtest · Paper · Live = bir xil DOMAIN MODEL,
                          faqat ADAPTER wiring farq qiladi:

  BACKTEST:  SimBrokerAdapter   + HistoricalMarketDataAdapter
  PAPER:     PaperBrokerAdapter + LiveMarketDataAdapter
  LIVE:      MT5Adapter         + LiveMarketDataAdapter
                    ▲                      ▲
            bir xil BrokerPort      bir xil MarketDataPort
```

Strategy Instance "qaysi holat"ni biladi, "qanday" ishlashni emas (09 Session 1). Uch muhit — bir model, turli port-implementatsiya. **"Glue" faqat chekkalarda (adapter), yadroda emas.**

→ VektoriX = **Trading OS** (yagona lifecycle modeli), glue platform EMAS. R-001 xavfi yopildi.

---

## Domain Event oqimi

```
Core (Domain) ──emit──▶ Domain Events ──▶ Monitoring (projection)
  SignalGenerated/Rejected                    ├─ Telegram alert
  OrderPlaced/Failed                          └─ Audit trail (PP-007)
  PositionOpened/Closed
  RiskLimitBreached
  ConnectionLost/Restored
  StrategyStateChanged
  KillSwitchToggled/HumanOverride
```

> Domain Events = **immutable audit-log / integration message** (truth EMAS). Event Sourcing **ishlatilmaydi** — broker authoritative source of truth bo'lib qoladi (O-3 → **ADR-003**, D-5 bilan mos).

---

## Keyingi arxitektura savollari

1. ✅ ~~CORE ichida Strategy ↔ Account chegarasi~~ → **modular monolith** (ADR-002)
2. ✅ ~~O-3 — Domain Events~~ → **audit-log/projection, ES emas** (ADR-003)
3. Backtest data source (Market Data context) — manba qaysi? *(kichik; arxitektura detali)*
4. RunResult PASS/FAIL policy (aniq sonlar) *(policy, product emas)*

> **Arxitektura yadrosi (BC decomposition, modular monolith, event strategiya) YAKUNLANDI.** Qolgan ikki band — kichik detallar.

---
*Oxirgi yangilanish: 2026-06-20 — 1 CORE (Trading Lifecycle) + 3 supporting; Risk=service, Execution=app layer; A-006 tasdiqlandi*
