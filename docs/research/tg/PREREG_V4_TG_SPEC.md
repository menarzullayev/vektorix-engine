# Telegram kanal strategiyalari: 45 sinov (CENT MODELI, AUDITGA TAYYOR, MUZLATILMAGAN)

- **Sana:** 2026-12-30. Foyda, win rate va PF **hisoblanmagan**. `scripts/tg_run.py` qulflangan.
- **Tanlov:** egasi "kamida 100 signallilarning hammasi" variantini tanladi. N = 141 + 45 = **186**, `n_sharpes = 45`.
- **Qanday tanlangan:** stopi bor, stress xarajati <= 25%, har strategiyaga bitta TF (manbada bor bo'lsa o'sha, bo'lmasa H1), har instrument 1 sinov, o'sha instrumentda >= 100 signal (10 yil).
- **Parametr tanlash yo'q.** Bitta strategiya va instrument = bitta sinov. Natijadan keyingi har o'zgarish yangi sinov.
- **Eng katta shart:** eng kichik Cent loti (FX 10 birlik, oltin 0.01 unsiya) **faraz**. Natija demo'ga asos bo'lmaydi.
- **Reyestr:** `docs/research/tg/TRIAL_REGISTRY_v4_TG.json`.

## 1. Qoidalar

`*` = kanalning asl fayli topilmagan yoki o'qilmagan, qoida `research/STRATEGY_RESEARCH_part_A.md` / `part_B.md` dan.

| Strategiya | TF | Kirish | Stop | Chiqish | Qoida manbasi |
|---|---|---|---|---|---|
| RSI Signals | M5 | RSI14 79.9/19.9 zonasi, yoki 67.9/34.9 zonasida kuchli sham; zonadan chiqquncha bir marta | 70 pip | 80 pip | asl fayl |
| Pirate | M1 | 00:00-01:00 UTC; RSI6 M15 <30/>70 yoki RSI20 M1 <36/>64 va SMA8 M15 2 pip narida; buy/sell navbatlashadi; spread <= 3 pip | 35 pip | 20 pip | yozma spetsifikatsiya * |
| TopBottomEA | M1 | 18:00-02:00 UTC, BB kengligi 150-1000 punkt, WPR110 < -95 / > -5 | 800 punkt | 300 punkt yoki WPR qarama-qarshi chetga yetganda | yozma spetsifikatsiya * |
| TR AMD | H1 | 10 barlik tor quti, soxta yorilish, soya >= 30%, hajm > SMA20 | 1.5 ATR | 2R | yozma spetsifikatsiya * |
| GainzAlgo V2 | H1 | barqaror engulfing + RSI + 10 bar qaytishi | 1 ATR | 2R yoki teskari signal | yozma spetsifikatsiya * |
| DTC 6-EMA | H1 | 6 EMA lentasi yangi tartiblandi | narxning 0.25% | TP1 = 1R | yozma spetsifikatsiya * |
| Alpha Hunter | H1 | EMA(high/low)20 +/- ATR kanali yorildi, ADX >= 20, hajm > SMA20 | qarama-qarshi EMA | TP1 = 1R yoki teskari signal | asl fayl |
| Supertrend o'qlari | H1 | Supertrend 7 x ATR10 burildi, MA20, momentum | 3 ATR | TP1 = 1R | yozma spetsifikatsiya * |
| Shoh Ake Bank | H1 | likvidlik supurish + displacement, EMA200 o'chiq | 1.5 ATR | TP1 = 1R | yozma spetsifikatsiya * |
| Aziz Xalikov | H1 | pivot kanali sinishi (close[t-1]), RSI/divergensiya | oxirgi 20 bar ekstremumi | TP1 = 1R | yozma spetsifikatsiya * |
| Yetim Sham | H1 | 5 shamli naqsh, 1:1 tasdiqdan keyin yetim sham chetida limit, 50 bar | yetim sham diapazoni narida | 1R | yozma spetsifikatsiya * |
| TR Golden Fibo | H1 | pivot 20, to'lqin >= 5 ATR, 0.5-0.618 zona, naqsh, EMA50 | 100% darajadan 2% narida | TP1 = to'lqin + 0.272 | yozma spetsifikatsiya * |
| TR Trend Fibo | H1 | pivot 7 trend chizig'i sinishi | 5-60 bar ekstremumi (bo'lmasa 1.5 ATR) | TP1 = 0.618R | yozma spetsifikatsiya * |
| Madrimov Ribbon | H1 | MA75/90 lentasiga qaytish + BOS/CHoCH, H4 trend | 1.5 ATR | TP1 = 2 ATR | asl fayl |
| Turtle 20 kun | D1 | 20 kunlik kanaldan 1 punkt nari, kun ichida; oldingi yorilish foydali bo'lsa o'tkaziladi, 55 kunlik zaxira; har N/2 da birlik, ko'pi 4 | 2N, barcha birlik oxirgisidan | 10 kunlik kanal (kun ichida) | Faith qoidasi xulosasi (PR #11) |
| Smart NR (muallif niyati) | M15 | NR2..NR20 quti, setup baridan boshlab tetik, EMA200 | qarama-qarshi chekka, faqat M15 yopilishi bo'yicha | 2 quti balandligi | asl fayl (PR #11 kodi) |

