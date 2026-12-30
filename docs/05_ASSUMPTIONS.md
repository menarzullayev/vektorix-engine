# 05 — Assumptions

**Loyiha:** VektoriX  ·  **Hujjat holati:** DRAFT — Blok 1 (2026-06-20)

---

## Maqsad

Bu hujjat loyiha asoslanayotgan **isbotlanmagan taxminlarni** qayd etadi.

> Taxmin = "Biz hozir haqiqat deb qabul qilayotgan, lekin hali tekshirilmagan narsa."

Taxminlar ko'rinadigan bo'lsa — tekshirish mumkin.
Ko'rinmasa — loyiha noto'g'ri asosga quriladi va bu keyin paylangan bo'ladi.

---

## Taxminlar prioritet bo'yicha

| ID | Taxmin | Risk | Holat |
|----|--------|------|-------|
| A-006 | Trading Lifecycle yagona domen sifatida boshqarilishi mumkin | 🔴 Yuqori (Vision) | ❓ Tekshirilmagan |
| A-001 | Traderlar Trading OS xohlaydi | 🟠 O'rta | ❓ Tekshirilmagan |
| A-003 | Multi-tenant boshidan kerak | 🟠 O'rta | ❓ Tekshirilmagan |
| A-005 | AI optional bo'lsa ham qiymat bor | 🟡 O'rta | ❓ Tekshirilmagan |
| A-002 | Binance + MT5 MVP uchun to'g'ri kombinatsiya | 🟡 Past (arxitektura detali) | ❓ Tekshirilmagan |
| A-004 | SLCR to'g'ri PMF metrikasi | 🟢 Past | ❓ Tekshirilmagan |

---

## A-006 — Trading Lifecycle yagona domen sifatida boshqarilishi mumkin (🔴 VISION DARAJASI)

**Taxmin:**
Backtest, Paper Trading, Risk, Execution, Monitoring, Analytics — bularning barchasi
yagona domen model va yagona platform orqali boshqarilishi mumkin.
Bu VektoriX ni "Trading OS" qiladigan asosiy g'oya.

**Nima aniqlanmagan:**
- Amalda QuantConnect, MT5, Binance, Risk Engine — bularning har biri "boshqa dunyo."
- Ularni yagona domen model ostida birlashtirish texnik jihatdan mumkinmi?
- Yoki bu integratsiya muammosiga aylanib, VektoriX OS emas, "glue platform" bo'lib qolishi mumkinmi?

**Agar noto'g'ri bo'lsa:**
VektoriX ning "OS" identiteti qayta ko'riladi. Scope torayishi mumkin:
masalan, faqat Execution + Monitoring, yoki faqat Strategy + Risk.
Bu Vision darajasidagi o'zgarish.

**Qanday tekshirish mumkin:**
MVP arxitekturasini loyihalashda: bitta domen model Backtest + Paper + Live ni qamrab ola oladimi?
Agar har bosqich uchun alohida integration "wrapper" yozilsa — taxmin noto'g'ri.
Agar umumiy abstraktsiya ishlasa — taxmin tasdiqlandi.

---

## A-002 — Binance + MT5 MVP uchun to'g'ri kombinatsiya (🟡 Arxitektura detali)

**Taxmin:**
MVP uchun `Market Data = Binance, Execution = MT5` kombinatsiyasi to'g'ri tanlov.

**Hozirgi ma'lum kontekst (2026-06-20):**
- Founder hozircha faol trading qilmaydi
- Birinchi maqsad: MT5 demo account ($3000 virtual kapital) orqali `strategy → backtest → paper → live` workflow'ini isbotlash
- Binance + MT5 kombinatsiyasi hali tasdiqlanmagan
- **MT5-only MVP** (Market Data = MT5, Execution = MT5) ham real variant sifatida qolmoqda

**Nima aniqlanmagan:**
Ikkita provider bir vaqtda MVP uchun zarurmi? Yoki yagona provider (MT5-only) oddiyroq va tezroq?

**Agar noto'g'ri bo'lsa:**
Faqat adapter o'zgaradi. VektoriX g'oyasi o'zgarmaydi.
Shuning uchun bu Vision emas, **arxitektura detali.**

**Qanday tekshirish mumkin:**
MT5 demo account bilan birinchi backtest→paper workflow quriladi.
Binance kerakligi shu jarayonda o'z-o'zidan aniqlanadi.

---

## A-003 — Multi-tenant boshidan kerak (🟠 O'rta xavf)

**Taxmin:**
MVP 1 foydalanuvchi bo'lsa ham, arxitektura boshidan multi-tenant tarzda quriladi.
Kelajakda ko'p user keladi va bu investitsiya o'zini oqlaydi.

