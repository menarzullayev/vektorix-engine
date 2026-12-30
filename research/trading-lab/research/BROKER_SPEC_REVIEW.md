# BROKER_SPEC_REVIEW — spetsifikatsiya va xarajat modeli bo'yicha review hisoboti

**Sana (UTC):** 2026-11-15T10:36Z · **Hujjatlar:** `EXNESS_BROKER_SPEC.md` v0.1, `EXNESS_BROKER_SPEC.json`, `COST_MODEL_SPEC.md` v0.1 · **Holat:** QORALAMA — tasdiqlash uchun. Strategiya kodi yozilmadi, backtest o'tkazilmadi.

## 1. Topshiriq bandlari

| # | Band | Holat |
|---|---|---|
| 1 | Rasmiy hujjatlardan uch instrument spetsifikatsiyasi | ✅ 8 ta yordam markazi sahifasi (arxiv suratlari) |
| 2 | Hisob turi, valyuta, yelka — alohida konfiguratsiya | ⚠️ yozildi; **hisob turi tanlanmagan** |
| 3 | Exness MT5 demo'dan Symbol Specification eksporti | ⛔ Exness demo hisobi yo'q; eksport skripti tayyor va sinalgan |
| 4 | Har parametr uchun manba, vaqt, hisob turi, qo'shimcha | ✅ manba va surat sanasi; qo'shimchalar jadvali |
| 5 | Sayt va MT5 qiymatlarini solishtirish | ⛔ 3-bandga bog'liq |
| 6 | Komissiya, spread, swap, margin alohida | ✅ tuzilma; swap stavkalari UNKNOWN |
| 7 | Tarixiy tick spread o'zgartirilmasin | ✅ tamoyil sifatida yozildi; hech narsa o'zgartirilmadi |
| 8 | Exness broker tick tarixi bilan cross-check | ⛔ 3-bandga bog'liq |
| 9 | Ikki hujjat | ✅ |
| 10 | Strategiya kodi va backtest yo'q | ✅ |

## 2. Asosiy topilmalar

1. **Dataset "Standard" emas, Pro kotirovkasi bo'lishi ehtimoli yuqori** (INFERENCE). Exness rasmiy jadvalida Standard instrumentlari `m` qo'shimchasi bilan nomlanadi; mirror'da `EURUSDm` alohida mavjud; biz qo'shimchasiz fayllarni olganmiz. Avvalgi hujjatlardagi "Standard" yorlig'i tuzatildi.
2. **Standard va Pro hisoblarida komissiya yo'q.** "7 USD/lot round-turn" Exness Raw Spread komissiyasiga teng, lekin Pro spreadi bilan birga qo'llansa hech bir haqiqiy hisob turiga mos kelmaydi.
3. **Exness serveri UTC+0.** MT5 dagi D1 barlar UTC yarim tunda ochiladi; Nyu-York 17:00 barlari faqat tick'lardan quriladi.
4. **Dataset sessiya vaqtlari e'lon qilingan jadvalga soniyagacha mos** (forex 20:59/21:05, oltin tanaffusi 20:58–22:00:30 va h.k.). Bu manba haqiqiyligini qo'llab-quvvatlaydi, lekin isbot emas.
5. **Swap stavkalari, stop level, lot qadami** rasmiy sahifalarda son bilan berilmagan — faqat terminaldan olinadi.
6. Sahifalar orasida bitta farq: Zero komissiyasi "from 0.02" va "from 0.05".

## 3. Ishonchlilik chegaralari

- Manbalar — Internet Archive suratlari (2025-07 … 2026-10), jonli sayt emas: Exness saytlari bu tarmoqdan ochilmadi.
- Tarixiy (2017–2025) shartlar noma'lum.
- MT5 bilan solishtirilmagan birorta qiymat "tasdiqlangan" emas.

## 4. Foydalanuvchidan kerak bo'lgan qarorlar

1. Qaysi hisob turini modellashtiramiz?
2. Stress ssenariysidagi komissiya qanday bo'lsin?
3. Asosiy ssenariyda swap: 0 yoki joriy stavka?
4. Exness demo hisobini ochish (foydalanuvchi bajaradi).

## 5. Keyingi qadamlar

Exness demo ochilgach: `Export_SymbolSpec` ni bozor ochiq paytda ishga tushirish → "MT5 demo" ustunini to'ldirish → farqlar jadvali → joriy spreadni dataset bilan solishtirish (hisob turi tasdig'i) → broker tick tarixi bilan overlap davrida cross-check (D-021) → `COST_MODEL_SPEC.md` v1.0 → komissiya/swap/margin golden testlari.
