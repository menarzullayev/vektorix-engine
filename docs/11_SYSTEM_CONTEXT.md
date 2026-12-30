# 11 — System Context

**Loyiha:** VektoriX · **Hujjat holati:** DRAFT — v1 (2026-06-20) · MVP = "First Strategy To Live"

> C4 **Context** darajasi: VektoriX nima va u **tashqi** aktyorlar/tizimlar bilan qanday chegaralanadi. Ichki tuzilma (bounded context, layering) — [12_ARCHITECTURE](12_ARCHITECTURE.md). Tech-free (DL-013).

---

## Tizim chegarasi (MVP)

**VektoriX** = Trading OS — Trading Lifecycle'ni yagona operatsion qatlam sifatida boshqaradi. MVP doirasi: **bitta Founder, bitta MT5 demo Account, bitta strategiya** (DL-019).

```
                      ┌───────────┐
                      │  Founder  │  (Human — yagona foydalanuvchi)
                      └─────┬─────┘
       define/drive/override│   ▲  review + alerts (Telegram orqali)
                            ▼   │
   ┌────────────────────────────────────────────┐        ┌──────────────────┐
   │                VektoriX                      │  alert │   Telegram        │
   │      (Trading OS — Trading Lifecycle)        │───────►│   (Bot API)       │
   │                                              │◄───────│   monitoring +    │
   │  Strategy Lifecycle · Risk Engine ·          │  /cmds │   control surface │
   │  Execution · Account · Reconciliation ·      │        └──────────────────┘
   │  Audit trail (Observability)                 │
   │                                              │  market data (tick/bar)
   │                                              │◄──────────────┐
   └───────────────┬──────────────────────────────┘  orders ─────▼  position/account state
          historical│ bars (backtest)              ┌──────────────────┐
                    ▼                                │   MT5 Broker      │
   ┌───────────────────────────┐   Provider/Adapter │   (Exness/XM      │
   │  Backtest Data Source      │   (DL-004) ───────►│    DEMO)          │
   │  (MT5 history / TBD-arch)  │                    └──────────────────┘
   └───────────────────────────┘
```

---

## Tashqi aktyorlar (odamlar)

| Aktyor | Rol | VektoriX bilan o'zaro ta'sir |
|--------|-----|------------------------------|
| **Founder** | Yagona foydalanuvchi (MVP) | Strategiya yaratish (Python kod), Risk Policy bog'lash, lifecycle haydash (backtest→paper→live promote), **review** (monitoring emas), **Human Override** (pauza/yopish/flatten-now) |

ICP keyin — real foydalanuvchi suhbatlaridan (A-001).

---

## Tashqi tizimlar

| Tizim | Rol | Yo'nalish | Asos |
|-------|-----|-----------|------|
| **MT5 Broker (demo)** | Execution + live market data + Account/position state | VektoriX ↔ MT5 (Provider/Adapter) | DL-004, DL-017 |
| **Telegram (Bot API)** | Monitoring + control surface | VektoriX → alert; Founder → /cmd | DL-019 (F-9) |
| **Backtest Data Source** | Tarixiy bar'lar (backtest rejimi) | → VektoriX | manba = arxitektura (TBD) |

### MT5 Broker — muhim eslatma
MVP'da MT5 demo **uchala** rolni bajaradi: live market data, order execution, Account state (balance/margin/equity/positions). Provider/Adapter abstraksiyasi (DL-004) bu rollarni **kontseptual ajratadi** — kelajakda market data va execution turli provider'lardan bo'lishi mumkin. **MT5 = fills/positions uchun authoritative source of truth**; VektoriX lokal holatni reconciled projection sifatida saqlaydi va **ConnectionState**'ni Account ichida modellashtiradi (I-010/I-011 — legacy phantom closure xatosiga javob).

### Telegram — control surface
- **Chiquvchi alertlar:** Position Opened/Closed, Risk Rejected, Connection Lost, Flatten Executed, Daily Summary
- **Kiruvchi komandalar:** Human Override (/halt, /resume, /flatten, /status) — PP-006/DL-011
- Bu yagona monitoring + boshqaruv yuzasi (web dashboard NON-scope, DL-019)

---

## Asosiy context-darajasidagi oqimlar

| # | Oqim | Tafsilot |
|---|------|----------|
| 1 | Founder → VektoriX | Strategiya ta'rifi, lifecycle promote, override |
| 2 | VektoriX ↔ MT5 | Market data (kiruvchi), orderlar (chiquvchi), position/account state + reconciliation, ConnectionState |
| 3 | VektoriX → Telegram → Founder | Alertlar (review uchun) |
| 4 | Founder → Telegram → VektoriX | Override komandalar |
| 5 | Backtest Data Source → VektoriX | Tarixiy bar'lar (faqat BACKTEST holatida) |

---

## Ishonch / xavfsizlik chegaralari

| Chegara | Izoh |
|---------|------|
| Broker credentials | VektoriX MT5'ga ulanish uchun maxfiy ma'lumotni saqlaydi — sir, hech qachon log/commit'ga tushmaydi |
| Telegram authorization | Faqat Founder'ning chat'i avtorizatsiya qilingan. *(Legacy admin gate buzilgan edi — audit #10; VektoriX'da authorization ishlashi shart)* |
| ConnectionState | "Broker erishiladimi?" — ishonch chegarasi; uzilishda lokal holat authoritative emas (I-010) |

---

## Aniq TASHQARIDA (MVP context'da yo'q)

| Yo'q | Sabab |
|------|-------|
| Boshqa broker/exchange (Binance, IBKR…) | MVP = 1 MT5 demo Account (DL-016/017). Adapter dizayni tayyor |
| Boshqa foydalanuvchilar / Tenant'lar | MVP = 1 Founder (DL-003 arxitekturada, UI emas) |
| Web dashboard | Monitoring = Telegram (DL-019) |
| AI / LLM xizmatlari | DL-005 — optional, MVP'da yo'q |
| Real-money broker | MVP = demo only (DL-019) |
| Tashqi analytics / reporting xizmatlari | Portfolio/analytics DEFER (D-7) |

---

## Keyingi hujjat

**12_ARCHITECTURE** (logical) — bu context chegarasi ichidagi tuzilma: bounded contexts (Strategy / Capital / Execution / Monitoring), domain services, layering, provider boundary. A-006'ni hal qiladi (yagona model mi yoki glue platform?).

---
*Oxirgi yangilanish: 2026-06-20 — MVP system context: Founder + MT5 demo + Telegram + Backtest data*