**Nima aniqlanmagan:**
- Ko'p foydalanuvchi haqiqatan ham kelishini isbotlovchi hech narsa yo'q (hali).
- Multi-tenant overhead (tenant isolation, billing, permissions) MVP ni sekinlashtiradimi?
- Single-user tizim 1–2 yil ishlasa va faqat keyin multi-tenant qo'shilsa — zarar qanchalik bo'ladi?

**Agar noto'g'ri bo'lsa:**
DL-003 qayta ko'rilishi mumkin. Lekin u hozircha arxitektura prinsip sifatida saqlanadi.

**Qanday tekshirish mumkin:**
6 oy ichida 3+ potentsial foydalanuvchi bilan suhbat. Agar "multi-user" talab bo'lmasa — qaror o'zgaradi.

---

## A-001 — Traderlar Trading OS xohlaydi (🟡 O'rta xavf)

**Taxmin:**
Algo traderlar yagona lifecycle platformani — integratsiya emas, **OS** ni — xohlaydi.
"Yagona operatsion qatlam" talab mavjud.

**Nima aniqlanmagan:**
- Hali bitta ham potentsial foydalanuvchi bilan intervyu o'tkazilmagan.
- Traderlar balki "yaxshiroq 3Commas" yoki "oddiyroq Python framework" xohlaydi, Trading OS emas.
- "OS" metaforasi ularga ma'noli bo'ladimi?

**Agar noto'g'ri bo'lsa:**
Vision va Problem Statement qayta ko'riladi. Scope torayishi yoki o'zgarishi mumkin.

**Qanday tekshirish mumkin:**
5–10 algo trader bilan intervyu. Savol: *"Hozir eng ko'p vaqtingizni nima oladi?"*
Javob "infratuzilma" bo'lsa — A-001 tasdiqlandi.

---

## A-005 — AI optional bo'lsa ham bozor qiymat ko'radi (🟡 O'rta xavf)

**Taxmin:**
PP-001 (Trading-first, AI-second) bozor bilan mos keladi.
Foydalanuvchilar "AI-driven" emas, "ishonchli va kuchli infratuzilma" sotib oladi.

**Nima aniqlanmagan:**
- Bozor hozir AI-first mahsulot kutmoqda bo'lishi mumkin.
- "AI optional" positioning raqobatda zaif ko'rinishi mumkin (3Commas, QuantConnect ham AI qo'shmoqda).
- "AI o'chirilganda ham ishlaydi" — bu feature sifatida sotilishi qiyinmi?

**Agar noto'g'ri bo'lsa:**
Marketing va positioning qayta ko'riladi. AI qatlami mandatory bo'lib qolishi mumkin.

**Qanday tekshirish mumkin:**
Potentsial foydalanuvchilarga ikki variant taqdim etiladi:
*A: "AI-powered trading system"* vs *B: "Reliable trading infrastructure, AI optional"*
Qaysi biri rezonans qiladi?

---

## A-004 — Strategy Lifecycle Completion Rate to'g'ri PMF metrikasi (🟢 Past xavf)

**Taxmin:**
Product-Market Fit bosqichida asosiy metrika — g'oyadan live tradingga o'tgan strategiyalar nisbati.
Bu metrika platformaning haqiqiy qiymatini o'lchaydi.

**Nima aniqlanmagan:**
- Kelajakda asosiy metrika "boshqariladigan kapital" yoki "haftalik aktiv strategiyalar" bo'lib chiqishi mumkin.
- SLCR o'lchash texnik jihatdan qanday amalga oshiriladi (tracking kerak)?

**Agar noto'g'ri bo'lsa:**
04_SUCCESS_METRICS.md yangilanadi. Asosiy yo'nalishga ta'sir minimal.

**Qanday tekshirish mumkin:**
Birinchi real foydalanuvchilar bilan ishlash davomida monitoring. 3–6 oy ichida aniqlanadi.

---

## Taxminlar tekshirish uchun keyingi qadamlar

| Taxmin | Birinchi qadam | Muddat |
|--------|---------------|--------|
| **A-006** | MVP arxitektura loyihasida: bitta domen model Backtest+Paper+Live ni qamray oladimi? | MVP arxitektura bosqichi |
| **A-002** | MT5 demo bilan birinchi backtest→paper workflow — Binance kerakligi o'z-o'zidan aniqlanadi | MVP 1-sprint |
| **A-001, A-005** | 5 potentsial foydalanuvchi bilan suhbat | 1–3 oy |
| **A-003** | 3+ potentsial foydalanuvchi bilan multi-user talab aniqlanadi | 3–6 oy |
| **A-004** | Birinchi foydalanuvchilar bilan real monitoring | 6–12 oy |

---
*Oxirgi yangilanish: 2026-06-20*