## 2. Manba aytmagan joylarda bitta umumiy qaror (natijadan oldin)

1. **Bir nechta TP:** butun pozitsiya TP1 da yopiladi (eng kichik lotni bo'lib bo'lmaydi).
2. **Masofa bilan berilgan stop/TP** (pip, ATR, %, R) haqiqiy to'ldirish narxidan; **daraja** bilan berilgani darajaning o'zida.
3. **Bir sinovda bitta pozitsiya.** Ochiq paytdagi signal o'tkaziladi. Teskari signal faqat manba almashtirishni aytgan joyda (GainzAlgo, Alpha Hunter) yopib-ochadi.
4. **TF:** manbada yo'q bo'lsa H1. Oltinda 1 pip = $0.10. Sessiya va vaqt filtri faqat manbada borlarida.
5. **Hajm:** 1% risk (Turtle'da har birlikka), yetmasa eng kichik lot; (b) ko'rinish 3% dan oshganini rad etadi. Turtle manbasida 2N = 2%, biz loyiha riskini olamiz.
6. **Aziz:** manbadagi `close[1]` narxi bajarilmaydi, kirish shart ma'lum bo'lgan bar yopilishida bozor bo'yicha.
7. **Yetim Sham:** limit narxida to'ldiriladi (yaxshiroq narx berilmaydi), tasdiqdan keyin yetib borsa.
8. **Smart NR:** ikki talqindan "muallif niyati" (PR #11 asosiy qoidasi). Pine sikl talqini sinalmaydi. Stop yopilish bo'yicha, ya'ni serverda turadigan stop emas: gap'da zarar rejadan katta bo'lishi mumkin.
9. **Smart NR hisobotda belgilanadi** (`resting_stop: false`): bitta bitim zarari 3% dan oshishi mumkin; har sinovda eng katta bitta zarar (USD va depozit foizi) ko'rsatiladi. Qoida o'zgartirilmagan.
10. **Spread filtri (Pirate <= 3 pip, TopBottomEA <= 50 punkt):** signal daqiqasining o'rtacha Cent spreadiga (Pro x1.6) qo'llanadi; xarajat stressi bitimlar to'plamini o'zgartirmaydi.
11. **Pirate:** 5 pip yopish chizig'i (manbada talqin, INFERENCE) kiritilmadi. TopBottomEA'ning juftlikka xos parametrlari EURUSD/GBPUSD uchun yo'q.

## 3. Sinovlar ro'yxati

"Signal 10 yil" va xarajat: oldingi signal sanog'i (2016-10..2026-10, Pro spreadi; stress = spread x1.5 + slippage). "Davrda reja" va "sig'adi": shu koddan, qaror davrida; reja bitim soni emas (ochiq pozitsiya va risk chegarasi kamaytiradi), sig'ish stop masofasidan taxminiy.

| # | Sinov | Signal 10 yil | Davrda reja (2019-04..2026-10) | 3% ga sig'adi $50 / $100 | Xarajat % oddiy / stress | Belgi |
|---|---|---|---|---|---|---|
| 1 | `TG-rsi-EURUSD` | 6213 | 4732 | 4732 / 4732 | 0.9 / 4.2 |  |
| 2 | `TG-rsi-GBPUSD` | 6290 | 4781 | 4781 / 4781 | 1.1 / 4.5 |  |
| 3 | `TG-rsi-XAUUSD` | 6708 | 5093 | 5093 / 5093 | 2.1 / 6.2 |  |
| 4 | `TG-pirate-EURUSD` | 1630 | 1219 | 1219 / 1219 | 1.8 / 8.4 | asl manba emas * |
| 5 | `TG-pirate-GBPUSD` | 1798 | 1324 | 1324 / 1324 | 2.2 / 8.9 | asl manba emas * |
| 6 | `TG-pirate-XAUUSD` | 1858 | 1255 | 1255 / 1255 | 4.1 / 12.2 | asl manba emas * |
| 7 | `TG-topbottom-EURUSD` | 1447 | 982 | 982 / 982 | 0.8 / 3.7 | asl manba emas * |
| 8 | `TG-topbottom-GBPUSD` | 2436 | 1734 | 1734 / 1734 | 1.1 / 4.2 | asl manba emas * |
| 9 | `TG-amd-EURUSD` | 474 | 346 | 346 / 346 | 3.9 / 17.9 | xarajat > 15%, asl manba emas * |
| 10 | `TG-amd-GBPUSD` | 565 | 387 | 387 / 387 | 3.3 / 13.3 | asl manba emas * |
| 11 | `TG-amd-XAUUSD` | 221 | 171 | 171 / 171 | 2.8 / 8.4 | asl manba emas * |
| 12 | `TG-gainz-EURUSD` | 988 | 760 | 760 / 760 | 5.4 / 24.2 | xarajat > 15%, asl manba emas * |
| 13 | `TG-gainz-GBPUSD` | 942 | 741 | 741 / 741 | 4.8 / 19.4 | xarajat > 15%, asl manba emas * |
| 14 | `TG-gainz-XAUUSD` | 873 | 669 | 669 / 669 | 3.5 / 10.4 | asl manba emas * |
| 15 | `TG-dtc-EURUSD` | 895 | 685 | 685 / 685 | 2.3 / 10.8 | asl manba emas * |
| 16 | `TG-dtc-GBPUSD` | 920 | 712 | 712 / 712 | 2.4 / 9.9 | asl manba emas * |
| 17 | `TG-dtc-XAUUSD` | 866 | 658 | 658 / 658 | 3.4 / 10.2 | asl manba emas * |
| 18 | `TG-alpha-EURUSD` | 751 | 556 | 556 / 556 | 2.1 / 9.1 |  |
| 19 | `TG-alpha-GBPUSD` | 745 | 561 | 561 / 561 | 1.9 / 7.3 |  |
| 20 | `TG-alpha-XAUUSD` | 663 | 512 | 511 / 511 | 1.3 / 4.0 |  |
| 21 | `TG-supertrend-EURUSD` | 507 | 380 | 380 / 380 | 1.6 / 7.3 | asl manba emas * |
| 22 | `TG-supertrend-GBPUSD` | 533 | 407 | 407 / 407 | 1.4 / 5.6 | asl manba emas * |
| 23 | `TG-supertrend-XAUUSD` | 441 | 339 | 338 / 339 | 1.1 / 3.4 | asl manba emas * |
| 24 | `TG-shoh-EURUSD` | 858 | 656 | 656 / 656 | 3.6 / 16.1 | xarajat > 15%, asl manba emas * |
| 25 | `TG-shoh-GBPUSD` | 878 | 676 | 676 / 676 | 3.0 / 12.3 | asl manba emas * |
| 26 | `TG-shoh-XAUUSD` | 791 | 610 | 610 / 610 | 2.3 / 7.0 | asl manba emas * |
| 27 | `TG-aziz-EURUSD` | 604 | 446 | 446 / 446 | 1.7 / 7.6 | asl manba emas * |
| 28 | `TG-aziz-GBPUSD` | 610 | 456 | 456 / 456 | 1.4 / 5.8 | asl manba emas * |
| 29 | `TG-aziz-XAUUSD` | 610 | 462 | 458 / 461 | 1.1 / 3.2 | asl manba emas * |
| 30 | `TG-yetim-EURUSD` | 810 | 601 | 601 / 601 | 3.5 / 15.3 | xarajat > 15%, asl manba emas * |
| 31 | `TG-yetim-GBPUSD` | 843 | 657 | 657 / 657 | 3.0 / 12.1 | asl manba emas * |
| 32 | `TG-yetim-XAUUSD` | 891 | 655 | 653 / 655 | 2.5 / 7.4 | asl manba emas * |
| 33 | `TG-golden-EURUSD` | 269 | 212 | 212 / 212 | 1.2 / 5.4 | asl manba emas * |
| 34 | `TG-golden-GBPUSD` | 267 | 211 | 211 / 211 | 1.1 / 4.5 | asl manba emas * |
| 35 | `TG-golden-XAUUSD` | 246 | 186 | 184 / 185 | 0.9 / 2.7 | asl manba emas * |
| 36 | `TG-trendfibo-EURUSD` | 1821 | 1382 | 1382 / 1382 | 2.3 / 10.3 | asl manba emas * |
| 37 | `TG-trendfibo-GBPUSD` | 1821 | 1371 | 1371 / 1371 | 2.1 / 8.2 | asl manba emas * |
| 38 | `TG-trendfibo-XAUUSD` | 1807 | 1376 | 1372 / 1375 | 1.6 / 4.8 | asl manba emas * |
| 39 | `TG-madrimov-EURUSD` | 204 | 194 | 194 / 194 | 3.8 / 16.9 | xarajat > 15% |
| 40 | `TG-madrimov-GBPUSD` | 192 | 204 | 204 / 204 | 3.2 / 12.9 |  |
| 41 | `TG-madrimov-XAUUSD` | 201 | 187 | 187 / 187 | 2.6 / 7.7 |  |
| 42 | `TG-turtle20-EURUSD` | 127 | sanalmadi | - | 1.7 / 4.1 |  |
| 43 | `TG-turtle20-GBPUSD` | 116 | sanalmadi | - | 2.1 / 4.1 |  |
| 44 | `TG-turtle20-XAUUSD` | 114 | sanalmadi | - | 0.4 / 1.1 |  |
| 45 | `TG-nr-XAUUSD` | 3143 | 2380 | 2380 / 2380 | 7.2 / 21.5 | xarajat > 15% |

## 4. Ijro va xarajat (F9/F10 bilan bir xil)

| Band | Qiymat |
|---|---|
| Kotirovka | Pro tick'i (`clean_ticks`), spread x1.6 (Cent) |
| Qabul xarajati | S2 + W1 + G90; x1.0, x1.25, x1.5 |
| Swap daromadi | olinmaydi (musbat swap = 0) |
| Stop ijrosi | tegish tick'ining narxida (gap to'liq olinadi). TP limit, darajada. Bir tick'da ikkalasi: stop |
| Risk | `RiskGuard`: 3% bitim, 5% ochiq, 5% kunlik, DD 10/15/20%; leverage 1:100, margin stopda qoplanishi shart |
| Hisob | har sinov x $50 / $100 alohida, bitta uzluksiz hisob, faqat (b) ko'rinish |
| Davr | 2019-04..2026-10 (signal 2016-10 dan isitiladi) |
| Oy chegarasi | ochiq pozitsiya keyingi oyga o'tadi; hisob butun davrning daqiqalik kotirovkasida baholanadi (F6 xatosi yo'q) |

