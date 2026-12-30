# 00 — Project Overview

**Loyiha:** VektoriX  ·  **Hujjat holati:** DRAFT v1.0 (2026-06-20)

---

## VektoriX nima?

VektoriX — broker va exchange-agnostic, **AI-optional Trading Operating System (Trading OS)**.

Savdo g'oyasidan live tradingga qadar bo'lgan butun **Trading Lifecycle** ni yagona operatsion qatlam sifatida boshqaradi:

```
Market Data → Strategy → Backtest → Paper Trading → Risk → Execution → Monitoring → Analytics → P&L
```

> ⚠️ VektoriX oddiy trading platform, dashboard, bot yoki portfolio manager **emas**.
> VektoriX = **Trading Lifecycle'ni boshqaruvchi OS**.

---

## Qanday muammoni hal qiladi?

Algo trader g'oyadan production trading tizimigacha bo'lgan yo'lni bosib o'tishda ko'plab alohida vositalar va jarayonlarni boshqarishga majbur — natijada u strategiya yaratish o'rniga **infratuzilma qurish va qo'llab-quvvatlashga vaqt sarflaydi.**

Bozorda komponentlar mavjud (TradingView, MT5, QuantConnect, 3Commas...), lekin ularni birlashtiruvchi **yagona operatsion qatlam yo'q.**

→ Tafsilot: [02_PROBLEM_STATEMENT.md](02_PROBLEM_STATEMENT.md)

---

## Kim uchun?

- **Hozir:** Founder (1 foydalanuvchi)
- **Arxitektura:** Multi-tenant SaaS — ko'p foydalanuvchi, ko'p broker account, ko'p strategiya, ko'p tashkilot
- **ICP:** Real foydalanuvchilar suhbatidan keyin aniqlanadi (A-001)

---

## Arxitektura yondashuvi

| Prinsip | Ta'rif |
|---------|--------|
| **Provider/Adapter** | Broker va exchange-agnostic. Initial: Binance + MT5. Adapter orqali kengayadi. |
| **AI Optional** | AI o'chirilsa ham tizim ishlaydi. AI — intelligence layer, core emas. |
| **Capital Preservation First** | Har signal Risk Engine orqali o'tadi. Bypass yo'q. |
| **Strategy/Execution ajratish** | Strategy faqat Signal qaytaradi. Execution order yuboradi. |
| **Pipeline majburiy** | Research → Backtest → Paper Trading → Live (o'tkazib bo'lmaydi). |
| **Human Override** | Tizim avtomatik, nazorat odamda. |
| **Observability by Default** | Har signal, order, risk qarori — audit trail da. |

→ Tafsilot: [03_PRODUCT_PRINCIPLES.md](03_PRODUCT_PRINCIPLES.md)

---

## 5 yillik yo'nalish

> Bloomberg terminal ma'lumot uchun bozor standarti bo'lgani kabi,
> **VektoriX strategy execution OS uchun global standart bo'ladi.**

Individual traderdan kichik trading firmaga qadar — yagona operatsion qatlam.

→ Tafsilot: [01_VISION.md](01_VISION.md)

---

## Muvaffaqiyat o'lchovi

| Bosqich | North-Star metrika |
|---------|-------------------|
| Dastlabki | Infratuzilmaga sarflanadigan vaqt kamayishi |
| PMF | Strategy Lifecycle Completion Rate ≥ 70% |
| Kengayish | Boshqariladigan kapital + aktiv strategiyalar |

→ Tafsilot: [04_SUCCESS_METRICS.md](04_SUCCESS_METRICS.md)

---

## Hujjatlar xaritasi

| Fayl | Maqsad | Holat |
|------|--------|-------|
| [01_VISION.md](01_VISION.md) | 5 yillik yo'nalish va moonshot | ✅ DRAFT |
| [02_PROBLEM_STATEMENT.md](02_PROBLEM_STATEMENT.md) | Hal qilinayotgan muammo | ✅ DRAFT |
| [03_PRODUCT_PRINCIPLES.md](03_PRODUCT_PRINCIPLES.md) | Qaror qabul qilish qoidalari (PP-001..007) | ✅ DRAFT |
| [04_SUCCESS_METRICS.md](04_SUCCESS_METRICS.md) | Muvaffaqiyat mezonlari | ✅ DRAFT |
| [05_ASSUMPTIONS.md](05_ASSUMPTIONS.md) | Isbotlanmagan taxminlar (A-001..006) | ✅ DRAFT |
| [06_RISKS.md](06_RISKS.md) | Xavflar va kamaytirish choralari (R-001..006) | ✅ DRAFT |
| [07_GLOSSARY.md](07_GLOSSARY.md) | Muzlatilgan terminlar (v1.0) | ✅ DRAFT |
| [08_DECISION_LOG.md](08_DECISION_LOG.md) | Qarorlar tarixi (DL-001..013) | ✅ Faol |

---

## Nom

**Vector** (yo'nalish, signal yo'nalishi) + **X** (noma'lum kelajak, optimallashtirish).
Uzoq muddatli brend — texnologiyaga bog'liq emas.

---
*Oxirgi yangilanish: 2026-06-20*
