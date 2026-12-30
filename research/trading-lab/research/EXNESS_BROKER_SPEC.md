# EXNESS_BROKER_SPEC — Exness instrument va hisob spetsifikatsiyasi

**Versiya:** 0.3 (QORALAMA) · **Olingan vaqt (UTC):** 2026-11-15T10:36Z · **Holat:** rasmiy yordam markazi qiymatlari yig'ildi; Exness Pro demo hisobidan (server `Exness-MT5Trial15`) symbol spetsifikatsiyasi eksport qilindi va "MT5 demo" ustuniga yozildi (§9, §10).
**Mashina o'qiydigan nusxa:** `EXNESS_BROKER_SPEC.json`. **Bog'liq:** `COST_MODEL_SPEC.md`, `GATE2_REPORT.md` §9.1, SS-05, D-037, D-044.

Belgilar: **FACT** = manba sahifasida o'qildi; **INFERENCE** = xulosa; **UNKNOWN** = manbada yo'q; **PENDING-MT5** = Exness demo hisobining terminalidan olinishi kerak.

## 1. Manbalar va olish usuli

Exness saytlari bu tarmoqdan to'g'ridan-to'g'ri ochilmadi: `get.exness.help` avtomatik so'rovga 403 qaytardi, brauzerda login sahifasiga yo'naltirdi; `www.exness.com` ulanishni uzdi. Shuning uchun sahifalarning **Internet Archive nusxalari** brauzerda o'qildi. Har bir qiymat arxiv surati sanasidagi holatni bildiradi, bugungi holatni emas.

| # | Sahifa | Arxiv surati | Sahifadagi yozuv | Havola |
|---|---|---|---|---|
| S1 | Trading account types | 2026-08-31 | Updated 1 month ago | https://web.archive.org/web/20260831224104/https://get.exness.help/hc/en-us/articles/360013782240-Trading-account-types |
| S2 | Forex | 2026-10-03 | Updated 16 days ago | https://web.archive.org/web/20261003235041/https://get.exness.help/hc/en-us/articles/17854278192284-Forex |
| S3 | Commodities | 2026-10-05 | Updated 2 days ago | https://web.archive.org/web/20261005093747/https://get.exness.help/hc/en-us/articles/17854173039388-Commodities |
| S4 | About swap | 2026-10-04 | Updated 16 days ago | https://web.archive.org/web/20261004035314/https://get.exness.help/hc/en-us/articles/360014709151-About-swap |
| S5 | Instrument trading hours | 2026-03-09 | Updated 3 days ago | https://web.archive.org/web/20260309172439/https://get.exness.help/hc/en-us/articles/4405235684498-Instrument-trading-hours |
| S6 | Are trading accounts charged a commission fee? | 2025-09-19 | Updated 8 months ago | https://web.archive.org/web/20250919213416/https://get.exness.help/hc/en-us/articles/360012007919-Are-trading-accounts-charged-a-commission-fee |
| S7 | Margin call and stop out levels by account type | 2025-07-17 | Updated 3 months ago | https://web.archive.org/web/20250717125239/https://get.exness.help/hc/en-us/articles/360014693340-Margin-call-and-stop-out-levels-by-account-type |
| S8 | Account type suffixes | 2026-10-03 | Updated 7 days ago | https://web.archive.org/web/20261003143521/https://get.exness.help/hc/en-us/articles/360014560220-Account-type-suffixes |

Qidiruv tizimi natijalari (snippet) manba sifatida **ishlatilmadi**; faqat sahifa topish uchun.

## 2. Hisob konfiguratsiyasi

