# F9: yirik e'londan keyingi momentum. Spetsifikatsiya va signal sanog'i (CENT MODELI, AUDITGA TAYYOR, MUZLATILMAGAN)

- **Holat:** oddiy hisobda egasi 2026-12-30 da yopgan (0 sinov). O'sha kuni egasi Exness Standard Cent hisobini tadqiqot modeli qilib oldi va F9 qayta ochildi. Egasi keyin 3 ta sinovni yurgizishni tanladi: kod yozilgan, muzlatish Cent shartlari tasdiqlanishini va auditor javobini kutadi. Joriy holat §0, §3 va §6 da; §1, §4, §5 va §8 oddiy hisob (0.01 lot) natijasi bo'lib, tarix uchun qoldirilgan. Hech narsa muzlatilmagan va yurgizilmagan, N = 141.
- **Sana:** 2026-12-30. **Bosqich:** 1 (qoida va sanoq). Bitim natijasi, foyda yoki PF **hisoblanmagan**; kirish daqiqasidan keyingi narx o'qilmagan.
- **Kod:** `vektorix/backtest/f9_events.py` (hodisalar va signal), `scripts/f9_calendar.py` (kalendar), `scripts/f9_count.py` (sanoq), `vektorix/backtest/f9_runner.py` (ijro va hisob), `scripts/f9_run.py` (yurgizish, qulflangan), `tests/unit/test_f9_events.py` va `tests/unit/test_f9_runner.py` (32 test, faqat sun'iy ma'lumot).
- **Ma'lumot:** `docs/research/f9/events_2016_2026.csv` (723 e'lon), `docs/research/f9/signal_census.json` (oddiy hisob), `docs/research/f9/signal_census_cent.json` (Cent).
- Belgilar: **FACT** (o'qilgan yoki o'lchangan), **INFERENCE** (xulosa), **ASSUMPTION** (tekshirilmagan faraz).

## 0. Standard Cent modelida qayta ko'rish (2026-12-30)

