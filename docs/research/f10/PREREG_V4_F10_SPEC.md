# F10: real yield bo'yicha haftalik oltin savdosi. Spetsifikatsiya (CENT MODELI, AUDITGA TAYYOR, MUZLATILMAGAN)

- **Sana:** 2026-12-30. Foyda, yo'nalish natijasi yoki PF **hisoblanmagan**. Yurgizish `scripts/f10_run.py` da qulflangan.
- **Oldingi holat:** oddiy (Pro) hisobda 0 ta bitim qolgan edi (`F10_STAGE1.md`). Egasi Standard Cent hisobini tadqiqot modeli qilib oldi, shu sababli F10 davom etadi. Model: `docs/research/EXNESS_CENT_MODEL.md`.
- **Eng katta shart:** oltinning eng kichik Cent loti (0.01 unsiya) rasmiy tasdiqlanmagan. U 1 unsiya bo'lib chiqsa, bu spetsifikatsiya bekor.

## 1. Bu qoida bizniki

Manbada (Chicago Fed Letter 464) savdo qoidasi yo'q va bashorat sinalmagan: u faqat bir vaqtdagi bog'liqlikni ko'rsatadi (`F10_STAGE1.md`, 1-bo'lim). Biz qo'shgan taxmin: **o'tgan haftadagi real yield o'zgarishi keyingi hafta oltin yo'nalishini aytadi.** Natija qanday chiqsa ham maqolani tasdiqlamaydi va rad etmaydi. Kutilgan natija past.

## 2. Qoida

| Band | Qiymat | Asos |
|---|---|---|
| Instrument | faqat XAUUSD | F10 ta'rifi |
| Signal | 10 yillik TIPS real yield: o'tgan haftaning oxirgi qiymati minus undan oldingi haftaniki. Pasaysa long, ko'tarilsa short, o'zgarmasa bitim yo'q. Hafta qiymati bo'lmasa bitim yo'q | manbadagi belgi (teskari bog'liqlik) |
| Kirish | dushanba 03:00 New York dan keyingi birinchi tick; 24 soat ichida tick bo'lmasa hafta o'tkaziladi | juma qiymati e'lon qilinganidan ~57 soat keyin; yakshanba ochilishidagi keng spreadsiz |
| Chiqish | juma 16:00 New York dan keyingi birinchi tick. Juma bozor yopiq bo'lsa, keyingi ochilish (gap to'liq olinadi) | hafta oxiri gap'iga pozitsiya qoldirmaslik |
| Stop | kirish narxidan `k` × ATR(20 server kuni), faqat tugagan kunlardan | loyiha stopni talab qiladi, manbada yo'q |
| Target | yo'q | variant qo'shmaslik uchun |
| Stop'dan keyin | shu haftada qayta kirilmaydi | |
| Hajm | risk 1%; yetmasa 0.01 Cent lot (0.01 unsiya) | F6 bilan bir xil |

**Dollar omili (ikki sinovda):** faqat dollar ham real yield tomonga yurgan haftalar. Dollar o'zgarishi: EURUSD va GBPUSD kun yopilishlarining xuddi shu ikki sana orasidagi log o'zgarishlari yig'indisi, teskari ishora bilan. H.10 indeksi ishlatilmaydi (kechikib chiqadi).

## 3. Sinovlar: 4 ta

| Sinov | Haftalar | Stop |
|---|---|---|
| `F10-XAUUSD-all-s1` | hammasi | 1 × ATR |
| `F10-XAUUSD-all-s2` | hammasi | 2 × ATR |
| `F10-XAUUSD-usd-s1` | dollar mos bo'lganda | 1 × ATR |
| `F10-XAUUSD-usd-s2` | dollar mos bo'lganda | 2 × ATR |

