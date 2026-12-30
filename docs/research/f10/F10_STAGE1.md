# F10 (oltin makro), 1-bosqich: qoida, farqlar va signal soni

- **Sana:** 2026-12-30. **Holat:** oddiy (Pro) hisob uchun to'xtatildi; egasi Standard Cent modelida davom ettirdi (`PREREG_V4_F10_SPEC.md`). Foyda, yo'nalish natijasi yoki PF **hisoblanmagan**.
- **Xulosa:** oltinda signal yetarli (haftalik qoidada 127–496 ta), lekin $50 va $100 da (b) ko'rinishda **0 ta** bitim qoladi, kerak bo'lgani 100. Taklif qilinayotgan sinovlar soni: **0**.
- **Kod:** `vektorix/backtest/f10_signals.py`, `scripts/f10_signal_counts.py`, testlar `tests/unit/test_f10_signals.py` (5 ta). To'liq sanoq: `docs/research/f10/F10_SIGNAL_COUNTS.json`.

## 1. Asl manbada savdo qoidasi yo'q

F10 kartasi (`HYPOTHESIS_CARDS_V4.md`) Chicago Fed Letter 464 ga tayanadi (Barsky, Epstein, Lafont-Mueller, Yoo, 2021, "What Drives Gold Prices?"; [to'liq matni](https://www.chicagofed.org/publications/chicago-fed-letter/2021/464) o'qildi).

| Band | Manbada |
|---|---|
| Nima qilingan | uchta regressiya: yillik (1971–2019), choraklik (1971–2021), kunlik (2003-01…2021-02) |
| Real stavka koeffitsiyenti | yillik: +1 foiz punkt = real oltin −13.1%; kunlik: −0.011 (10 yillik TIPS) |
| Kunlik regressiya R² | **0.012**, ya'ni kunlik harakatning taxminan 1% i |
| Bog'liqlik turi | bir vaqtdagi; kelajakni bashorat qilish sinalmagan, mualliflar sabab emas, korrelyatsiya deydi |
| Kirish, chiqish, Stop-Loss, ushlash muddati, xarajat | **yo'q** |
| Dollar kursi | regressiyada **yo'q** |

Tashqi qidiruvda (bitta so'rov) haftalik TIPS signali bilan namunadan tashqarida sinalgan retsenziyalangan ish topilmadi. Erb va Harvey (2013) asl matni ochilmadi, u haqida S0.5 auditi yozganiga tayanildi.

## 2. Reyestrdagi ta'rif bilan farq

| Band | Asl manba | Reyestr / karta |
|---|---|---|
| Vaqt | o'sha davr ichidagi bog'liqlik | o'tgan hafta o'zgarishi keyingi hafta yo'nalishini beradi (manba buni aytmaydi) |
| Dollar | yo'q | ikkinchi omil sifatida qo'shilgan |
| Break-even inflyatsiya | bor, ta'siri real stavkadan katta | tushib qolgan |
| Savdo qoidasi | yo'q | eskiz: "o'zgarish belgisi bo'yicha yo'nalish yoki filtr" |

- F10 asl strategiyaning sinovi emas, bizning o'z gipotezamiz bo'ladi.
- **Instrument:** F10 faqat XAUUSD uchun yozilgan (`STRATEGY_RESEARCH_PROGRAM.md` §3). Manbada EURUSD va GBPUSD haqida hech narsa yo'q. Ular 4-bo'limda faqat ma'lumot uchun sanaldi.
- **Reyestr eskirgan:** trial byudjeti hali 36, N ≈ 132 deb turibdi; keyingi qarorlar F10 ga ≤ 9 sinov, N = 141. F7 dan farqli, **F10 qaytarib olinmagan**. Lekin qoida hech qachon yozilmagan va qaror qilinmagan (`prereg_v4/OPEN_ITEMS.md`, OI-23…OI-31).

## 3. Sanalgan qoidalar

- **Signal:** 10 yillik TIPS real yield (AQSh Treasury) o'zgarishi. Pasaysa long, ko'tarilsa short. Haftalik: ketma-ket haftalarning oxirgi qiymatlari farqi. Kunlik: ketma-ket qiymatlar farqi.
- **Kirish:** haftalikda keyingi haftaning birinchi savdo kuni, kunlikda qiymat kunidan keyingi savdo kuni. Qiymat o'z kunida ishlatilmaydi. H.10 dollar indeksi ishlatilmadi (haftalik va kechikib chiqadi); dollar omili EURUSD va GBPUSD yopilish narxlaridan.
- **Kunlik variantda look-ahead xavfi:** kotirovkalar ~15:30 New York da olinadi, saytga chiqish soati topilmadi. Server kuni 17:00 da boshlanadi, shuning uchun haqiqiy sinovda kirish keyingi kun ertalabiga surilishi kerak. Signal soniga ta'siri yo'q.
- **Stop:** manbada yo'q, loyiha qoidasi esa stopni talab qiladi. Uch qiymat sanaldi: 0.5, 1 va 2 × ATR(20 kun), faqat o'tgan kunlardan.
- **(b) ko'rinish:** 0.01 lotda stop zarari equity ning 3% idan oshsa bitim tashlanadi, ya'ni $50 da $1.50, $100 da $3.00. Equity boshlang'ich qiymatda deb olingan (foyda hisoblanmagani uchun taxmin).

## 4. Signal soni, 2016-10…2026-10

Tick'lar F6 yuklagichidan (`clean_ticks`, commit `96136bc`). Birinchi ~20 kun ATR uchun.

### XAUUSD

| Qoida | Haftalik (a) | Kunlik (a) | (b) $50 / $100, uchala stopda ham |
|---|---|---|---|
| Har o'zgarishda yangi bitim | 496 | 2245 | **0 / 0** |
| Yo'nalish almashganda (ushlab turish) | 249 | 1113 | **0 / 0** |
| Faqat dollar ham mos bo'lsa | 282 | 1281 | **0 / 0** |
| Dollar mos va yo'nalish almashganda | 127 | 645 | **0 / 0** |
| O'zgarish ≥ 10 bp | 145 | 127 | **0 / 0** |

**Nega 0:** 10 yildagi eng past ATR(20) $9.15, medianasi $24, 2026 yilda $103 (0.01 lot = 1 uns, ya'ni $1 harakat = $1). Yarim ATR ning eng kichigi ham $4.58, chegara $3.

- 100 ta bitim (b) ga sig'ishi uchun haftalik qoidada stop $50 da ATR ning **0.12** qismidan, $100 da **0.23** qismidan oshmasligi kerak. Bir hafta ushlanadigan pozitsiyaga bunday stop kunlik shovqin ichida qoladi, bu boshqa strategiya bo'lardi.
- 1 × ATR stop bilan 100 ta haftalik signal 3% ga sig'ishi uchun kapital kamida **~$430**, 2026 yildagi median ATR da bitta bitim uchun **~$3 450**.
- Eng kichik lotning qiymati ham katta: median $1 815, ya'ni $50 ning 36 baravari, $100 ning 18 baravari. Loyiha diapazoni 1–10x.

### Xarajat riskning necha foizi (XAUUSD, haftalik, median)

| Stop | Faqat spread |
|---|---|
| 0.5 × ATR | 1.3% |
| 1 × ATR | 0.7% |
| 2 × ATR | 0.3% |
| 3% chegaraga teng stop, $50 ($1.50) | **10%** |
| 3% chegaraga teng stop, $100 ($3.00) | **5%** |

Bu quyi chegara: slippage va swap kirmagan. Qabul ko'rinishidagi (W1) swap ustamasining o'zi (yillik 2.19%; demo kuzatuvda swap 0 edi) bir haftada ~$0.76, spreaddan ($0.15) ~5 baravar katta. $1.50 lik stopda bu riskning yana ~50% i.

### EURUSD va GBPUSD (F10 emas, faqat ma'lumot)

| Haftalik, har o'zgarishda | (a) | (b) $50 / $100, 0.5 × ATR | (b), 1 yoki 2 × ATR | Spread / risk, 0.5 × ATR |
|---|---|---|---|---|
| EURUSD | 496 | 0 / 118 | 0 / 0 | 8.7% |
| GBPUSD | 496 | 0 / 4 | 0 / 0 | 13.0% |

Kunlikda EURUSD $100 da, faqat 0.5 × ATR bilan 507 (har o'zgarish), 249, 288 va 153 ta chiqadi. $50 da hech bir variantda bitta ham yo'q. Bu sonlar F10 ni saqlab qolmaydi: signalning EURUSD ga aloqasi haqida manba yo'q, yarim kunlik ATR stopni esa men sanoq uchun oldim, u hech qaysi manbadan emas.

## 5. Tekshiruv

Alohida yozilgan kod (pandas, FRED `DFII10`, boshqa kun chegarasi) haftalik sanoqni takrorladi: 498 / 250 / 145, asosiy kodda 496 / 249 / 145. Farq oynaning ikki chetidan: ATR to'lmagan birinchi hafta va kirishi 2026-10 dan keyinga tushadigan oxirgi hafta. Eng past ATR ikkalasida $9.15.

## 6. Taklif

1. F10 0 sinov bilan yopilsin: "$50–$100 da bajarib bo'lmaydi". Shu sababli spetsifikatsiya yozilmadi.
2. DSR uchun N = 141 o'zgarmasin.
3. **Qayta ochish sharti:** Exness Standard Cent hisobida `XAUUSDc` ning eng kichik hajmi haqiqatan 100 marta kichikligi tasdiqlansa. `EXNESS_CENT_ACCOUNT_NOTES.md` da ikki o'qish bor va u tekshirilmagan. Tekshirish: demo Cent hisobda `Export_SymbolSpec` skripti. Bu faqat F10 ga emas, lot sababli yiqilgan boshqa oilalarga ham tegishli.
4. Qayta ochilsa ham kutilgan natija past: manba bashoratni emas, bir vaqtdagi bog'liqlikni ko'rsatadi.

## 7. Cheklovlar

- Spread haftalikda ochilishdan keyingi birinchi soat medianasi, kunlikda kun medianasi. Birinchi tick'dagi spread kattaroq bo'lishi mumkin.
- Kapital o'ssa (b) da bitim paydo bo'lishi mumkin, lekin birinchi bitim ochilmagani uchun kapital o'zgarmaydi.
- TIPS qiymatlari hozirgi fayldan. Treasury keyin tuzatgan bo'lsa, o'sha kungi qiymat farq qilishi mumkin; tekshirilmagan.

## 8. Qayta yurgizish

```
python scripts/f10_signal_counts.py --data <PROJECT_ROOT>\data\curated\exness --macro <PROJECT_ROOT>\data\macro --cache <papka> --out <hisobot.json>
```
