# COST_MODEL_SPEC — xarajat modeli

**Versiya:** 0.3 (QORALAMA; qarorlar D-045 va D-055 kiritildi; v1.0 demo swap/komissiya testidan keyin) · **Sana (UTC):** 2026-11-15T10:36Z · **Holat:** tuzilma va ma'lum qiymatlar yozildi; hisob turi **Pro** (D-045); MT5 qiymatlari eksport qilingan (`EXNESS_BROKER_SPEC.md` §9); swap va komissiyaning amalda yechilishi hali tekshirilmagan. **Tasdiqlanmaguncha strategiya kodi va backtest boshlanmaydi.**
**Bog'liq:** `EXNESS_BROKER_SPEC.md`, `STRATEGY_SPECIFICATIONS.md` SS-04/SS-06, `VALIDATION_PLAN.md` §11–12, `GATE2_REPORT.md` §4 (K1–K5).

## 1. Tamoyillar
1. Har bir xarajat komponenti alohida modellashtiriladi va hisobotda alohida ko'rsatiladi: spread, komissiya, swap, slippage, gap ijrosi.
2. **Tarixiy tick spread o'zgartirilmaydi.** Spread — har bir tick'dagi haqiqiy `ask − bid`. Exness kalkulyatori yoki demo terminalidagi joriy/o'rtacha spread tarixiy spread o'rnida ishlatilmaydi; u faqat joriy sharoitni tekshirish uchun.
3. Joriy swap stavkasi tarixiy stavka emas. Tarixiy swap — UNKNOWN; u ssenariylar bilan chegaralanadi (§4).
4. Broker parametri manbasi, olingan vaqti va hisob turi bilan yoziladi (`EXNESS_BROKER_SPEC.json`). Manbasi yo'q qiymat modelga kirmaydi.
5. Margin — xarajat emas, cheklov: pozitsiya ochish mumkinligi va stop out orqali ta'sir qiladi (§6).

## 2. Birliklar (hisob valyutasi USD)

| Instrument | 1 lot | 1 pip | 1 pip qiymati, 1 lot | 1 point | 1 point qiymati, 1 lot | Manba |
|---|---|---|---|---|---|---|
| EURUSD | 100 000 EUR | 0.0001 | 10 USD | 0.00001 | 1 USD | kontrakt hajmi FACT; qiymat — arifmetika |
| GBPUSD | 100 000 GBP | 0.0001 | 10 USD | 0.00001 | 1 USD | xuddi shunday |
| XAUUSD | 100 unsiya | 0.01 | 1 USD | 0.001 | 0.10 USD | xuddi shunday |

Uchala instrumentda kotirovka valyutasi USD, shuning uchun PnL konvertatsiyasiz. Margin valyutasi (EUR, GBP, XAU) konvertatsiya talab qiladi (§6). MT5 bilan solishtirildi (FACT-MT5, 2026-11-15): `tick_value` 1.0 / 1.0 / 0.1 USD har point; `OrderCalcProfit` 1 lot, 1 point = 1.00 / 1.00 / 0.10 USD — jadvalga mos.

## 3. Komissiya

| Hisob turi | EURUSD / GBPUSD | XAUUSD | Qachon olinadi |
|---|---|---|---|
| Standard, Pro | 0 | 0 | — |
| Raw Spread | "from 3.5 USD" bir tomon, 1 lot → 7 USD round-turn | 3.5 USD bir tomon → 7 USD round-turn | ikkala tomon uchun order **ochilganda** |
| Zero | "from 0.05" (boshqa sahifada "from 0.02") | 5.5 USD bir tomon → 11 USD round-turn | xuddi shunday |

Manba: `EXNESS_BROKER_SPEC.md` §4–5 (FACT, arxiv suratlari).

**Qaror (D-045):** modellashtiriladigan hisob — **Pro**, komissiya 0. SS-06 ikki darajaga ajratildi: **SS-06A** (Pro-realistik stress, komissiya 0) — asosiy qabul mezoni; **SS-06B** (SS-06A + 7 USD/lot round-turn) — qo'shimcha chidamlilik mezoni, unda faqat Net Expectancy > 0 talab qilinadi. 7 USD Pro komissiyasi emas, "sintetik qo'shimcha xarajat". U pozitsiya hajmiga mutanosib va savdo uchun bir marta olinadi (0.10 lot → 0.70 USD). To'liq ta'rif: `STRATEGY_SPECIFICATIONS.md` §7.4.