| Parametr | Qiymat | Holat |
|---|---|---|
| Broker / platforma | Exness / MT5 | qaror (D-037) |
| **Hisob turi** | **Pro (demo)**, ijro: Market | qaror (D-045); spread bilan tasdiqlash kutilmoqda (§3) |
| Hisob valyutasi | USD | qaror (SS-04) |
| Kapital | 10 000 USD (qaror uchun), 1 000 USD (alohida ssenariy) | qaror (SS-04) |
| Yelka | 1:100 | qaror (D-045); Exness maksimal yelkasi ancha yuqori (§4) |
| Server vaqti | UTC+0 — "Our trading servers follow the UTC+0 timezone" | FACT (S5) |
| Instrumentlar | EURUSD, GBPUSD, XAUUSD | qaror |

Oqibati: Exness MT5 da D1 bari **UTC yarim tunda** ochiladi. Spetsifikatsiyadagi Nyu-York 17:00 D1 chegarasi (SS-02) terminalning o'z barlari bilan emas, tick'lardan quriladigan barlar bilan olinadi (D-035, `GATE2_REPORT.md` §3.2).

## 3. Dataset qaysi hisob turining kotirovkasi? (tuzatish)

- **FACT (S8):** Exness instrument nomlari hisob turiga qarab qo'shimcha oladi: Standard — `m` (`EURUSDm`), Standard Cent — `c`, Pro — **qo'shimchasiz**, Raw Spread — qo'shimchasiz yoki `r`, Zero — qo'shimchasiz yoki `z`.
- **FACT (HEAD so'rovi, 2026-11-15):** tick mirror'da alohida kataloglar bor: `EURUSD`, `EURUSDm`, `EURUSDc`, `EURUSD_Raw_Spread`, `EURUSD_Zero_Spread`, `EURUSD_Standart_Plus`.
- **FACT:** bizning dataset qo'shimchasiz katalogdan (`EURUSD`, `GBPUSD`, `XAUUSD`) olingan.
- **INFERENCE:** dataset — **Pro hisob** kotirovkasi. Avvalgi hujjatlarda (`DATASET_PROVENANCE.md` §1, `DATA_SOURCES.md`) u "Standard" deb yozilgan edi — bu **tasdiqlanmagan taxmin bo'lgan va noto'g'ri bo'lishi ehtimoli yuqori**. Yakuniy tasdiq: Exness demo hisobida Pro symbol'ining joriy spreadini dataset bilan solishtirish (§9).
- Datasetdagi joriy spread (2026-07 / 2026-01, pip): EURUSD min 0.6, mediana 0.6, o'rtacha 0.654 / min 0.6, mediana 0.6, o'rtacha 0.631; GBPUSD min 0.2, mediana 0.7, o'rtacha 0.792 / min 0.2, mediana 0.7, o'rtacha 0.779; XAUUSD (pip 0.01) min 11.2, mediana 16.8, o'rtacha 16.864 / min 11.2, mediana 11.2, o'rtacha 11.236. "Spread from 0.1 / 0.2 pips" (S1) bilan bu qiymatlar hisob turini ajratib bera olmaydi — xulosa nomlanishga tayanadi.

## 4. Instrument spetsifikatsiyasi

| Parametr | EURUSD | GBPUSD | XAUUSD | Manba | MT5 demo |
|---|---|---|---|---|---|
| Kontrakt hajmi (1 lot) | 100 000 EUR | 100 000 GBP | 100 troy unsiya | FACT S2, S3 | FACT-MT5: 100000 / 100000 / 100 — mos |
| Pip hajmi | 0.0001 | 0.0001 | 0.01 | FACT S2 ("0.0001 - 0.01"), S4 misoli; S3 | FACT-MT5: point 0.00001 / 0.00001 / 0.001 (pip = 10 point) — mos |
| Narx xonalari (datasetda) | 5 | 5 | 3 | FACT (Parquet metadata) | FACT-MT5: digits 5 / 5 / 3 — mos |
| 1 pip qiymati, 1 lot | 10 USD | 10 USD | 1 USD | hisob: kontrakt × pip hajmi (kotirovka valyutasi USD) | FACT-MT5: `tick_value` 1.0 / 1.0 / 0.1 USD har point; `OrderCalcProfit` 1 lot, 1 point = 1.00 / 1.00 / 0.10 USD — mos |
| 1 point qiymati, 1 lot | 1 USD (0.00001) | 1 USD | 0.10 USD (0.001) | hisob | FACT-MT5: 1.00 / 1.00 / 0.10 USD — mos |
| Minimal hajm | 0.01 lot | 0.01 lot | 0.01 lot | FACT S2, S3 | FACT-MT5: 0.01 — mos |
| Maksimal hajm | kunduzi 200, tunda 200 lot | kunduzi 200, tunda 200 lot | 200 lot | FACT S2 ("Nighttime: 60 lots; EURUSD/GBPUSD: 200 lots"), S3 | FACT-MT5: 200 (uchala symbol; kunduzgi/tungi farq terminalda ko'rinmaydi) |
| Lot qadami | UNKNOWN | UNKNOWN | UNKNOWN | sahifada yo'q | FACT-MT5: 0.01 |
| Stop level | "Refer to trading platform" | xuddi shunday | xuddi shunday | FACT S2, S3 (son berilmagan) | FACT-MT5: 0 point |
| Freeze level | UNKNOWN | UNKNOWN | UNKNOWN | sahifada yo'q | FACT-MT5: 0 point |
| Maksimal yelka | 1:2000; "1:Unlimited if eligible" | xuddi shunday | "1:Unlimited if eligible" | FACT S2, S3 | — |
| Yuqori margin davri (HMR) | 1:200 (0.5%) | 1:200 (0.5%) | 1:200 – 1:1000 (0.1%–0.5%) | FACT S2, S3 | FACT-MT5 (yakshanba, bozor yopiq): 1 lot margin 1102.27 / 1321.23 / 3883.03 USD = narx × kontrakt / 100, ya'ni hisob yelkasi 1:100; HMR chegarasi (1:200) 1:100 hisobga ta'sir qilmaydi |
| Hedged margin | 0% | 0% | 0% | FACT S2, S3 | FACT-MT5: `margin_hedged` 0; hisob `RETAIL_HEDGING`, `hedge_allowed` 1, `fifo_close` 0 |
| Uch karra swap kuni | chorshanba | chorshanba | chorshanba (bayramlarda o'zgarishi mumkin) | FACT S2, S3, S4 | FACT-MT5: WEDNESDAY — mos |
| Swap long / short | UNKNOWN | UNKNOWN | UNKNOWN | sahifada son yo'q ("trading platform / calculator") | FACT-MT5 (nominal, 2026-11-15, `SWAP_MODE_POINTS`): −5.6 / 0; −1.3 / −1.4; −471.7 / 0. Amalda yechiladimi — UNKNOWN (§10) |
| Komissiya, 1 lot, bir tomon | Standard/Pro: 0; Raw Spread: "from 3.5 USD"; Zero: "from 0.05" | xuddi shunday | Standard/Pro: 0; Raw Spread: 3.5 USD; Zero: 5.5 USD | FACT S2, S3, S6 | terminal symbol xossalarida komissiya maydoni yo'q; faqat bitim tarixidan ko'rinadi — UNKNOWN-MT5 |
| Ijro turi | Market (Standard, Raw, Zero); Instant (Pro) | xuddi shunday | Market; Pro uchun Instant | FACT S2, S3, S8 | FACT-MT5: `SYMBOL_TRADE_EXECUTION_MARKET` (hisob Market execution bilan ochilgan); filling flags 1 (FOK), order flags 127 |

Eslatmalar (FACT): S3 da "Margin requirements for selected instruments are changing from fixed to dynamic" degan ogohlantirish bor. S3: "Pro accounts have market execution as an option only for trading accounts set to USD, JPY, THB, CNY, IDR, and VND". S2, S3: "The stated trading commission values are per lot, per side".

## 5. Hisob turlari

| Hisob | Qo'shimcha | Spread | Komissiya | Ijro | Margin call | Stop out |
|---|---|---|---|---|---|---|
| Standard | `m` | from 0.2 pips | yo'q | Market | 60% | 0% |
| Standard Cent | `c` | from 0.3 pips | yo'q | Market | 60% | 0% |
| **Pro** | yo'q | from 0.1 pips | yo'q | Instant (USD hisobda Market ham mumkin) | 30% | 0% |
| Raw Spread | yo'q yoki `r` | from 0.0 pips | "Up to 3.50 USD each side per lot" | Market | 30% | 0% |
| Zero | yo'q yoki `z` | from 0.0 pips | "From 0.02 USD each side per lot" | Market | 30% | 0% |

Manba: S1, S7, S8. Komissiya (S6): "based on the trading volume in both directions of an order, i.e. for both open and close. The commission is charged for both as the order is opened."
**Sahifalar orasidagi farq (yashirilmaydi):** Zero komissiyasi S1 da "from 0.02 USD", S2 da "from 0.05". Suratlar sanasi har xil (2026-08-31 va 2026-10-03); qaysi biri amalda — UNKNOWN.

## 6. Savdo soatlari (UTC+0, S5; yoz/qish AQSh DST bo'yicha)

| | Yoz | Qish |
|---|---|---|
| Forex yopilishi (juma) | 20:59 | 21:59 |
| Forex ochilishi (yakshanba) | 21:05 | 22:05 |
| XAUUSD yopilishi (juma) | 20:58 | 21:58 |
| XAUUSD ochilishi (yakshanba) | 22:05 | 23:05 |
| XAUUSD kunlik tanaffus (du–ju) | 20:58 – 22:02 | 21:58 – 23:02 |
| XAUUSD "faqat yopish" rejimi | yak. 22:01:30 – 22:05; du–pa 22:00:30 – 22:02 | yak. 23:01:30 – 23:05; du–pa 23:00:30 – 23:02 |
| Kunduzgi davr | 07:00 – 20:59 | 08:00 – 21:59 |
| Tungi davr | 21:00 – 06:50 | 22:00 – 07:59 |

S5 surati 2026-03-09 ga tegishli; 2026 uchun AQSh DST: 08.03 – 01.11. Bayram jadvallari alohida sahifada (o'qilmadi).

## 7. Dataset bilan solishtirish (o'lchov, `research/tools/exness_spec_checks.py`)

| Tekshiruv | E'lon qilingan (S5) | Datasetda o'lchangan | Hukm |
|---|---|---|---|
| Forex, yoz (2026-07): juma oxirgi tick / yakshanba birinchi tick | 20:59 / 21:05 | 20:58:55 / 21:05:06 (EURUSD) | mos |
| Forex, qish (2026-01) | 21:59 / 22:05 | 21:58:58 / 22:05:31 (EURUSD) | mos |
| XAUUSD, yoz: kunlik tanaffus | 20:58 – 22:02 (22:00:30 dan "faqat yopish") | 20:57:58 – 22:00:30 | mos (kotirovka "faqat yopish" boshlanishida qaytadi) |
| XAUUSD, qish: kunlik tanaffus | 21:58 – 23:02 (23:00:30 dan "faqat yopish") | 21:57:58 – 23:01:43 | mos (bir kunda 23:04:25 — kechikkan birinchi tick) |

**Ahamiyati:** dataset timestamp'lari Exness e'lon qilgan UTC+0 jadvaliga soniyagacha mos. Bu mirror'ning Exness kotirovkasi ekanini **qo'llab-quvvatlaydigan** dalil (INFERENCE), lekin rasmiylik isboti emas (D-021 ochiq qoladi).

## 8. Bu hujjat nimani bildirmaydi

- Qiymatlar arxiv suratlari sanasiga tegishli (2025-07 … 2026-10). Exness shartlari o'zgarib turadi.
- **Tarixiy shartlar noma'lum:** 2017–2025 yillardagi swap stavkalari, komissiyalar, lot chegaralari va savdo soatlari bu sahifalardan kelib chiqmaydi.
- Demo hisob shartlari real hisobdagi ijro sifati bilan bir xil ekani kafolatlanmagan.
- Mintaqa bo'yicha farqlar (yuridik shaxs, yelka cheklovlari) tekshirilmadi.

## 9. Exness MT5 demo eksporti — bajarildi (2026-11-15)

- Vosita: `repos/VektoriX/mql5/Export_SymbolSpec.mq5` (faqat o'qiydi; savdo funksiyasi, DLL, WebRequest yo'q; login, ism, parol, balans yozilmaydi).
- Xom fayllar: `data/broker_spec/Exness-MT5Trial15_20261115_110042.csv` (birinchi, **qisman noto'g'ri**) va `data/broker_spec/Exness-MT5Trial15_20261115_113224.csv` (ikkinchi, ishonchli).
- **Tuzatish:** birinchi eksport skript serverga ulanish tugashidan oldin o'qigani uchun `margin_mode = RETAIL_NETTING` va `tick_value = 0` berdi — bular standart qiymatlar edi, fakt emas. Skript endi ulanish va hisob sinxronlanishini kutadi. Ikkinchi eksport: `margin_mode_raw = 2` (`RETAIL_HEDGING`), `hedge_allowed = 1`, `fifo_close = 0`.
- Hisob (FACT-MT5): demo, USD, yelka 1:100, margin call 30%, stop out 0%, kutilayotgan orderlar chegarasi 1024, server vaqti − GMT = 0 s.
- Symbol yo'li (FACT-MT5): `Pro\Forex\EURUSD`, `Pro\Forex\GBPUSD`, `Pro\Forex\XAUUSD` — qo'shimchasiz nom Pro guruhiga tegishli ekanini tasdiqlaydi (§3 dagi INFERENCE endi FACT).
- Sessiyalar (FACT-MT5, server = UTC, qishki jadval): FX yakshanba 22:05 → juma 21:59; oltin yakshanba 23:01 → juma 21:58, har kuni 21:58–23:00 tanaffus.
- Sayt bilan farqlar: (1) Pro uchun sayt "Instant" deydi, hisob Market execution bilan ochildi va terminal `EXECUTION_MARKET` ko'rsatadi — sayt Pro'da USD hisob uchun Market variantini alohida aytgan, zidlik yo'q; (2) maksimal hajmning tungi chegarasi terminal xossasida yo'q; (3) boshqa farq topilmadi.

## 10. Ochiq qolganlar

1. **Swap amalda yechiladimi (UNKNOWN).** Terminal nominal swap stavkasini ko'rsatadi. Personal Area "Trading Conditions" bo'limida Swap-Free yozuvi bor; yordam markazining arxiv surati O'zbekistonni avtomatik swap-free mamlakatlar qatorida sanaydi. Bularning birortasi shu demo hisobda swap 0 bo'lishini isbotlamaydi. Yagona to'g'ridan-to'g'ri tekshiruv — demo hisobda 0.01 lot pozitsiyani rollover'dan o'tkazib, bitim tarixidagi swap ustunini o'qish (foydalanuvchi ruxsati kerak).
2. **Komissiya (UNKNOWN-MT5).** Faqat demo bitim tarixidan tasdiqlanadi (kutilgan qiymat 0).
3. **Tarixiy shartlar.** Yuqoridagilarning hammasi 2026-11-15 holati. 2016–2025 uchun swap, sessiya va margin qiymatlari noma'lum; tester ham bitta joriy qiymatni butun tarixga qo'llaydi.
4. **Tungi maksimal hajm, dinamik margin** — bizning 0.01–1 lot hajmlarimizga ta'sir qilmaydi, tekshirilmadi.
