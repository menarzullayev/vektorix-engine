# 06 — Risks

**Loyiha:** VektoriX  ·  **Hujjat holati:** DRAFT — Blok 1 (2026-06-20)

---

## Risk registri

| ID | Risk | Toifa | Ta'sir | Ehtimol | Holat |
|----|------|-------|--------|---------|-------|
| R-001 | Trading OS gipotezasi noto'g'ri | Arxitektura | 🔴 Kritik | 🟠 O'rta | 🔵 Ochiq |
| R-002 | Hech kim bu mahsulotni xohlamasligi | Bozor | 🔴 Kritik | 🟠 O'rta | 🔵 Ochiq |
| R-003 | Multi-tenant murakkabligi MVP ni o'ldirishi | Operatsion | 🟠 Yuqori | 🟠 O'rta | 🔵 Ochiq |
| R-004 | Regulatory cheklovlar | Huquqiy | 🟠 Yuqori | 🟢 Past (hozir) | 🔵 Kuzatuvda |
| R-005 | AI hype bozori bilan pozitsiyalash mos kelmasligi | Bozor | 🟡 O'rta | 🟡 O'rta | 🔵 Ochiq |
| R-006 | Founder hech qachon live tradingga yetib bormasligi | Operatsion | 🔴 Kritik | 🟡 O'rta | 🔵 Ochiq |

---

## R-001 — Trading OS gipotezasi noto'g'ri (🔴 Kritik)

**Manba:** A-006

**Tavsif:**
VektoriX ning butun g'oyasi shunday:

```
Backtest → Paper Trading → Risk → Execution → Monitoring → Analytics
```

bularni **yagona domen model** ostida boshqarish mumkin.

Lekin amalda QuantConnect, MT5, Binance, Risk Engine — bularning har biri "boshqa dunyo."
Agar ularni yagona abstraktsiya ostida birlashtirish texnik jihatdan mumkin bo'lmasa:

```
Trading OS
    ↓
Integration Platform
    ↓
Glue Code Hell
```

VektoriX OS emas, adapter to'plami bo'lib qoladi.

**Kamaytirish chorasi:**
MVP arxitektura bosqichida bitta domen modeli Backtest + Paper + Live ni qamrab olishini isbotlash.
Agar har bosqich uchun alohida "wrapper" kerak bo'lsa — scope qayta ko'riladi (OS → Lifecycle Orchestrator).

---

## R-002 — Hech kim bu mahsulotni xohlamasligi (🔴 Kritik)

**Manba:** A-001

**Tavsif:**
VektoriX hali hech kim bilan real suhbat qilmagan holda loyihalanmoqda:

```
0 ta user intervyu
0 ta beta foydalanuvchi
0 ta real trader feedback
```

Balki algo traderlar "Trading OS" emas, balki:
- Yaxshiroq 3Commas
- Sodda Python framework
- AI signal generator

xohlaydi.

Bu **market fit yo'qligi** — hujjat va arxitekturani emas, butun loyiha yo'nalishini o'zgartiradi.

**Kamaytirish chorasi:**
Birinchi 1–3 oy ichida 5–10 algo trader bilan suhbat.
Savol: *"Hozir eng ko'p vaqtingizni nima oladi?"*
Javob "infratuzilma" bo'lmasa — Vision qayta ko'riladi.

---

## R-003 — Multi-tenant murakkabligi MVP ni o'ldirishi (🟠 Yuqori)

**Manba:** A-003

**Tavsif:**
DL-003: "Multi-tenant boshidan." — Qaror qabul qilingan.

Lekin bu pattern loyiha tarixida ko'p marta qotqon bo'lgan:

```
6 oy infra → 0 foydalanuvchi → demotivatsiya → loyiha to'xtaydi
```

Tenant isolation, billing, permissions, RBAC — bularning barchasi
birinchi foydalanuvchi (founder) uchun zarur emas.
Lekin arxitekturada mavjud bo'lishi kerak.

**Kamaytirish chorasi:**
Multi-tenant arxitektura = ma'lumotlar modelida tenant_id, alohida namespace.
Multi-tenant feature (admin panel, billing, per-tenant config) — keyingi bosqich.
Birinchi MVP da faqat arxitektura, foydalanuvchi interfeysi emas.