**Darvoza (o'zgarmagan):** PF >= 1.1, >= 100 bitim, DSR >= 90% (N=186), x1.25 da foyda > 0, DD <= 20%, to'xtamagan.

**Oldindan ma'lum:** Turtle 20 o'tkazib yuborish qoidasi bilan 100 bitimga yetmasligi ehtimoli katta. Signal bari, ayniqsa M1 (Pirate, TopBottomEA), Pro tick'idan qurilgan; TradingView/MT bilan solishtirilmagan.

## 5. Kod va testlar

`vektorix/backtest/tg_signals.py`, `tg_runner.py`, `scripts/tg_run.py`, `tests/unit/test_tg.py` (faqat sun'iy ma'lumot: look-ahead, TP/SL/signal chiqishi, oy chegarasi, limit, 3% chegara, Turtle birliklari, qulf, reyestr, ma'lumot istalgan barda kesilganda oldingi signallar o'zgarmasligi). Aziz'dagi kelajak bari xatosi (keyingi bar tasdiqlagan pivot) audit topgach tuzatildi. `risk_guard.py` ga bitta `track` metodi qo'shildi (chiqishi hali noma'lum pozitsiyani baholash). Qulf F10 dagi: `FREEZE.json` da aynan `{"decision": "APPROVED", "commit": "<40 belgili sha>"}`.
