# 02 — Problem Statement

**Loyiha:** VektoriX  ·  **Hujjat holati:** DRAFT — Blok 2 (2026-06-20)

---

## Asosiy muammo

**Algo trader g'oyadan production trading tizimigacha bo'lgan yo'lni bosib o'tishda ko'plab alohida vositalar va jarayonlarni boshqarishga majbur — natijada u strategiya yaratish o'rniga infratuzilma qurish va uni qo'llab-quvvatlashga vaqt sarflaydi.**

Bu muammo fragmentatsiyaning oqibati: signal engine, risk management, execution, monitoring, analytics, backtesting — har biri alohida tizimda. Yagona operatsion qatlam mavjud emas.

---

## Maqsadli foydalanuvchi

**Hozirgi holat:** Founder (1 foydalanuvchi). ICP (Ideal Customer Profile) real foydalanuvchilar bilan suhbatdan keyin aniqlanadi.

**Gipotetik birlamchi persona:** Algo trader — avtomatlashtirilgan yoki yarim avtomatlashtirilgan strategiya yaratadiganlar. Muammo ayniqsa ular uchun keskin:
- Texnik bilimi bor, lekin infratuzilma qurishga vaqt yo'q
- Bir nechta strategiya parallel ishlashini xohlaydi
- 24/7 ishonchli tizim kerak
- Broker/exchange tanlovi bo'yicha erkin bo'lishni xohlaydi

> ⚠️ Aniq ICP (crypto algo trader, MT5 trader, prop firm, boshqa) — real foydalanuvchilar suhbatidan keyin belgilanadi. Hozircha taxmin asosida yozmaylik.

---

## "VektoriX dan oldin" holat

Hozirgi algoritmik trader ushbu vositalar kombinatsiyasida ishlaydi:

| Vazifa | Hozirgi yechim |
|--------|---------------|
| Signal yaratish | TradingView + Pine Script |
| Bot orqali execution | 3Commas, Zignaly, Pionex |
| Custom strategiya | Python botlar (scratch'dan) |
| Qo'lda monitoring | Telegram notifikatsiyalar, manual |
| Backtesting | QuantConnect, Backtrader |
| Risk management | Manual yoki umuman yo'q |
| Analytics | Excel, Google Sheets |

**Muammo:** Bu vositalarning barchasi mavjud va ishlaydi — lekin ular **fragmentlangan va yagona operatsion qatlam sifatida ishlamaydi**. Foydalanuvchi ularni birlashtirish, sinxronizatsiya qilish va qo'llab-quvvatlash uchun katta vaqt sarflaydi.

---

## Muammoning og'irligi

Muammo bir vaqtning o'zida uch o'lchovda zarar keltiradi:

**1. Vaqt:** Infratuzilma qurish va qo'llab-quvvatlash — strategiya yaratish emas.
Har yangi broker integratsiyasi, har yangi monitoring tool, har webhook xatosi — qayta vaqt sarfi.

**2. Kapital:** Ishonchsiz infratuzilma = missed tradlar, xato orderlar, bypass qilingan risk.
Tizim o'chib qolsa, webhook uzilsa, risk manage qilinmagan orderlar ketadi.

**3. Psixologik stress:** Tizim 24/7 ishonchli emas — doim monitoring kerak.
Trader uxlaganda yoki ishda bo'lganda ham tizim holatidan xavotirlaydi.

---

## Mavjud alternativalar va ularning kamchiliklari

| Yechim | Nimasi bor | Nimasi yo'q |
|--------|-----------|-------------|
| 3Commas, Zignaly, Pionex | Tayyor botlar, UI | Custom strategiya yo'q, risk management sirtqi, backtest yo'q |
| QuantConnect, Backtrader | Chuqur backtest | Live tradingga o'tish qiyin, broker integratsiyasi cheklangan |
| MT5 / Binance API | To'liq freedom | Hamma narsani scratch'dan yozish kerak, vaqt sarfi katta |
| Yuqoridagilarni birgalikda | Har birining imkoniyati | Yagona tizim yo'q — barchasi alohida, integratsiya murakkab |

**Raqobat pozitsiyasi:** Bozorda **komponentlar** bor, lekin **butun Trading Lifecycle ni boshqaruvchi yagona tizim** yo'q.

VektoriX boshqaradigan domen:
```
Market Data → Strategy → Backtest → Paper Trading → Risk → Execution → Monitoring → Analytics → P&L
```
Providerlar (Binance, MT5, QuantConnect va boshqalar) bu lifecycle'ga adapter sifatida ulanadi.

---

## "VektoriX bilan" muvaffaqiyat ko'rinishi

**Birlamchi g'alaba:** Infratuzilma 0%, strategiya 100%.

Trader vaqtini to'liq strategiya research va optimizatsiyaga sarflaydi.
VektoriX infratuzilmani avtomatik boshqaradi: uptime, retry, alerting, risk, execution.

**Ikkinchi darajali g'alaba:** G'oya → Live — bir hafta ichida.
Backtest → Paper Trading → Live: bir platformada, bir workflow da.

**Keyingi bosqich:** Ko'p strategiya parallel, turli brokerlar, turli risk limitlar.

---

## Ochiq savollar (keyingi sessiyalar uchun)

- Muammoning miqdoriy ta'siri: haftalik qancha soat sarflanadi? (texnik foydalanuvchi misoli)
- Muammo bozor hajmi: qancha algo trader bor? (TAM/SAM/SOM)
- Muammo qachon paydo bo'ladi: birinchi bot yozganda yoki 3-4 chi strategiyada?

---
*Oxirgi yangilanish: 2026-06-20*