---

## R-004 — Regulatory risk (🟠 Yuqori, hozir Past ehtimol)

**Manba:** —

**Tavsif:**
Hozir VektoriX personal use va founder workflow uchun qurilmoqda.
Lekin kelajakda quyidagi yo'nalishlarga kirilsa:

```
Copy trading
Signal marketplace
Managed accounts
Fund management
```

turli mamlakatlarda regulyator talablari chiqadi (SEC, FCA, CFTC, MiFID, boshqalar).
Bu litsenziyalash, audit, KYC/AML talablarini keltirib chiqarishi mumkin.

**Kamaytirish chorasi:**
Hozircha: faqat personal tool sifatida loyihalash.
Rivojlanish bosqichlarida har bir yangi yo'nalish uchun legal audit o'tkazish.
"Managed accounts" yoki "signal marketplace" hech qachon litsenziyasiz ishga tushirilmaydi.

---

## R-005 — AI hype bozori bilan pozitsiyalash mos kelmasligi (🟡 O'rta)

**Manba:** A-005

**Tavsif:**
VektoriX: `Trading-first, AI-second` (PP-001).

Lekin bozor hozir shunday qidirmoqda:

```
"AI trader"
"AI hedge fund"
"AI agent"
```

"Trading OS" yoki "infrastructure" bozor uchun kamroq jozibali bo'lishi mumkin.
Bu texnik muammo emas — **positioning va marketing muammosi.**

Agar targetted foydalanuvchilar "AI" deb qidirib kelib, "OS" topsa — rezonans bo'lmasligi mumkin.

**Kamaytirish chorasi:**
User interview'larda positioning test qilish:
*"AI-powered trading" vs "Reliable trading infrastructure"* — qaysi biri jozibali?
Natijaga qarab marketing tili o'zgartiriladi. Core arxitektura o'zgarmaydi.

---

## R-006 — Founder hech qachon live tradingga yetib bormasligi (🔴 Kritik)

**Manba:** A-002 konteksti

**Tavsif:**
VektoriX ning birinchi va eng muhim isboti — founderning o'zi platformada:

```
Strategiya → Backtest → Paper Trading → Live Trading
```

zanjirini bosib o'tishi.

Hozirgi holat: MT5 demo ($3000 virtual), hali boshlilmagan.

Agar founder o'zi shu pipeline ni bosib o'ta olmasa:
- Platforma qiymati isbotlanmaydi
- Hech qanday boshqa foydalanuvchiga taklif qilib bo'lmaydi
- Dokumentatsiya va Vision faqat nazariy bo'lib qoladi

**Kamaytirish chorasi:**
Birinchi milestone = founder o'zi MT5 demo da birinchi **backtest → paper trade** ni VektoriX orqali amalga oshiradi.
Bu milestone Arxitektura bosqichida birinchi o'rinda turishi kerak.

---

## Kritik nuqtalar (Stop/Pivot triggers)

| Holat | Qaror |
|-------|-------|
| R-001: MVP arxitekturada yagona domen model ishlamayapti | Scope qayta ko'riladi — "Lifecycle Orchestrator" ga o'tish |
| R-002: 10 suhbatdan 8+ "bu kerak emas" deydi | Vision va Problem Statement qayta ko'riladi |
| R-006: 6 oy o'tib founder hali live da emas | Loyiha to'xtatiladi yoki scope toraytiriladi |

---

## Bog'liqliklar (External Dependencies)

| Bog'liqlik | Risk | Muqobil |
|-----------|------|---------|
| MT5 API (MetaQuotes) | API shartlari o'zgarishi | Adapter pattern — MT5 almashtiriladigan |
| Binance API | Exchange band qo'yishi mumkin (geo-restriction) | Bybit, OKX adapter |
| Azure TTS | Pricing o'zgarishi | MMS fallback mavjud |
| HuggingFace modellari | Model offline bo'lishi | Lokal cache |

---
*Oxirgi yangilanish: 2026-06-20*