## 4. Swap

- **Qoidasi (FACT, S4):** du–ju, yozda 21:00, qishda 22:00 UTC+0; chorshanba kuni uch karra; shanba–yakshanba yo'q; bayramlarda jadval o'zgarishi mumkin. Formula: `swap = stavka (pip) × kunlar soni × pip qiymati`. MetaTrader stavkani point'da ko'rsatadi.
- **Joriy nominal stavkalar (FACT-MT5, 2026-11-15, `SWAP_MODE_POINTS`, long / short):** EURUSD −5.6 / 0; GBPUSD −1.3 / −1.4; XAUUSD −471.7 / 0 point; uch karra — chorshanba. **Amalda yechiladimi — UNKNOWN:** yordam markaziga ko'ra hisoblar sukut bo'yicha swap-free va bu uchala instrument ro'yxatda, lekin status savdo faolligiga bog'liq va bekor qilinishi mumkin. Demo test (quyida) buni o'lchaydi; demo natijasi real hisob uchun kafolat emas.
- **Administration fee:** UNKNOWN (Client Agreement matni ochilmadi). Alohida ssenariy ochilmaydi; `SWAP-2X` ko'rinishi uni qoplaydi deb **faraz qilinadi** va hisobotda UNKNOWN deb ko'rsatiladi (D-055).
- **Tarixiy stavkalar:** UNKNOWN va bu manbalardan tiklab bo'lmaydi. Foiz stavkalari 2017–2026 da keskin o'zgargan, shuning uchun joriy stavkani butun tarixga qo'llash **noto'g'ri**.
- **Model (qaror, D-045):** har bir natija uch ssenariyda: `swap = 0`; `joriy stavka o'zgarmas` (aniq "tarixiy emas" belgisi bilan); `joriy stavka × 2` (ikkala yo'nalishda zarar tomonga). Strategiya natijasi swap ssenariylari orasida ishorasini o'zgartirsa — `SWAP-SENSITIVE`.
- Ta'sir doirasi: Turtle D1/H4 va Troika pozitsiyani kunlab ushlaydi (ta'sir bor); M15/H1 strategiyalarda pozitsiya odatda rollover'dan o'tmaydi (o'lchanadi, taxmin qilinmaydi).

## 5. Slippage va gap ijrosi

- Asosiy ssenariy: slippage 0. Stress (SS-06A va SS-06B): 1 pip **har bir bajarilishga** (kirish va har bir chiqish), zarar tomonga — to'liq savdo uchun 2 pip. Pip: forex 0.0001, oltin 0.01.
- **Oltin (qaror, D-055):** slippage spread birligida — stress ssenariylarida **0.5 × joriy spread** har bajarilishga (realistik) va qo'shimcha og'ir ko'rinishda **1.5 × joriy spread**. Asos: broker oqimi bilan solishtiruvda bir lahzadagi narx farqi medianasi 0.55 spread, p90 = 1.5 spread (`BROKER_TICK_PROVENANCE.md`). Forex uchun 1 pip o'zgarmaydi.
- SL gap'da tetiklagan tick narxida (ikkala dvigatelda bir xil, GT-05).
- **Gap ijrosi (qaror, D-055): har doim pessimistik tomon.** SL — tetiklagan tick narxida (limitdan yomon bo'lsa ham). TP ustidan sakrashda — **limit narxida** (ijobiy slippage hisobga olinmaydi; Nautilus qoidasi, K1). MT5 TP ni tick narxida to'ldiradi — bu farq `CONVENTION` bo'lib qoladi va paritet hisobotida ko'rsatiladi.
- Order'dan oldin stop masofasi tekshiriladi (K3): `stops_level` = 0 va `freeze_level` = 0 (FACT-MT5); amaliy chegara — stop joriy spread ichida bo'lmasligi.
- Exness "Slippage rule" sahifasi o'qilmadi — OCHIQ.

## 6. Margin

- Yelka 1:100 (FACT-MT5: 1 lot margin = narx × kontrakt / 100; 2026-11-15 da 1102.27 / 1321.23 / 3883.03 USD). Forex margin = hajm × kontrakt × narx ÷ yelka (margin valyutasidan USD ga).
- Exness'da yuqori margin davrlari bor (HMR): forex 1:200, oltin 1:200–1:1000; yangiliklar va tanaffus atrofida. 1:100 yelkada bu davrlar cheklov bermaydi (1:100 < 1:200) — INFERENCE, MT5 da tekshiriladi.
- **Dvigatel marginni majburlamaydi (FACT, D-056):** Nautilus 1.231 bizning venue sozlamamizda yetarli bo'lmagan margin hisobida ham orderlarni to'ldiradi. Margin, margin call va stop out strategiya qatlamidagi o'z daftarimizda hisoblanadi (`vektorix/backtest/multi_replay.py` dagi `Ledger` — prototip).
- Margin call / stop out: Standard 60% / 0%, Pro 30% / 0% (FACT, S7). 1% risk bilan savdoda stop out'ga yetish ehtimoli past, lekin model uni hisoblaydi va hisobotda "eng past margin darajasi"ni ko'rsatadi.
- Margin talablari "fixed'dan dynamic'ga o'zgarmoqda" (FACT, S3) — joriy qoida MT5'dan olinadi.

## 7. Sessiyalar

- Order faqat brokerning savdo soatlarida yuboriladi (`EXNESS_BROKER_SPEC.md` §6); XAUUSD "faqat yopish" oynasida yangi order yo'q. Replay'dagi 7 kunlik sessiya — texnik yechim (K5).
- Tarixiy savdo soatlari UNKNOWN; amalda dataset tick'larining o'zi sessiyani ko'rsatadi (kalendar v3). E'lon qilingan joriy jadval dataset bilan soniyagacha mos (`EXNESS_BROKER_SPEC.md` §7).

## 8. Ssenariylar jadvali (D-045)

| Ssenariy | Spread | Komissiya | Slippage | Swap | Qabul mezoni |
|---|---|---|---|---|---|
| Asosiy (base) | tick'dagi haqiqiy | 0 | 0 | 0 / joriy / joriy ×2 | yo'q (ma'lumot uchun) |
| SS-06A — Pro-realistik stress | ×1.5 (mid atrofida simmetrik) | 0 | 1 pip har bajarilishga | 0 / joriy / joriy ×2 | **asosiy:** barcha talablar (PF, DD, DSR, PBO, Net Expectancy > 0) |
| SS-06B — qattiq sintetik stress | ×1.5 | 7 USD/lot round-turn | 1 pip har bajarilishga | 0 / joriy / joriy ×2 | qo'shimcha: Net Expectancy > 0 |

Swap ko'rinishlari orasida natija ishorasi o'zgarsa — `SWAP-SENSITIVE`. **Qabul mezoni `SWAP-CURRENT` (joriy nominal stavka) ko'rinishiga tayanadi (qaror, D-055)** — swap-free status kafolatlanmagani uchun. `SWAP-0` va `SWAP-2X` yonma-yon ko'rsatiladi.

## 9. Ochiq qarorlar va bajarilmagan ishlar

1. ~~Hisob turi~~ — Pro (D-045). Tasdiq: Exness Pro demo spreadini dataset bilan solishtirish (qo'shimchasiz nom Pro ekanining yakuniy isboti emas — Raw Spread'da ham qo'shimchasiz guruh bor).
2. ~~Stress komissiyasi~~ — SS-06A / SS-06B (D-045).
3. ~~Swap ssenariylari~~ — uch ko'rinish yonma-yon (D-045); qabul mezoni `SWAP-CURRENT` ga tayanadi (D-055).
4. ~~Oltin uchun slippage birligi~~ — 0.5× / 1.5× joriy spread (D-055).
5. ~~Exness MT5 Pro demo eksporti~~ — bajarildi (D-046). **Qoldi:** demo hisobda swap va komissiya amalda yechilishini o'lchash (v1.0 sharti).
6. Komissiya, swap va margin bo'yicha Nautilus va MT5 pariteti (golden testlar) — `GATE2_REPORT.md` §9.1.
7. Pending order va qisman yopish testlari.

### Oltin signallari uchun `MARGINAL` belgisi (qaror, D-055)
Signal darajasiga 1.5 × joriy spreaddan yaqin kelgan kirish va chiqishlar `MARGINAL` deb belgilanadi; natija ular bilan va ularsiz ko'rsatiladi (`VALIDATION_PLAN.md` §15). Diagnostika: hech narsa tanlanmaydi, trial soniga kirmaydi.

## Demo swap/komissiya testi protokoli (D-051, 2026-11-15 — hali bajarilmagan)

**Tuzatish:** 2026-11-15 dagi xabarimda "pozitsiya kamida dushanba 00:00 UTC gacha turishi kerak" deb yozgan edim — bu **xato** va shu hujjatning o'zidagi faktga (S4) zid edi. To'g'risi quyida.

Manbalar (Internet Archive suratlari, o'zim o'qidim):
- **FACT (S4, 2026-10-04):** swap du–ju kunlari qo'llanadi, **yozda 21:00, qishda 22:00 GMT+0**; shanba va yakshanba — qo'llanmaydi; forex va metallarda uch karra — chorshanba.
- **FACT (Swap-free status, 2026-03-09):** "By default, all accounts are swap-free"; swap-free instrumentlar ro'yxatida EURUSD, GBPUSD, XAUUSD bor; status **savdo faolligiga bog'liq** — pozitsiyalarni muntazam va katta hajmda tunda ushlab turish statusni bekor qilishi mumkin; status Personal Area → Exness benefits → Trading conditions da ko'rinadi.
- **FACT-MT5:** server = UTC+0; FX sessiyasi yakshanba 22:05 dan (qishki jadval), ya'ni hozir qishki vaqt amal qiladi.
- **UNVERIFIED:** swap-free hisoblarda alohida "administration fee" bo'lishi mumkinligi — Client Agreement matnini ocha olmadim (exness.com bu tarmoqdan ochilmaydi, arxivda topilmadi). Yordam markazining uch sahifasida bunday to'lov tilga olinmagan. Test buni to'g'ridan-to'g'ri ko'rsatadi: bitim tarixida swap ustunidan tashqari har qanday yechim alohida qayd etiladi.

Xulosa: yakshanba 22:05 UTC dan keyin ochilgan pozitsiya uchun birinchi rollover — **dushanba 22:00 UTC**. Uch karra stavkani ko'rish uchun pozitsiya **chorshanba 22:00 UTC** dan ham o'tishi kerak.

Protokol:
1. Faqat demo: skript `ACCOUNT_TRADE_MODE_DEMO` bo'lmasa hech narsa yubormaydi. Hajm — har biri **0.01 lot**, boshqa hajm ishlatilmaydi.
2. To'rt pozitsiya: EURUSD buy, EURUSD sell, XAUUSD buy, XAUUSD sell (hedging hisob) — swap-free holati ikki yo'nalishda bir xil qo'llanishini ko'rish uchun. GBPUSD short nominal swapi ham manfiy (−1.4) — ixtiyoriy beshinchi va oltinchi pozitsiya.
3. Ochish: bozor ochiq paytda, rollover'dan kamida 30 daqiqa oldin. SL/TP qo'yilmaydi (0.01 lotda xavf cheklangan, demo).
4. Yozib olinadi (CSV, login/ism/balans miqdorisiz — faqat **o'zgarishlar**): har pozitsiya uchun ochilish vaqti va narxi; rollover'dan oldin va keyin `POSITION_SWAP`, `POSITION_COMMISSION`/deal komissiyasi; rollover oralig'ida paydo bo'lgan har qanday balans operatsiyasi (`DEAL_TYPE_*` — swap, charge, commission, correction) turi va summasi bilan; server vaqti.
5. Kuzatuv nuqtalari: dushanba 21:55 va 22:10 UTC; chorshanba 21:55 va 22:10 UTC (uch karra); yopilishda — deal tarixi to'liq.
6. Yopish: chorshanba rollover'idan keyin; yopilish vaqti, narxi, yakuniy swap va komissiya yoziladi.
7. Natija uch holatdan biri: `SWAP_CHARGED` (nominal stavkaga mos), `SWAP_FREE` (0 va boshqa yechim yo'q), `SWAP_FREE_WITH_FEE` (swap 0, lekin boshqa yechim bor). Demo natijasi real hisob uchun kafolat emas — bu ham hisobotga yoziladi.
8. Model uchun oqibat: swap-free status savdo uslubiga bog'liq bo'lgani uchun (Turtle pozitsiyani kunlab ushlaydi) `SWAP_FREE` natijasi ham **SWAP-0 ni yagona ssenariy qilmaydi** — uch ko'rinish (0 / joriy / ×2) saqlanadi, qabul mezoni qaysi biriga tayanishi v1.0 da hal qilinadi.

