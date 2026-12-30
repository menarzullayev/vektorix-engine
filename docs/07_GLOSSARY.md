# 07 — Glossary

**Loyiha:** VektoriX  ·  **Hujjat holati:** DRAFT — v1.0 (2026-06-20)

---

## Maqsad

Bu hujjat VektoriX'da ishlatiladigan terminlarning **yagona va muzlatilgan ta'rifini** saqlaydi.

Har kim — founder, developer, Claude — bir xil so'zni bir xil ma'noda ishlatishi shart.
Quyidagi terminlar o'zgartirilmasdan oldin ushbu hujjat yangilanadi.

---

## 🔒 Muzlatilgan terminlar (Freeze v1 — 2026-06-20)

### Adapter
Muayyan Provider bilan muloqot qiladigan, VektoriX ichki interfeysi bilan mos keluvchi tarjima qatlami.
Har Provider uchun alohida Adapter yoziladi. Provider o'zgarganda faqat Adapter o'zgaradi — core o'zgarmaydi.

*Misollar: BinanceAdapter, MT5Adapter, BybitAdapter*

---

### AI Optional Layer
VektoriX da AI funksionalligi majburiy emas, balki qo'shimcha intelligence qatlami.
AI o'chirilsa yoki ishlamasa ham platforma to'liq ishlaydi.
AI faqat signal taklif qiladi, qaror qabul qilmaydi — bu Human Override prinsipiga mos.

*Qarang: PP-001, DL-005*

---

### Capital Preservation First
VektoriX ning birinchi vazifasi foyda qilish emas — kapitalni saqlash.
Har qanday signal Risk Engine orqali o'tadi. Signal hech qachon Risk Engine'ni bypass qila olmaydi.

*Qarang: PP-005, DL-006*

---

### Execution Engine
Trading Lifecycle ning order yuborish qatlami.
Faqat Risk Engine tasdiqidan o'tgan signallarni qabul qilib, Provider orqali order yuboradi.
Signal to'g'ridan-to'g'ri Execution Engine'ga kelmaydi — Risk Engine orqali keladi.

*Qarang: PP-005, DL-007*

---

### Human Override
Foydalanuvchi istalgan vaqtda tizimni override qilish huquqiga ega.
Strategiya, AI yoki Risk Engine foydalanuvchini bloklay olmaydi.
Foydalanuvchi istalgan pozitsiyani yopishi, strategiyani to'xtatishi, parametrlarni o'zgartirishi mumkin.

*Qarang: PP-006, DL-011*

---

### Lifecycle Orchestrator
Trading Lifecycle bosqichlarini koordinatsiya qiluvchi qatlam.
Strategy, Risk, Execution, Monitoring komponentlarini bog'laydi va tartibini boshqaradi.

VektoriX bilan munosabati:
- **Agar A-006 to'liq tasdiqlanib, yagona domen modeli ishlasa** → VektoriX = Trading OS
- **Agar A-006 qisman tasdiqlanib, har bosqich alohida integratsiya talab qilsa** → VektoriX minimal identiteti = Lifecycle Orchestrator

Lifecycle Orchestrator — Trading OS ning "kichik versiyasi" emas.
Bu arxitektura identiteti: VektoriX nima ekanligini belgilovchi fallback ta'rif.

*Qarang: R-001, A-006*

---

### Paper Trading
Real kapital ishlatmasdan, real bozor ma'lumotlari asosida simulyatsiya savdo.
VektoriX'da Paper Trading — Strategy Pipeline'ning majburiy bosqichi.
Hech qanday strategiya Paper Trading'ni o'tkazmasdan Live'ga o'tmaydi.

*Qarang: DL-008*

---

### Provider
Tashqi broker, exchange yoki ma'lumot manbai. VektoriX bilan Adapter orqali ulanadi.
Provider = tashqi tizim (Binance, MT5, Bybit, IBKR...).
Adapter = Provider'ni VektoriX ichki interfeysi bilan bog'lovchi qatlam.

*Misollar: Binance (market data), MT5 (execution), IBKR (multi-asset)*

---

### Risk Engine
Har qanday Signal'ni baholash va tasdiqlash yoki rad etish qatlami.
Risk Engine = Signal va Execution Engine o'rtasidagi majburiy to'siq.