- **2 × ATR:** bir haftalik tasodifiy harakat kunlikning √5 ≈ 2.2 baravari, ya'ni stop odatiy shovqindan tashqariroqda. **1 × ATR:** $50 hisobda 3% chegaraga ko'proq bitim sig'adi.
- Kunlik variant, ≥ 10 bp filtri, faqat long, target va ushlab turish varianti **kiritilmadi**: har biri sinov sonini oshiradi, manbada asosi yo'q.
- N = 141, `n_sharpes = 4`. Byudjetdagi qolgan 5 o'rin ishlatilmaydi va boshqa oilaga o'tkazilmaydi. Natijadan keyingi har o'zgarish yangi sinov.
- Reyestr: `docs/research/f10/TRIAL_REGISTRY_v4_F10.json` (test kod bilan solishtiradi).

## 4. Makro ma'lumot va look-ahead

- **Manba:** AQSh Treasury, Daily Par Real Yield Curve, 10 yil (`data/macro/treasury_real`).
- **Vaqt:** kotirovkalar ~15:30, e'lon odatda 18:00 gacha New York vaqti ([Treasury metodologiyasi](https://home.treasury.gov/policy-issues/financing-the-government/interest-rate-statistics/treasury-yield-curve-methodology)). U yerda "kechikishi mumkin" deyilgan. Sahifa real egri chiziqni alohida tilga olmaydi, vaqti bir xil degani INFERENCE.
- **Keyin tuzatilganmi:** 2017–2026 dagi 40 ta eski nusxa ([ALFRED](https://alfred.stlouisfed.org/series?seid=DFII10), har chorakda bitta) hozirgi fayl bilan solishtirildi: 52 073 ta solishtirishda (2 520 kun, nusxalar bir-birini qoplaydi) **farq 0**, yo'qolgan yoki qo'shilgan kun ham yo'q. Skript: `scripts/f10_yield_vintages.py`, natija: `docs/research/f10/F10_YIELD_VINTAGES.json`, nusxalar: `data/macro/alfred_DFII10`. FRED ma'lumotni Treasury'dan oladi. Bir necha kun ichida tuzatilgan qiymat chorak nusxalarda ko'rinmasligi mumkin.
- ATR va dollar omili faqat 17:00 New York da tugagan kunlardan. Testda: kirish kunidan boshlab hamma ma'lumot o'zgartirilsa, reja o'zgarmaydi.

## 5. Hisob, xarajat va risk

| Band | Qiymat |
|---|---|
| Ko'rinishlar | (a) hammasi, bayroq bilan; (b) stop zarari equity ning 3% idan oshsa tashlanadi. **Qaror (b) bo'yicha** |
| Hisob | har sinov × $50 / $100 × ko'rinish alohida, bitta uzluksiz hisob |
| Davr | 2019-04…2026-10, F6 bilan bir xil. Parametr o'qitilmaydi. Yarim yillik kesim faqat hisobot |
| Kotirovka | Pro tick'i, F6 dagi `clean_ticks` (commit `96136bc`), spread × 1.6 (Cent) |
| Qabul xarajati | S2 + W1 + G90: spread yana × 1.5; slippage har tomonda kengaygan spreadning 1.5 baravari; W1 swap; hafta oxiri gap stressi |
| Swap daromadi | **olinmaydi.** W1 modeli dollar stavkasi yuqori paytda short'ga pul to'laydi, broker jadvalida esa oltin short 0. Shuning uchun musbat swap 0 ga tenglanadi |
| Stop ijrosi | tegish tick'ining narxida, daraja narxida emas |
| Risk moduli | PR #9 `RiskGuard` (`83d5ba7`): kunlik 5%, DD 10% da risk yarmi, 15% da 7 kun pauza, 20% da to'xtash, ochiq risk 5% |
| Margin | leverage 1:100; stop urilganda ham equity marginni qoplashi shart (`margin_covers_stop=True` ning o'zi, `RiskGuard` da `MARGIN` sababi bilan, testlangan) |

**Demo darvozasi (o'zgarmagan):** PF ≥ 1.1, ≥ 100 bitim, DSR ≥ 90%, xarajat × 1.25 da foyda > 0, mark-to-market DD ≤ 20%, 20% da to'xtagan sinov yiqiladi. × 1.25 spread va slippage'ga qo'llanadi, swapga emas (F6 dagi kabi).

## 6. Signal soni (natijasiz)

2019-04…2026-10, 375 hafta: 197 long, 178 short. Dollar mos: 215 (108 / 107). (b) ustunlari equity boshlang'ich qiymatda deb olingan.

| Sinov | (a) | (b) $50 | (b) $100 | Shundan 1% ga sig'adi, $50 / $100 |
|---|---|---|---|---|
| all-s1 | 375 | 365 | 375 | 301 / 342 |
| all-s2 | 375 | 320 | 365 | 154 / 301 |
| usd-s1 | 215 | 208 | 215 | 172 / 196 |
| usd-s2 | 215 | 183 | 208 | 92 / 172 |

Hamma sinovda 100 dan ko'p. `RiskGuard` pauzalari sonni kamaytirishi mumkin. $50 da tashlanadigan bitimlar asosan 2025–2026 da, chunki oltin ATR si o'sgan: u yerda $50 va $100 natijalari turli davrlarni ko'rsatadi.

**Xarajat riskning necha foizi, 1 × ATR stop, butun hafta ushlansa** (2 × ATR da yarmi):

| | Median | 90-persentil |
|---|---|---|
| Faqat Cent spreadi | 0.8% | 1.7% |
| Qabul ko'rinishidagi spread va slippage | 4.9% | 10.1% |
| Shu va swap, long | 11.1% | 17.4% |

Pozitsiya hajmi equity ning medianada 0.6–0.7 baravari, eng ko'pi 1.35 baravari (1 × ATR).

## 7. Darvozadan o'tish uchun nima kerak

DSR ≥ 90% va N = 141 da t-statistika taxminan 3.9 bo'lishi kerak (normal taqsimot, Sharpe tarqoqligi pastki chegarada). 7.6 yilda bu yillik Sharpe ~1.4, yoki 375 bitimda har birida standart og'ishning ~0.20 qismi. 0.2R va 1% riskda yiliga ~10%, ya'ni $50 da ~$5, $100 da ~$10. Manbadagi kunlik R² 0.012 ni hisobga olsak, bunga yetish ehtimoli past (INFERENCE).

**Oltin trendi:** 2019–2026 da narx $1 300 dan $3 900 gacha chiqqan. Hisobotda long va short alohida ko'rsatiladi. Foyda faqat long tomondan kelsa, bu "real yield signali" emas, oltin o'sishi deb yoziladi. Darvoza qarori shu bilan o'zgarmaydi, lekin demo'ga tavsiya qilinmaydi.

## 8. Kod va testlar

- `vektorix/backtest/f10_runner.py` (reja, ijro, 4 sinov), `f10_signals.py`, `scripts/f10_run.py` (yurgizish, qulf).
- `tests/unit/test_f10_runner.py`, `test_f10_signals.py`: 25 test, faqat sun'iy ma'lumot. Qamrov: look-ahead, long va short hisobi, gap'da stop, 3% chegara, margin, bayram, swap, oy chegarasida baholash, xarajat tartibi, DSR, qulf, reyestr.
- **Muzlatish (F9 dagi qulf):** `docs/research/f10/FREEZE.json` da `audit` aynan `{"decision": "APPROVED", "commit": "<40 belgili sha>"}` bo'lishi shart, boshqa har qanday yozuv rad etiladi. Skript ishlatadigan hamma fayl (`FROZEN`, test import'lar bo'yicha tekshiradi) yozuvda, o'sha commit'da va diskda bir xil bo'lishi kerak. Kirish fayllari sha256 si `F10_INPUTS.json` da. Tick fayllari bu ro'yxatda yo'q.

## 9. Cheklovlar

1. Cent lot, kontrakt va swap rasmiy sahifadan to'liq tasdiqlanmagan.
2. Cent spreadi 13 oy oltin namunasidan; 1.6 shu oylardagi yuqori chegara. 2020-03 da ayrim daqiqalarda nisbat 2.4 gacha.
3. FOMC va boshqa e'lonlar pozitsiya ochiq paytda bo'ladi. Kirish payti (dushanba 03:00) yirik AQSh e'lonlariga tushmaydi, alohida yangilik filtri yo'q.
4. Oltin narxining 2019–2021 qismi oldingi oilalarda ishlatilgan. F10 signali bilan narx birga ko'rilmagan.
