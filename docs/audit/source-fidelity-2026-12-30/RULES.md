# 6 sinov qoidasi: asl manbada nima yozilgan (2026-12-30)

Bu fayl va `scripts/audit_source_fidelity/independent.py` eski dvigatel kodi va eski bitimlar ro'yxati **ochilmasdan** yozildi. O'qilganlari: asl manbalar, `research\STRATEGY_SPECIFICATIONS.md`, `research\phase3\F2_SPEC_DRAFT.md`, `F1_F3_F4_SPEC_DRAFT.md`, `docs\decisions.md`, 96 sinovning yig'ma jadvali.
Bu tekshiruv. Parametr tanlanmadi, reyestrga yozilmadi.

## Tanlov

- Talabga eng yaqin 3 ta (GBPUSD): `F2-GBPUSD-k1.0`, `T-BREAKOUT_TARGETS-H1-TP1-GBPUSD`, `F4-GBPUSD-N60`.
- Tasodifiy 3 ta: `random.Random(20261230).sample(sorted(qolgan 93), 3)` -> `F3-XAUUSD-m1.5`, `T-NR-M15-INF-HARD-EURUSD`, `T-NR-M15-INF-CLOSEBAS-XAUUSD`. Uchinchisi ikkinchisi bilan bir oiladan, shuning uchun o'rniga hali olinmagan oilalardan (F1, Troika, Turtle; 27 ta) `random.Random(20261230).choice(sorted(...))` -> `T-TURTLE-D1-XAUUSD`.

## Manbalar