**Model (`research/phase4/EXNESS_CENT_MODEL.md`):** Cent lot oddiy lotdan 100 marta kichik, eng kichik hajm 0.01 Cent lot, komissiya yo'q. Spread Pro tick'laridagidan 2 marta keng olindi; 27 oylik haqiqiy Cent tick namunasida o'rtacha nisbat ko'pi bilan 1.6, ya'ni x2 ehtiyotkor. Signal va spread darvozasi Pro tick'ida qoladi, kengroq spread kirish va stop'ni siljitadi. **Eng kichik hajm rasmiy manbada tasdiqlanmagan (manbalar bir-biriga zid)**: uni faqat Cent terminalidagi "Specification" oynasi hal qiladi, ungacha birorta natija demo yoki real savdoga asos bo'lmaydi. **Agar eng kichik hajm 0.01 oddiy lotga teng chiqsa** (`research/EXNESS_CENT_ACCOUNT_NOTES.md` dagi (a) o'qish), bu bo'limdagi (b) sonlari bekor va §4 dagi sonlar qaytadi.

**Signal soni, faqat asosiy e'lonlar (1-daraja: NFP, GDP birinchi nashri, FOMC, ECB / BoE), CPI va PCE siz.** (b) da $50 va $100 bir xil: minimal lotda birorta bitim 3% dan oshmaydi.

| Instrument | T = 1, k = 1.0 | **T = 5, k = 1.0** | T = 1, k = 1.5 | T = 5, k = 1.5 |
|---|---|---|---|---|
| EURUSD | 100 | **134** | 65 | 87 |
| GBPUSD | 89 | **132** | 54 | 95 |
| XAUUSD | 93 | **119** | 63 | 80 |

- Asosiy e'lonlarning o'zi 100 ga **faqat T = 5, k = 1.0 da yetadi**. EURUSD T = 1 aynan 100, risk moduli bitta bitimni to'xtatsa ham yiqiladi.
- CPI va PCE qo'shilsa 240 / 240 / 231 bo'ladi, lekin ular endi ro'yxatga kiritilmaydi.
- Sonlar `RiskGuard` pauzalaridan oldingi. Zaxira: 34 / 32 / 19 bitim. Yiliga o'rtacha 12–13 bitim.
- 1% riskda pozitsiya hajmi equity ning medianada 2–3 baravari; 10x dan oshgani EURUSD 3, GBPUSD 1, oltin 0 ta.

**Xarajat stop riskining necha foizi (T = 5, k = 1.0, asosiy e'lonlar), median / 90-persentil:**

| Instrument | Faqat Cent spreadi | Qabul ko'rinishi S2-CENT (§3) |
|---|---|---|
| EURUSD | 3.9% / 8.7% | 17.9% / 38.2% |
| GBPUSD | 3.8% / 8.5% | 16.4% / 36.1% |
| XAUUSD | 3.1% / 8.0% | 18.7% / 48.0% |

**Nima bo'lsa darvozadan o'tadi (INFERENCE, natijasiz arifmetika).** DSR >= 90% va N = 141 da t-statistika taxminan 3.9 bo'lishi kerak (normal taqsimot, Sharpe tarqoqligi pastki chegara 1/√T da). 119–134 bitimda bu har bitimda xarajatdan keyin standart og'ishning **0.34–0.36** qismi, ya'ni og'ish ~1R bo'lsa ~0.35R sof foyda. Xarajat bilan birga ~0.5–0.55R yalpi davom etish kerak. §2 dagi manbalar esa bir necha daqiqadan keyin o'rtacha davom etish deyarli yo'qligini yoki qaytishni ko'rsatadi.

**Tezlik:** shunday natija chiqqan taqdirda ham 13 bitim x 0.35R x 1% ≈ yiliga 4.5%, ya'ni $50 da ~$2.3, $100 da ~$4.5.

**Sinovlar: 3 ta** (egasi qarori, 2026-12-30), `F9-EURUSD-T5`, `F9-GBPUSD-T5`, `F9-XAUUSD-T5`; asosiy e'lonlar, k = 1.0, qolgan qoida §3 dagidek, `n_sharpes = 3`. §5 dagi 4 sinov o'rnini bosadi. Tanlash faqat sanoq bo'yicha.

**Tavsiyam yurgizmaslik edi** (manbalar qarshi, 119–134 bitimda juda katta ustunlik kerak, foyda tezligi past). Egasi buni ko'rib, sinashni tanladi. Tartib: Cent shartlari tasdiqlanadi, qoida muzlatiladi, auditor tekshiradi, keyin **bir marta** yurgiziladi. Natijadan keyin qoida o'zgarmaydi.

## 1. Xulosa (oddiy hisob, 0.01 lot)

1. **$50 depozit: to'xtatiladi.** Qaror ko'rinishi (b) da hech bir instrument va hech bir variant 10 yilda 100 bitim bermaydi (eng ko'pi 64).
2. **Oltin (XAUUSD): to'xtatiladi.** (b) da $50 da ko'pi bilan 10, $100 da ko'pi bilan 30 signal. 0.01 lot = 1 unsiya, medianadagi stop $6–8, 3% chegara esa $100 da $3.
3. **$100, EURUSD va GBPUSD:** faqat eng keng variant (1- va 2-daraja e'lonlar, `k = 1.0`) 100 dan oshadi: 125 / 132 va 109 / 115. Zaxira kichik, §5 dagi sezgirlikka qarang.
4. **Asl manbalar F9 ni qo'llab-quvvatlamaydi**, ikkitasi to'g'ridan-to'g'ri qarshi (§2).
5. **(b) ko'rinishi aynan kuchli reaksiyalarni tashlab yuboradi** (NFP signallarining 30–45% i, PCE ning 94–98% i qoladi). Ya'ni qolgan bitimlar "volatillik zarbasidan keyingi momentum" gipotezasini emas, asosan tinch e'lonlarni sinaydi (INFERENCE).

## 2. Asl manba va reyestrdagi ta'rifdan farqi

**Reyestr:** `research/ROADMAP_TASK_REGISTER.md` da faqat holat yozilgan ("S2 kutmoqda"). Ta'rif `research/phase4/HYPOTHESIS_CARDS_V4.md` dagi F9 kartasida: "kutilmagan natija bir necha daqiqada narxga to'liq singmaydi, birinchi 1–5 daqiqadan keyingi yo'nalish davom etadi". Eslatma: `research/STRATEGY_RESEARCH_part_A.md` da F9a/F9b boshqa narsa (RSI va Bollinger o'rtachaga qaytish), bu yerda ular ishlatilmaydi.

| Manba | Nima deydi | F9 kartasi bilan |
|---|---|---|
| Ederington, Lee 1995 (JFQA 30, annotatsiya o'qildi) | Narx 10 soniyada harakatlana boshlaydi, 40 soniyada asosan tugaydi; ortiqcha reaksiya belgilari 2–3-daqiqada tuzatiladi | **Qarshi:** T = 1 daqiqada davom etish emas, qaytish kutiladi |
| Ederington, Lee 1993 (JF 48, faqat annotatsiya; 2026-11-21 tekshiruvidan) | Birinchi daqiqadan keyingi o'zgarishlar birinchi daqiqa qaytimidan deyarli mustaqil | **Qarshi** |
| Chaboud va b. 2004 (Fed IFDP 823, §4.3, 17–18-bet, o'qildi) | E'londan bir necha daqiqa keyingi kutilgan kurs bir soat keyingisi bilan deyarli bir xil | **Qarshi** (surprise bo'yicha) |
| Chaboud va b. 2007 (Fed IFDP 903, annotatsiya va kirish) | Narx darhol sakraydi, savdo hajmi va volatillik ~15 soniyadan keyin oshadi | Yo'nalish davomi haqida dalil yo'q |
| Andersen va b. 2003 (AER 93; 2026-11-21 tekshiruvidan, bugun server ochilmadi) | Sakrash, keyin kam harakat; volatillik ~1 soatda so'nadi | Yo'nalishga qarshi; H = 60 daqiqaga tayanch |
| Evans, Lyons 2005 (JIMF 24, annotatsiya o'qildi) | Yangilik mijozlar savdosini kunlar davomida o'zgartiradi, narxga ta'siri saqlanadi | Yagona ijobiy dalil, lekin **kunlar** darajasida va order-flow orqali, 5–60 daqiqada emas |

**Farqlar:**
1. Hech bir manbada savdo qoidasi yo'q. `T`, `k`, stop, `H`: hammasi bizniki. Shuning uchun F9 natijasi biror maqolani tasdiqlamaydi ham, rad etmaydi ham.
2. Manbalar **surprise** (natija − konsensus) ni o'lchaydi. Bizda konsensus yo'q, signal faqat narx harakatidan olinadi.
3. Kartadagi "1–5 daqiqadan keyin davom etadi" jumlasi keltirilgan manbalardan kelib chiqmaydi.

**Oldingi qarorlardan farq:** D-133 OD-1 (uchta instrumentni bitta sinovda birlashtirish, `n_eff ≥ 200`) o'rniga joriy topshiriq bo'yicha har sinov bitta instrument va ≥ 100 bitim. Bu egasining 2026-11-21 dagi qarorini almashtiradi.

## 3. Qoida (oldindan qotiriladi)

| Band | Qoida |
|---|---|
| Sinov qiymatlari | Faqat 1-daraja e'lonlar, `T = 5` daqiqa, `k = 1.0` (uchala instrumentda) |
| Hodisalar | 1-daraja: NFP, GDP ning birinchi nashri, rejali FOMC, EURUSD uchun ECB, GBPUSD uchun BoE. 2-daraja: CPI, 08:30 dagi PCE. Savdo qilinmaydi: GDP qayta ko'rishlari, 10:00 dagi PCE, favqulodda qarorlar |
| Vaqt | Rasmiy e'lon vaqti `T0`. ECB 2022-07-21 dan 14:15 / 14:45 (avval 13:45 / 14:30), ECB press-relizi 2022-06-27 |
| To'qnashuv | [T0 − 15 daq, chiqish] ichida ikki 1-daraja e'lon: bitta, oldingisi. 1- va 2-daraja: 1-daraja savdo qilinadi, belgi qo'yiladi. Ikki 2-daraja: keyingisi tashlanadi |
| Boshlang'ich narx | `T0 − 10 s` dagi oxirgi mid (o'lchangan soat xatosi 6 s gacha) |
| Signal | `T0 + T` da `\|mid harakati\| ≥ k × odatiy harakat`. Odatiy harakat: shu turdagi **oldingi** 12 e'londagi `\|harakat\|` medianasi, kamida 6 tasi bo'lsa. Kelajak ma'lumoti ishlatilmaydi (testda tekshirilgan) |
| Kirish | `T0 + T` dan keyingi birinchi tick, ko'pi bilan 60 s kutiladi: long ask, short bid. Yo'nalish harakat tomoniga |
| Spread darvozasi | Kirishda spread > 15 punkt (FX) yoki > 400 punkt (oltin) bo'lsa kirilmaydi |
| Stop | [T0 − 10 s, T0 + T] oralig'ining qarama-qarshi chekkasi (long: eng past bid, short: eng yuqori ask) va `s_med` bufer (EURUSD 7, GBPUSD 9, XAUUSD 163 punkt) |
| Maqsad | Yo'q |
| Chiqish | `min(T0 + 60 daq, keyingi press-konferensiya − 1 daq)`: press-konferensiya bo'lsa FOMC va BoE 29, ECB 44 (2022-07-21 dan 29) daqiqa. FOMC: 2018 gacha faqat mart, iyun, sentabr, dekabr, 2019 dan har safar. BoE: faqat choraklik hisobot oylari |
| Hajm | Risk 1%; yetmasa 0.01 lot. (a): hammasi, bayroq bilan. (b): 0.01 lotda stop zarari equity ning 3% idan oshsa tashlanadi. **Qaror (b) bo'yicha** |
| Risk | PR #9 dagi `RiskGuard` (kunlik 5%, DD 10/15/20%, ochiq risk 5%), `margin_covers_stop=True`: stop'dagi equity margindan katta bo'lmasa kirilmaydi (`SKIPPED_MARGIN`) |
| Tick tozalash | F6 dagi `clean_ticks` (commit `96136bc`), o'zgarishsiz qayta ishlatiladi |
| Hajm birligi | Cent lot = 1/100 oddiy lot (EURUSD, GBPUSD 1 000 birlik, XAUUSD 1 unsiya), eng kichigi va qadami 0.01 Cent lot (tasdiqlanmagan), leverage 1:100 |
| Signal narxi | Signal, harakat va spread darvozasi xom tick'da; stop Cent spreadi (x2) qo'llangan narxda |
| Xarajat (S2-CENT) | Ijro spreadi = o'sha tick'dagi spread x2 (Cent) x1.5 (S2) = x3, ya'ni e'londagi kengayish o'zi bilan kiradi. Sirpanish kirishda ham, chiqishda ham: FX 1 pip + kengaytirilgan spreadning yarmi, oltin kengaytirilgan spread x1.5. x1.25 da spread ham, sirpanish ham oshadi. Komissiya 0 |
| Stop ijrosi | Tegish bo'lgan tick narxida, stop darajasida emas; sakrash zarari to'liq olinadi |
| Swap | Hamma chiqish 17:00 Nyu-Yorkdan oldin. Bozor yopilib chiqish kechiksa, nominal swapning 2 baravari olinadi. F6 dagi W1 va G90 bu yerda ishlatilmaydi: tunda pozitsiya yo'q, ochilish gapida kirish yo'q |

F1/F6 dagi "stop < 15 × spread bo'lsa kirmaslik" qoidasi F9 dizaynida yo'q va qo'shilmadi. Qo'shilsa, $100 dagi sonlar 85 / 105 (EURUSD, T = 1 / 5) va 61 / 84 (GBPUSD) bo'ladi, ya'ni to'rttadan bittasi qoladi.

## 3a. E'lon vaqti istisnolari (2026-12-30 auditdan keyin to'liq qayta tekshirilgan)

Tekshiruv: BEA ning 239 sahifasidagi embargo satri va ECB ning 88 press-relizidagi press-konferensiya vaqti o'qildi; FOMC sahifalaridagi "For release at" satri; BLS ning kechikkan e'lon sahifalari; barcha 1-daraja e'lonlarda daqiqalik tick **soni** (narx emas).

| Istisno | Kalendarda | Manba |
|---|---|---|
| BoE 2020-08-06, 2020-11-05 | 07:00 London (12:00 emas) | Bank bayonotlari, 2020-07-07 va 2020-11-04; tick soni ham 07:00 da sakraydi |
| BoE 2020-05-07 | **savdo qilinmaydi** | Matbuot va tick'lar 07:00 ni ko'rsatadi, Bankning o'z bayonoti topilmadi |
| BoE 2025-05-08 | 12:02 | Bank bayonoti, 2025-05-06 |
| GDP, 2018 3-chorak | 2018-10-26 (arxivda 10-25 edi) | BEA sahifasidagi embargo satri |
| PCE 2019-02-19, 2018-03-29, 2018-04-30 | 2019-03-01; qolgan ikkitasi 08:30 | BEA embargo satri (faqat 2-daraja, belgi uchun) |
| PCE 2021-11-24 | chiqarildi | sahifa 08:30, arxiv 10:00: zid |
| FOMC 2020-03-03, 03-15, 03-23 | savdo qilinmaydi | navbatdan tashqari. BoE 2020-03-11 va 03-19, ECB 2020-03-18 va 2022-06-15 ro'yxatda umuman yo'q |
| ECB | 2022-07-21 dan 14:15 / 14:45 | 52 reliz 14:30, 36 reliz 14:45 press-konferensiya vaqtini yozadi, o'tish sanasi aynan shu |
| AQSh hukumati to'xtashi | GDP 2019-02-28, 2025-12-23, 2026-02-20; NFP 2025-11-20, 2025-12-16, 2026-02-11; CPI 2025-10-24, 2025-12-18 | haqiqiy e'lon kunlari, vaqti 08:30. 2025-10 da NFP yo'q |

07:00 dagi ikki BoE qarorida press-konferensiya vaqti topilmadi; ushlash 08:00 da tugaydi, shuning uchun qisqartirish qo'yilmagan (ASSUMPTION). Tick soni sust bo'lgan kunlar (1-daraja 402 tadan ~30 tasi, asosan stavka o'zgarmagan ECB) rasmiy vaqtda qoldirildi: sust reaksiya vaqt xatosi emas.

## 4. Signal sanog'i, 2016-10 … 2026-10 (oddiy hisob, tarix)

**Eslatma:** jadval kalendar tuzatilishidan oldingi (§3a). Tuzatilgandan keyin farq har katakda ko'pi bilan 3 ta; joriy sonlar `signal_census.json` da.

Ko'rinish (b) boshlang'ich equity o'zgarmaydi deb sanalgan. `RiskGuard` pauzalari hisobga olinmagan, shuning uchun haqiqiy bitim soni faqat kamroq bo'lishi yoki equity bilan siljishi mumkin.

| Instrument | Daraja | T | k | E'lon | (a) | (b) $50 | (b) $100 |
|---|---|---|---|---|---|---|---|
| EURUSD | 1 | 1 | 1.0 | 314 | 100 | 19 | 58 |
| EURUSD | 1 | 5 | 1.0 | 314 | 134 | 14 | 59 |
| **EURUSD** | **1+2** | **1** | **1.0** | 535 | 187 | 64 | **125** |
| **EURUSD** | **1+2** | **5** | **1.0** | 535 | 238 | 51 | **132** |
| EURUSD | 1+2 | 1 | 1.5 | 535 | 120 | 34 | 68 |
| EURUSD | 1+2 | 5 | 1.5 | 535 | 153 | 28 | 68 |
| GBPUSD | 1 | 1 | 1.0 | 321 | 89 | 14 | 40 |
| GBPUSD | 1 | 5 | 1.0 | 321 | 131 | 3 | 42 |
| **GBPUSD** | **1+2** | **1** | **1.0** | 544 | 173 | 57 | **109** |
| **GBPUSD** | **1+2** | **5** | **1.0** | 544 | 239 | 39 | **115** |
| GBPUSD | 1+2 | 1 | 1.5 | 544 | 107 | 29 | 57 |
| GBPUSD | 1+2 | 5 | 1.5 | 544 | 171 | 19 | 63 |
| XAUUSD | 1 | 1 | 1.0 | 241 | 93 | 0 | 3 |
| XAUUSD | 1 | 5 | 1.0 | 241 | 119 | 0 | 4 |
| XAUUSD | 1+2 | 1 | 1.0 | 464 | 185 | 10 | 30 |
| XAUUSD | 1+2 | 5 | 1.0 | 464 | 231 | 4 | 20 |

1-daraja va `k = 1.5` (uchala instrument): (a) 54–98, (b) $100 da ko'pi bilan 29. Oltin 1+2 va `k = 1.5`: (b) $100 da 15 va 7. To'liq jadval `signal_census.json` da.

**E'lon vaqti tekshiruvi (faqat tick soni):** yangi qo'shilgan davrlarda (2016-10…2017-03 va 2022-01…2026-10) NFP, CPI, GDP, FOMC va BoE e'lonlarining 94–100% ida tick tezligi e'londan keyin oshgan. ECB/EURUSD da 77%: vaqt rasmiy manbadan, reaksiya kuchsizroq.

## 5. Oddiy hisobdagi eski ro'yxat (bekor, §0 dagi 3 sinov amalda)

| Sinov | Instrument | Hodisalar | T | k |
|---|---|---|---|---|
| `F9-EURUSD-T1` | EURUSD | 1+2 | 1 daq | 1.0 |
| `F9-EURUSD-T5` | EURUSD | 1+2 | 5 daq | 1.0 |
| `F9-GBPUSD-T1` | GBPUSD | 1+2 | 1 daq | 1.0 |
| `F9-GBPUSD-T5` | GBPUSD | 1+2 | 5 daq | 1.0 |

- **Tanlash faqat sanoq bo'yicha** (≥ 100), natija bo'yicha emas. Narxi: 2-daraja adabiyotda kuchsiz (DEM/USD volatilligida CPI t = 1.02, Personal Income t = 0.10), u bitim soni uchun qo'shildi.
- $50 yurishi hisobot uchun bajariladi, lekin sanoq shartidan oldindan yiqilgan. Oltin yurgizilmaydi.
- Qolgan 5 o'rin ishlatilmaydi va boshqa oilaga o'tkazilmaydi. DSR `N = 141` o'zgarmaydi, `n_sharpes = 4`.

**Sezgirlik: (b) dagi son balansga bog'liq (FACT):**

| Sinov | $80 | $90 | $100 | $110 |
|---|---|---|---|---|
| `F9-EURUSD-T1` | 108 | 116 | 125 | 136 |
| `F9-EURUSD-T5` | 101 | 115 | 132 | 142 |
| `F9-GBPUSD-T1` | 94 | 103 | 109 | 114 |
| `F9-GBPUSD-T5` | 86 | 105 | 115 | 125 |

GBPUSD sinovlari balans $80 atrofida qolsa 100 bitimga yetmaydi.

## 6. Yurish va demo darvozasi (o'zgarmaydi)

- Har sinov alohida hisobda, $50 va $100 alohida, 2016-10 dan 2026-10 gacha **uzluksiz**. Hech narsa o'qitilmaydi, shuning uchun butun oyna baholanadi; birinchi signallar isitishdan (turga 6 e'lon) keyin. Yarim yillik kesim faqat hisobot (`by_period`).
- Darvoza (b) da: PF ≥ 1.1; ≥ 100 bitim; DSR ≥ 90%; xarajat ×1.25 da foydada; mark-to-market DD ≤ 20%; hisob 20% da to'xtasa yiqiladi.
- **Look-ahead:** kalendarda faqat vaqt bor (prognoz, natija yoki tuzatilgan qiymat yo'q, testda tekshirilgan). Kirish tick'idan keyingi hamma narx o'zgartirilsa ham, shu kirishgacha bo'lgan barcha qaror va yopilgan bitimlar bir xil qoladi (test). Yo'nalish e'londan keyingi 5 daqiqalik harakatdan; e'londan oldingi yagona narx taqqoslash nuqtasi (`T0 − 10 s`).
- **Vaqt mintaqasi:** har e'lon mahalliy rasmiy vaqtda (Nyu-York, Frankfurt, London) saqlanadi va UTC ga yozgi vaqt bilan o'tkaziladi; 723 qatorning hammasi, jumladan AQSh va Yevropa soati farq qiladigan haftalar testda tekshirilgan.
- **Qulf:** `scripts/f9_run.py` faqat `docs/research/f9/FREEZE.json` da aynan `{"decision": "APPROVED", "commit": "<to'liq 40 belgili sha>"}` bo'lsa ishga tushadi. Muzlatilgan fayllar ro'yxatda, o'sha commit'da va ish papkasida bir xil bo'lishi shart. Boshqa har qanday yozuv ("NOT approved", qisqa sha, qo'shimcha izoh) rad etiladi. Yurgizishda yuklanadigan barcha tadqiqot modullari ro'yxatda ekani testda tekshirilgan. FREEZE hali yaratilmagan.
- Bekor qilish: birorta shart bajarilmasa sinov rad etiladi, qutqaruvchi variant ochilmaydi.

## 7. Cheklovlar

1. Daraja ro'yxati 1990–2000-yillar manbalariga tayanadi, bizning davr va instrumentda o'lchanmagan.
2. `T0 + 1 daq` da slippage real hisobda o'lchanmagan (ASSUMPTION: S2). Exness yangilik atrofida marjani oshirishi mumkin; hisobda leverage 1:100 olingan (ASSUMPTION).
3. BoE sanalari 2016-11…12 va 2022-12…2026-09 uchun Bank saytidagi sahifalar ochilmadi (403), sanalar qidiruv natijalaridagi Bank e'lonlaridan olindi va tick sanog'i bilan tekshirildi (§3a).
4. 2025 AQSh hukumati to'xtashi sababli bitta NFP va bitta CPI nashri yo'q; 2025-12-23 GDP "initial" nashri birinchi nashr deb olindi.
5. Sanoqda harakat kattaligi va stop masofasi 2022+ davrda ham ko'rildi, kirishdan keyingi narx ko'rilmadi.
6. Kod haqiqiy ma'lumotda faqat signal sanash uchun yurgan (134 / 132 / 119); bitim natijasi hisoblanmagan.
7. FX sirpanishiga "spreadning yarmi" qismi F6 dagi S2 dan qattiqroq; natija ko'rilmasdan oldin, e'lon payti uchun tanlangan (ASSUMPTION).

## 8. Tavsiya (oddiy hisob, tarix)

2-bosqichga **o'tmaslik**. $50 va oltin sanoqdan yiqildi; qolgan to'rt sinov 100 chegarasini faqat adabiyotda kuchsiz e'lonlar qo'shilgani uchun o'tadi; manbalar F9 yo'nalishiga qarshi; (b) kuchli e'lonlarni chiqarib tashlaydi. Baribir sinash kerak bo'lsa, yuqoridagi 4 sinov shu holatda muzlatiladi.

## 9. Manbalar

- Ederington, Lee 1995: https://ideas.repec.org/a/cup/jfinqa/v30y1995i01p117-134_00.html
- Ederington, Lee 1993: https://onlinelibrary.wiley.com/doi/abs/10.1111/j.1540-6261.1993.tb04750.x
- Chaboud va b. 2004: https://www.federalreserve.gov/pubs/ifdp/2004/823/ifdp823.pdf
- Chaboud va b. 2007: https://www.federalreserve.gov/pubs/ifdp/2007/903/ifdp903.pdf
- Andersen va b. 2003: https://public.econ.duke.edu/~boller/Published_Papers/aer_03.pdf
- Evans, Lyons 2005: https://ideas.repec.org/p/nbr/nberwo/11041.html
- ECB vaqtlari: https://www.ecb.europa.eu/press/pr/date/2022/html/ecb.pr220627~73acedf868.en.html
- Ichki: `research/claude_science/s2_design/F9_tiering_rule.md`, `research/claude_science/source_check/SOURCE_CHECK.md`, `research/phase4/F9_S1_DATA.md`