```
Signal → Risk Engine → [✅] → Execution Engine
                     → [❌] → Log + Alert
```

Risk Engine'ni bypass qilish arxitektura darajasida taqiqlanadi.

*Qarang: PP-005, DL-006, Capital Preservation First*

---

### Signal
Strategy tomonidan qaytariladigan **trading intent** — savdo niyati.
Signal — faqat ko'rsatma. Signal o'zi order yubormaydi.
Signal → Risk Engine → Execution Engine zanjiri majburiy.

*Misol signal turlari: BUY, SELL, HOLD, OPEN, CLOSE, REDUCE, SCALE_IN, SCALE_OUT, REBALANCE*
*Aniq signal turlari keyingi bosqichda — Domain Model da — belgilanadi.*

*Qarang: DL-007, Risk Engine*

---

### Strategy
Muayyan bozor sharoitida Signal qaytaradigan algoritm yoki qoida to'plami.
Strategy faqat Signal qaytaradi — u order yuborish, position boshqarish yoki risk hisoblash bilan shug'ullanmaydi.
Bu ajratish Backtest, Paper va Live'da bir xil Strategy ishlatish imkonini beradi.

*Qarang: DL-007, Strategy/Execution ajratish*

---

### Strategy Lifecycle Completion Rate (SLCR)
Backtest boshlangan strategiyalardan Live Trading'ga yetib borganlarining foizi.
VektoriX uchun Product-Market Fit bosqichining asosiy metrikasi.

```
SLCR = (Live'ga o'tgan strategiyalar) / (Backtest boshlangan strategiyalar) × 100%
```

Maqsadli qiymat: ≥ 70%.

*Qarang: 04_SUCCESS_METRICS.md*

---

### Trading Lifecycle
VektoriX boshqaradigan to'liq savdo jarayoni zanjiri:

```
Market Data
→ Strategy
→ Backtest
→ Paper Trading
→ Risk
→ Execution
→ Monitoring
→ Analytics
→ P&L
```

Trading Lifecycle — VektoriX ning asosiy boshqaruv obyekti.
Provider, AI, Strategy — bular Lifecycle'ning komponentlari, Lifecycle emas.

*Qarang: DL-010, PP-002*

---

### Trading OS (Trading Operating System)
VektoriX ning identiteti. To'liq ifodalanishi:

> Broker va exchange-agnostic, AI-optional Trading Operating System.

Trading OS — platforma emas, dashboard emas, bot emas, portfolio manager emas.
Trading OS = Trading Lifecycle'ni yagona operatsion qatlam sifatida boshqaruvchi tizim.

> ⚠️ "Autonomous" atamasi A-006 (yagona domen modeli gipotezasi) tasdiqlanguncha ishlatilmaydi.
> Agar A-006 to'liq tasdiqlanmasa, minimal identitet — **Lifecycle Orchestrator**.

*Qarang: 00_PROJECT_OVERVIEW.md, 01_VISION.md*

---

## Qo'shimcha terminlar (Muzlatilmagan)

| Termin | Ta'rif | Qarang |
|--------|--------|--------|
| **ICP** (Ideal Customer Profile) | Asosiy maqsadli foydalanuvchi profili. Hozircha = Founder. Kelajakda real suhbatlardan aniqlanadi. | 02_PROBLEM_STATEMENT |
| **MVP** | Minimum Viable Product. VektoriX MVP = Founder o'zi MT5 demo da birinchi Backtest→Paper zanjirini bosib o'tishi. | 05_ASSUMPTIONS (A-002, A-006) |
| **SLCR** | *Qarang: Strategy Lifecycle Completion Rate* | — |
| **Tenant** | Multi-tenant arxitekturada bitta foydalanuvchi yoki tashkilot. | DL-003 |

---

## Muzlatish tarixi

| Versiya | Sana | O'zgarish |
|---------|------|-----------|
| v1.0 | 2026-06-20 | 13 termin muzlatildi (Discovery Session Freeze) |
| v1.1 | 2026-06-20 | Trading Lifecycle zanjiri to'ldirildi (Market Data qo'shildi). Trading OS dan "Autonomous" olib tashlandi (A-006 tasdiqlanmaguncha). Signal ta'rifi kengaytirildi (trading intent). Lifecycle Orchestrator qo'shildi. |

---
*Oxirgi yangilanish: 2026-06-20*