| Sinov | Asl manba | Holat |
|---|---|---|
| Turtle D1 | Curtis Faith, "Original Turtle Rules" (PDF, 2005; https://oxfordstrat.com/coasdfASD32/uploads/2016/01/turtle-rules.pdf); kanaldagi Pine v4 fayl va `Turtle_EA_Qollanma.txt` | o'qildi |
| Breakout Targets | `0101_Breakout_Targets.rar_\Breakout Targets.txt` (Pine v6, 293 satr) | to'liq o'qildi |
| NR | `0488_smart.rar_\smart\smart nr2.txt` (Pine v6) va Pine hujjati: [User-defined functions](https://www.tradingview.com/pine-script-docs/language/user-defined-functions/), [CW10003](https://www.tradingview.com/pine-script-docs/errors/CW10003/) | to'liq o'qildi |
| F2 | **Tashqi manba yo'q.** Qoida loyihaning o'z gipotezasi (`PHASE3_RESEARCH_BLUEPRINT.md` §3). Eng yaqin maqola Gao, Han, Li, Zhou (JFE 2018) boshqa qoida | maqola o'qildi |
| F4 | **Tashqi manba yo'q.** O'z gipotezasi; ilhom Moskowitz, Ooi, Pedersen (JFE 2012) | maqola o'qildi |
| F3 | **Tashqi manba yo'q.** O'z gipotezasi; ilhom Nagel (RFS 2012), faqat aksiyalar | Nagel matni ochilmadi (NBER PDF o'rniga HTML qaytardi) |

## Asl qoida va bizdagi farq

### 1. Turtle System 1 (Faith, 18-26-betlar)

- Kirish: narx oldingi 20 kun maksimumidan bir tick oshsa, **kun ichida darhol**; kun yopilishini kutish yo'qligi alohida aytilgan. Gap bo'lsa ochilishda.
- Oxirgi 20 kunlik yorilish (olingan yoki olinmagan) foydali bo'lgan bo'lsa, signal o'tkaziladi; bunda 55 kunlik yorilishda kiriladi.
- Stop 2N, N = 20 kunlik Wilder o'rtachasi. Har N/2 da yangi birlik, ko'pi 4 ta, stop oxirgi birlikdan 2N.
- Chiqish: 10 kunlik qarama-qarshi ekstremum, kun ichida.

| Farq | Bizda | Tur |
|---|---|---|
| T1 | kirish va chiqish **kun yopilishida**, order keyingi kun boshida (SS-12) | ataylab, hujjatda bor; manbaga **zid** |
| T2 | oxirgi foydali yorilishdan keyin o'tkazish va 55 kunlik zaxira kirish yo'q (SS-13) | ataylab, hujjatda bor |
| T3 | birlik qo'shish yo'q (SS-13) | ataylab, hujjatda bor |
| T4 | 2N da 1% risk (manbada 2%) | faqat hajm |

### 2. Breakout Targets (Pine)

- `wma(|c-o|, 99)` `ema(|c-o|, 99)` dan pastga kesib o'tganda va yopilish quti ichida bo'lsa quti chiziladi: oxirgi pivot (49/49) va undan keyingi qarama-qarshi ekstremum. Bir vaqtda bitta quti.
- Yopilish qutidan chiqsa signal. SL = signal bari `low - 5*ATR(14)` (short: `high + 5*ATR`), TP1/2/3 = yopilishdan 0.5/1/1.5 R.
- **Yangi signal eski savdo chiziqlarini o'chirib, yangisini chizadi.** Chiqish qoidasi va hajm yo'q (indikator).

| Farq | Bizda | Tur |
|---|---|---|
| B1 | pozitsiya ochiq bo'lsa yangi signal e'tiborsiz (manbada yangisi eskisini almashtiradi) | spetsifikatsiyada `INFERENCE`; manbadan farq deb **yozilmagan** |
| B2 | TP fill narxidan, yopilishdan emas (SS-22) | ataylab |
| B3 | teng pivotlarda qat'iy `>` (SS-24); Pine'ning tenglik qoidasi hujjatda topilmadi | noaniq, ikkala variant hisoblandi |

### 3. Smart NR (Pine)

- n = 2..20 uchun: n-barlik diapazon oldingi 20 ta qiymatining eng kichigidan kichik bo'lsa NR(n). Setup birinchi paydo bo'lganda quti = n bar H/L.
- Tetik: `high >= quti tepasi` va `close > EMA200` (short simmetrik), **setup barining o'zidan boshlab**; tetik kutilayotgan qutini har doim tozalaydi. Oxirgi naqsh + 50 bar ichida yangisi yozilmaydi.
- TP = 2 quti balandligi, SL = qarama-qarshi chekka, **yopilish bo'yicha** (HARD varianti bizniki).

| Farq | Bizda | Tur |
|---|---|---|
| N1 | tetik setup baridan keyingi bardan (D-007) | ataylab: asl belgini real savdoda bajarib bo'lmaydi |
| N2 | trend filtri setup yopilishida muzlatiladi (SS-26) | ataylab |
| N3 | pozitsiya ochiq paytda daraja kesilsa quti yo'qolmaydi va pozitsiya yopilgach bozor narxida kiradi (manbada tetik uni sarflaydi) | manbadan farq deb **yozilmagan** |
| N4 | **Pine sikl qoidasi.** `isNR()` `for n = 2 to 20` ichida chaqiriladi. Pine hujjatiga ko'ra sikl ichidagi bitta chaqiruv hamma n uchun bitta tarix saqlaydi, ya'ni `r[1]` har doim oldingi barning **20 barlik** diapazoni. Demak ekrandagi indikator "2 barlik diapazon < 20 barlik diapazonlar minimumi" ni tekshiradi va setup deyarli har barda rost | spetsifikatsiya §6.4 da "tekshirilmagan" deb belgilangan. Hujjatdan INFERENCE; TradingView'da yurgizilmadi |

### 4-6. F2, F3, F4 (o'z gipotezamiz)

| Sinov | Eng yaqin adabiyot nima deydi | Bizdagi qoida |
|---|---|---|
| F2 | oldingi yopilishdan 10:00 gacha qaytim ishorasi bo'yicha **faqat oxirgi yarim soat** savdosi, stopsiz, S&P 500 ETF | London 08:00-09:00 harakati >= k x 20 kunlik mediana; 09:00 da kirish, stop = mediana, chiqish 20:45 UTC |
| F4 | 12 oylik qaytim ishorasi, 1 oy ushlash, volatillik bo'yicha hajm, 58 fyuchers portfeli, stopsiz | 60 kunlik ishora, du-chor kirish, 2 ATR stop, juma chiqish, bitta juftlik |
| F3 | qisqa muddatli teskari harakat, aksiyalar portfeli | sessiya ochilishidan m x mediana og'ishga qarshi kirish |

Shuning uchun bu uchtasida "manbadan to'g'ri ko'chirilganmi" savoli faqat gipoteza kartasi -> spetsifikatsiya -> kod zanjiriga tegishli. Kartadan yagona farq: F2 oynasi karta bo'yicha 07:00-08:00 UTC, spetsifikatsiyada London mahalliy 08:00-09:00 (D-094, natijadan oldin). Bu natijalar maqolalarni na tasdiqlaydi, na rad etadi.
